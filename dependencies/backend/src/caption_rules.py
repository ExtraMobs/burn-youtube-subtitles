from __future__ import annotations

import html
import logging
import math
import re
from dataclasses import dataclass, replace
from typing import Iterable, Mapping, Sequence

import pygame

from .models import CaptionGeometry, CaptionRun, Cue


LOG = logging.getLogger(__name__)

_MARKUP = re.compile(r"<[^>]+>")
_RGB = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})"
    r"(?:\s*,\s*([0-9.]+))?\s*\)",
    re.I,
)
PIXELS = re.compile(r"(-?[0-9.]+)px", re.I)
_HEX_COLOR = re.compile(r"^#?([0-9a-fA-F]{6})$")
_ZERO_WIDTH = str.maketrans("", "", "​﻿")
# Characters authors use as blank space that no bundled font covers; render
# them as a regular space instead of .notdef tofu (U+3164 HANGUL FILLER is
# common in YouTube captions for alignment padding).
_BLANK_GLYPHS = str.maketrans({"\u3164": " "})

# Base 100% do player do YouTube (captions.js, XMW): paisagem usa
# altura/360*16 (= altura/22.5); retrato/quadrado usa largura/40, ou
# largura/30 quando o player é muito alto (h > 1.3*w). No burn o "player"
# é o próprio frame do vídeo.
_HORIZONTAL_PADDING_EM = 2 / 7
_VERTICAL_PADDING_EM = 2 / 21
_BOTTOM_MARGIN_HEIGHT_RATIO = 1 / 51

BLUR_SCALE = 2
Shadow = tuple[float, float, float, tuple[int, int, int, int], int]

_ANCHORS = (
    ("line-left", "start"),
    ("center", "start"),
    ("line-right", "start"),
    ("line-left", "center"),
    ("center", "center"),
    ("line-right", "center"),
    ("line-left", "end"),
    ("center", "end"),
    ("line-right", "end"),
)
_JUSTIFICATION = {0: "start", 1: "end", 2: "center"}


def _youtube_base_font_size(width: int, height: int) -> float:
    if height < width:
        return height * 16 / 360
    return width / 30 if height > width * 1.3 else width / 40


@dataclass(frozen=True, slots=True)
class BoxPlacement:
    x: int
    y: int
    max_width: int
    text_align: str


@dataclass(frozen=True, slots=True)
class CaptionAppearance:
    font_size: int
    horizontal_padding: int
    vertical_padding: int
    line_gap: int
    bottom_margin: int
    text_color: tuple[int, int, int, int]
    background_color: tuple[int, int, int, int]
    opacity: float = 1.0
    default_bold: bool = False

    @classmethod
    def measured(cls, width: int, height: int,
                 style: Mapping[str, Mapping[str, str]] | None = None) -> "CaptionAppearance":
        window = style.get("window", {}) if style else {}
        segment = style.get("segment", {}) if style else {}
        default_font_size = round(_youtube_base_font_size(width, height))
        font_size = max(1, pixel_value(window.get("fontSize"), default_font_size))
        padding = _padding(
            segment.get("padding"),
            round(font_size * _HORIZONTAL_PADDING_EM),
            round(font_size * _VERTICAL_PADDING_EM),
        )
        weight = window.get("fontWeight", "400").lower()
        opacity = _opacity(window.get("opacity"))
        return cls(
            font_size,
            max(0, padding[0]),
            max(0, padding[1]),
            max(0, round(font_size * _VERTICAL_PADDING_EM)),
            max(0, round(height * _BOTTOM_MARGIN_HEIGHT_RATIO)),
            resolve_color(window.get("color"), (254, 254, 254, 255)),
            resolve_color(segment.get("backgroundColor") or segment.get("background"),
                         (8, 8, 8, 191)),
            opacity,
            weight in {"bold", "bolder"} or (weight.isdigit() and int(weight) >= 600),
        )


def pixel_value(value: str | None, fallback: int) -> int:
    if not value or not (match := PIXELS.search(value)):
        return fallback
    return round(float(match.group(1)))


def _padding(value: str | None, horizontal: int, vertical: int) -> tuple[int, int]:
    if not value:
        return horizontal, vertical
    values = [round(float(item)) for item in PIXELS.findall(value)]
    if len(values) == 1:
        return values[0], values[0]
    if len(values) >= 2:
        return values[1], values[0]
    return horizontal, vertical


def parse_hex_color(value: str) -> str:
    """Validate and normalize a 6-digit hex color to `#RRGGBB`."""
    match = _HEX_COLOR.fullmatch(value.strip())
    if not match:
        raise ValueError(f"Cor inválida: {value}; use #RRGGBB")
    return f"#{match.group(1).upper()}"


def resolve_color(value: str | None,
                  fallback: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    if not value:
        return fallback
    if match := _RGB.fullmatch(value.strip()):
        red, green, blue = (min(255, int(match.group(index))) for index in range(1, 4))
        alpha_value = match.group(4)
        alpha = fallback[3] if alpha_value is None else round(float(alpha_value) * 255)
        return red, green, blue, min(255, max(0, alpha))
    try:
        parsed = pygame.Color(value)
    except ValueError:
        LOG.warning("Cor de caption não reconhecida: %s", value)
        return fallback
    return parsed.r, parsed.g, parsed.b, parsed.a


def _opacity(value: str | None) -> float:
    if not value:
        return 1.0
    try:
        opacity = float(value.rstrip("%"))
    except ValueError:
        LOG.warning("Opacidade de caption não reconhecida: %s", value)
        return 1.0
    if value.endswith("%"):
        opacity /= 100
    return min(1.0, max(0.0, opacity))


def with_opacity(
    color_value: tuple[int, int, int, int], opacity: float
) -> tuple[int, int, int, int]:
    return color_value[0], color_value[1], color_value[2], round(color_value[3] * opacity)


def _css_steps(start: float, stop: float, step: float) -> tuple[float, ...]:
    values: list[float] = []
    value = start
    while value <= stop + 1e-9:
        values.append(value)
        value += step
    return tuple(values)


def fractional_offset(value: float) -> tuple[int, float]:
    whole = math.floor(value)
    fraction = value - whole
    if fraction < 1e-9:
        return whole, 0.0
    if 1 - fraction < 1e-9:
        return whole + 1, 0.0
    return whole, fraction


def resolve_blur_radius(css_radius: float) -> int:
    if css_radius <= 0:
        return 0
    return max(
        1, math.floor(css_radius * BLUR_SCALE / 2 + 0.5)
    )


def edge_shadows(
    edge_type: int | None,
    base_font_size: int,
    dark: tuple[int, int, int, int],
    light: tuple[int, int, int, int],
) -> tuple[Shadow, ...]:
    # YouTube derives every CSS text-shadow distance from base font size / 32.
    unit = base_font_size / 32
    near = max(unit, 1.0)
    offset = max(2 * unit, 1.0)
    far = max(3 * unit, 1.0)
    widest = max(5 * unit, 1.0)

    if edge_type == 1:  # raised
        # Internal raster quality does not imply browser devicePixelRatio >= 2.
        shadows = tuple(
            (value, value, 0.0, dark, 1)
            for value in _css_steps(near, far, 1.0)
        )
    elif edge_type == 2:  # depressed
        shadows = (
            (near, near, 0.0, light, 1),
            (-near, -near, 0.0, dark, 1),
        )
    elif edge_type == 3:  # uniform outline
        shadows = ((0.0, 0.0, offset, dark, 5),)
    elif edge_type == 4:  # drop shadow
        shadows = tuple(
            (offset, offset, value, dark, 1)
            for value in _css_steps(far, widest, unit)
        )
    else:
        return ()
    return tuple(shadow for shadow in shadows if shadow[3][3] > 0)


def cue_runs(cue: Cue) -> tuple[CaptionRun, ...]:
    if cue.runs:
        return tuple(
            replace(run, text=text)
            for run in cue.runs
            if (text := run.text.translate(_ZERO_WIDTH).translate(_BLANK_GLYPHS))
        )
    text = html.unescape(_MARKUP.sub("", cue.text)).translate(_ZERO_WIDTH).translate(_BLANK_GLYPHS)
    return (CaptionRun(text),) if text else ()


def explicit_lines(runs: Iterable[CaptionRun]) -> list[list[CaptionRun]]:
    lines: list[list[CaptionRun]] = [[]]
    for run in runs:
        parts = run.text.split("\n")
        for index, part in enumerate(parts):
            if part:
                lines[-1].append(replace(run, text=part))
            if index < len(parts) - 1:
                lines.append([])
    return lines


def tokens(runs: Sequence[CaptionRun]) -> list[tuple[bool, list[CaptionRun]]]:
    result: list[tuple[bool, list[CaptionRun]]] = []
    current: list[CaptionRun] = []
    current_space: bool | None = None
    for run in runs:
        for part in re.findall(r"\s+|\S+", run.text):
            is_space = part.isspace()
            if current and is_space != current_space:
                result.append((bool(current_space), current))
                current = []
            current_space = is_space
            current.append(replace(run, text=part))
    if current:
        result.append((bool(current_space), current))
    return result


def _safe_area(value: float) -> float:
    return value * 0.96 + 2.0


def settings_with_geometry(
    settings: Mapping[str, str], geometry: CaptionGeometry
) -> dict[str, str]:
    """Overlay JSON3 window geometry on equivalent WebVTT settings."""
    resolved = dict(settings)
    if (
        geometry.anchor_point is not None
        and geometry.horizontal_position is not None
        and geometry.vertical_position is not None
    ):
        horizontal_anchor, vertical_anchor = _ANCHORS[geometry.anchor_point]
        resolved.update({
            "position": f"{_safe_area(geometry.horizontal_position):g}%",
            "position-align": horizontal_anchor,
            "line": f"{_safe_area(geometry.vertical_position):g}%",
            "line-align": vertical_anchor,
        })
    if geometry.justification in _JUSTIFICATION:
        resolved["align"] = _JUSTIFICATION[geometry.justification]
    return resolved


def _value_and_anchor(value: str | None) -> tuple[str, str | None]:
    if not value:
        return "", None
    number, separator, anchor = value.partition(",")
    return number.strip(), anchor.strip().lower() if separator else None


def _percent(value: str, fallback: float) -> float:
    if not value.endswith("%"):
        return fallback
    try:
        return float(value[:-1])
    except ValueError:
        return fallback


def _anchor_factor(value: str | None, fallback: float) -> float:
    if value in {"line-left", "start", "left"}:
        return 0.0
    if value in {"line-right", "end", "right"}:
        return 1.0
    if value in {"center", "middle"}:
        return 0.5
    return fallback


def _text_align(settings: Mapping[str, str]) -> str:
    align = settings.get("align", "center").split(",", 1)[0].lower()
    if align in {"start", "left"}:
        return "left"
    if align in {"end", "right"}:
        return "right"
    return "center"


def width_limit(canvas_width: int, settings: Mapping[str, str]) -> int:
    raw, _ = _value_and_anchor(settings.get("size", "90%"))
    percentage = min(100.0, max(1.0, _percent(raw, 90.0)))
    return max(1, round(canvas_width * percentage / 100.0))


def place_box(canvas_width: int, canvas_height: int, box_width: int, box_height: int,
              line_height: int, bottom_margin: int,
              settings: Mapping[str, str]) -> BoxPlacement:
    """Place a measured cue box using the WebVTT positioning subset we render."""
    max_width = width_limit(canvas_width, settings)
    position, position_suffix = _value_and_anchor(settings.get("position"))
    raw_align = settings.get("align", "center").split(",", 1)[0].lower()
    position_percent = _percent(
        position, {"left": 0.0, "right": 100.0}.get(raw_align, 50.0)
    )
    align = _text_align(settings)
    inferred_anchor = {"left": 0.0, "center": 0.5, "right": 1.0}[align]
    position_anchor = settings.get("position-align") or position_suffix
    anchor = _anchor_factor(position_anchor, inferred_anchor)
    x = round(canvas_width * position_percent / 100.0 - box_width * anchor)
    x = min(max(0, x), max(0, canvas_width - box_width))

    line, line_suffix = _value_and_anchor(settings.get("line"))
    if line.endswith("%"):
        y = canvas_height * _percent(line, 0.0) / 100.0
        line_anchor = settings.get("line-align") or line_suffix
        y -= box_height * _anchor_factor(line_anchor, 0.0)
        y = round(y)
    elif line and line != "auto":
        try:
            number = int(line)
        except ValueError:
            number = -1
        if number < 0:
            y = canvas_height - bottom_margin - box_height - (-number - 1) * line_height
        else:
            y = number * line_height
    else:
        y = canvas_height - bottom_margin - box_height
    y = min(max(0, y), max(0, canvas_height - box_height))
    return BoxPlacement(x, y, max_width, align)


def snap_direction(settings: Mapping[str, str]) -> bool | None:
    """True grows upward when bumped, False grows downward, None means the WebVTT
    snap-to-lines flag is false (percentage `line`) — Chromium does not resolve
    overlap for that case either (TODO(crbug.com/314037) in
    vtt_cue_layout_algorithm.cc), so cues with a percentage `line` are left exactly
    where place_box() already puts them, matching that gap instead of patching it."""
    line, _ = _value_and_anchor(settings.get("line"))
    if line.endswith("%"):
        return None
    if line and line != "auto":
        try:
            return int(line) < 0
        except ValueError:
            return True  # matches place_box's own fallback (number = -1)
    return True


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def resolve_overlaps(
    boxes: Sequence[tuple[int, int, int, int]],
    steps: Sequence[int],
    directions: Sequence[bool | None],
    canvas_height: int,
) -> list[int | None]:
    """Nudge each box's y (given in authored/source order — precedence in
    Chromium's real algorithm) away from earlier boxes it overlaps, mirroring
    vtt_cue_layout_algorithm.cc's AdjustPositionWithSnapToLines: flip direction
    once if that runs out of canvas room, hide the cue (None) if that also fails.
    `steps` is the height of each box's *first line* — "let step be the height of
    the first line box in boxes" — not its full (possibly multi-line) height,
    which is what `boxes` still carries for the overlap/bounds check itself. A
    step of zero, like an empty box, is left untouched entirely ("if step is
    zero... the cue is ignored"). Boxes with direction=None are left untouched
    but still block later boxes, exactly like Chromium's real sibling walk does
    regardless of how a box was positioned."""
    placed: list[tuple[int, int, int, int]] = []
    resolved: list[int | None] = []
    for (x, y, width, height), raw_step, grows_upward in zip(boxes, steps, directions):
        if grows_upward is None or raw_step <= 0:
            resolved.append(y)
            placed.append((x, y, width, height))
            continue
        step = -raw_step if grows_upward else raw_step
        original_y, switched = y, False
        while (y < 0 or y + height > canvas_height
               or any(_overlaps((x, y, width, height), other) for other in placed)):
            moved = y + step
            if moved < 0 or moved + height > canvas_height:
                if switched:
                    y = None
                    break
                y, step, switched = original_y, -step, True
                continue
            y = moved
        resolved.append(y)
        if y is not None:
            placed.append((x, y, width, height))
    return resolved


def _normalized_line(runs: Sequence[CaptionRun]) -> str:
    return "".join(run.text for run in runs).translate(_ZERO_WIDTH).translate(_BLANK_GLYPHS).strip()


def _deduplicate_cue_lines(cue: Cue) -> Cue:
    source_runs = cue.runs if cue.runs else ((CaptionRun(cue.text),) if cue.text else ())
    lines = explicit_lines(source_runs)
    if len(lines) < 2:
        return cue
    original_count = len(lines)
    norms = [_normalized_line(line) for line in lines]
    while len(lines) >= 2 and len(lines) % 2 == 0:
        half = len(lines) // 2
        if any(norms[:half]) and norms[:half] == norms[half:]:
            lines = lines[:half]
            norms = norms[:half]
        else:
            break
    deduped_lines: list[list[CaptionRun]] = []
    prev_norm: str | None = None
    for line, norm in zip(lines, norms):
        if norm and norm == prev_norm:
            continue
        deduped_lines.append(line)
        prev_norm = norm
    if len(deduped_lines) == original_count:
        return cue
    new_text = "\n".join("".join(run.text for run in line) for line in deduped_lines)
    if not cue.runs:
        return replace(cue, text=new_text)
    new_runs: list[CaptionRun] = []
    for index, line in enumerate(deduped_lines):
        if index > 0:
            new_runs.append(CaptionRun("\n"))
        new_runs.extend(line)
    return replace(cue, text=new_text, runs=tuple(new_runs))


_DEDUP_MERGE_GAP = 0.05


def _run_style(run: CaptionRun) -> tuple[object, ...]:
    return (
        run.color,
        run.bold,
        run.italic,
        run.underline,
        run.font_style,
        run.font_size,
        run.opacity,
        run.background_color,
        run.background_opacity,
        run.edge_type,
        run.edge_color,
    )


def _blank_line_count(cue: Cue) -> int:
    return sum(
        1 for line in explicit_lines(cue_runs(cue)) if _normalized_line(line) == ""
    )


def _cue_dedup_key(cue: Cue) -> tuple[object, ...] | None:
    runs = cue_runs(cue)
    norm_text = "\n".join(_normalized_line(line) for line in explicit_lines(runs)).strip()
    if not norm_text:
        return None
    styles: list[tuple[object, ...]] = []
    for run in runs:
        if not run.text.translate(_ZERO_WIDTH).translate(_BLANK_GLYPHS).strip():
            continue
        style = _run_style(run)
        if not styles or styles[-1] != style:
            styles.append(style)
    settings_sig = tuple(sorted(cue.settings.items()))
    return norm_text, tuple(styles), settings_sig, cue.geometry


def deduplicate_cues(cues: Sequence[Cue]) -> list[Cue]:
    """Remove repeated lines and merge contiguous/overlapping identical cues."""
    kept: list[tuple[Cue, tuple[object, ...] | None, float]] = []
    for raw_cue in cues:
        cue = _deduplicate_cue_lines(raw_cue)
        key = _cue_dedup_key(cue)
        source_duration = max(0.0, cue.end - cue.start)
        if key is not None:
            merged_match = False
            for index, (prev, prev_key, prev_best_dur) in enumerate(kept):
                if (
                    prev_key == key
                    and cue.start <= prev.end + _DEDUP_MERGE_GAP
                    and prev.start <= cue.end + _DEDUP_MERGE_GAP
                ):
                    prev_blanks = _blank_line_count(prev)
                    cue_blanks = _blank_line_count(cue)
                    if cue_blanks < prev_blanks or (
                        cue_blanks == prev_blanks and source_duration > prev_best_dur
                    ):
                        winner = cue
                        best_dur = source_duration
                    else:
                        winner = prev
                        best_dur = prev_best_dur
                    kept[index] = (
                        replace(
                            winner,
                            start=min(prev.start, cue.start),
                            end=max(prev.end, cue.end),
                        ),
                        key,
                        best_dur,
                    )
                    merged_match = True
                    break
            if merged_match:
                continue
        kept.append((cue, key, source_duration))
    return [cue for cue, _, _ in kept]


TRANSITION_MAX_PIXELS = 2000
TRANSITION_OVERLAP_MODES = ("sequential", "sync", "overlap")


@dataclass(frozen=True, slots=True)
class CaptionTransition:
    fade: bool = False
    move_x: int = 0
    move_y: int = 0
    duration: float = 0.25
    in_duration: float | None = None
    out_duration: float | None = None
    overlap_mode: str = "sequential"

    def __post_init__(self) -> None:
        for axis_name, pixels in (("horizontal", self.move_x), ("vertical", self.move_y)):
            if isinstance(pixels, bool) or not isinstance(pixels, int):
                raise ValueError(
                    f"O deslocamento {axis_name} deve ser um número inteiro em pixels"
                )
            if not -TRANSITION_MAX_PIXELS <= pixels <= TRANSITION_MAX_PIXELS:
                raise ValueError(
                    f"O deslocamento {axis_name} deve estar entre "
                    f"{-TRANSITION_MAX_PIXELS} e {TRANSITION_MAX_PIXELS} px"
                )
        if not math.isfinite(self.duration) or not 0.05 <= self.duration <= 2.0:
            raise ValueError(
                "A duração da transição deve estar entre 0.05 e 2.0 segundos"
            )
        for edge_name, value in (
            ("entrada (in)", self.in_duration),
            ("saída (out)", self.out_duration),
        ):
            if value is None:
                continue
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0.0 <= float(value) <= 2.0
            ):
                raise ValueError(
                    f"A duração de {edge_name} deve estar entre 0.0 e 2.0 segundos"
                )
        if self.overlap_mode not in TRANSITION_OVERLAP_MODES:
            allowed = ", ".join(TRANSITION_OVERLAP_MODES)
            raise ValueError(
                f"Modo de sobreposição inválido: {self.overlap_mode!r}; use {allowed}"
            )

    @property
    def effective_in_duration(self) -> float:
        return self.duration if self.in_duration is None else float(self.in_duration)

    @property
    def effective_out_duration(self) -> float:
        return self.duration if self.out_duration is None else float(self.out_duration)

    @property
    def enabled(self) -> bool:
        return (self.fade or self.move_x != 0 or self.move_y != 0) and (
            self.effective_in_duration > 0.0 or self.effective_out_duration > 0.0
        )


@dataclass(frozen=True, slots=True)
class CueTransitionWindow:
    render_start: float
    enter_end: float
    exit_start: float
    render_end: float
    suppress_exit_stacking: bool = False


def _sequential_window(
    cue_start: float,
    cue_end: float,
    transition: CaptionTransition,
) -> CueTransitionWindow:
    cue_len = max(0.0, cue_end - cue_start)
    if cue_len <= 0.0:
        return CueTransitionWindow(cue_start, cue_start, cue_end, cue_end, False)
    in_dur = transition.effective_in_duration
    out_dur = transition.effective_out_duration
    total_dur = in_dur + out_dur
    if total_dur > cue_len and total_dur > 0.0:
        scale = cue_len / total_dur
        in_dur *= scale
        out_dur *= scale
    return CueTransitionWindow(
        render_start=cue_start,
        enter_end=cue_start + in_dur,
        exit_start=cue_end - out_dur,
        render_end=cue_end,
        suppress_exit_stacking=False,
    )


def compute_transition_windows(
    cues: Sequence[Cue],
    transition: CaptionTransition | None,
) -> tuple[CueTransitionWindow, ...]:
    """Resolve effective enter/exit visibility windows for each cue according to overlap mode."""
    if transition is None or not transition.enabled:
        return tuple(
            CueTransitionWindow(cue.start, cue.start, cue.end, cue.end, False)
            for cue in cues
        )

    eff_in = transition.effective_in_duration
    eff_out = transition.effective_out_duration

    if transition.overlap_mode == "sequential":
        return tuple(_sequential_window(cue.start, cue.end, transition) for cue in cues)

    if transition.overlap_mode == "overlap":
        windows: list[CueTransitionWindow] = []
        for cue in cues:
            cue_len = max(0.0, cue.end - cue.start)
            in_dur = min(eff_in, cue_len)
            windows.append(
                CueTransitionWindow(
                    render_start=cue.start,
                    enter_end=cue.start + in_dur,
                    exit_start=cue.end,
                    render_end=cue.end + eff_out,
                    suppress_exit_stacking=False,
                )
            )
        return tuple(windows)

    # overlap_mode == "sync": start Cue A's exit simultaneously with Cue B's enter when close.
    sync_windows: list[CueTransitionWindow] = []
    for index, cue in enumerate(cues):
        next_cue = min(
            (candidate for candidate in cues[index + 1 :] if candidate.start > cue.start),
            key=lambda candidate: candidate.start,
            default=None,
        )
        if (
            eff_out > 0.0
            and next_cue is not None
            and next_cue.start <= cue.end + eff_out
        ):
            exit_start = next_cue.start
            in_dur = min(eff_in, max(0.0, exit_start - cue.start))
            render_end = (
                min(next_cue.end, exit_start + eff_out)
                if next_cue.end > exit_start
                else exit_start + eff_out
            )
            sync_windows.append(
                CueTransitionWindow(
                    render_start=cue.start,
                    enter_end=cue.start + in_dur,
                    exit_start=exit_start,
                    render_end=render_end,
                    suppress_exit_stacking=True,
                )
            )
        else:
            sync_windows.append(_sequential_window(cue.start, cue.end, transition))
    return tuple(sync_windows)


def evaluate_transition_window(
    at: float,
    window: CueTransitionWindow,
    transition: CaptionTransition | None,
) -> tuple[float, int, int]:
    """Compute `(opacity_multiplier, dx, dy)` at timestamp `at` using a precomputed window."""
    if transition is None or not transition.enabled:
        return 1.0, 0, 0

    in_dur = max(0.0, window.enter_end - window.render_start)
    out_dur = max(0.0, window.render_end - window.exit_start)
    if in_dur <= 0.0 and out_dur <= 0.0:
        return 1.0, 0, 0

    elapsed = at - window.render_start
    remaining_time = window.render_end - at

    if in_dur > 0.0 and elapsed < in_dur:
        progress = max(0.0, min(1.0, elapsed / in_dur))
        eased = 1.0 - (1.0 - progress) ** 3
        alpha = eased if transition.fade else 1.0
        remaining = 1.0 - eased
        return (
            alpha,
            round(-transition.move_x * remaining),
            round(-transition.move_y * remaining),
        )

    if out_dur > 0.0 and at >= window.exit_start and remaining_time > 0.0:
        progress = max(0.0, min(1.0, remaining_time / out_dur))
        exit_t = (1.0 - progress) ** 3
        alpha = (1.0 - exit_t) if transition.fade else 1.0
        return (
            alpha,
            round(transition.move_x * exit_t),
            round(transition.move_y * exit_t),
        )

    return 1.0, 0, 0


def evaluate_transition(
    cue_start: float,
    cue_end: float,
    at: float,
    transition: CaptionTransition | None,
) -> tuple[float, int, int]:
    """Compute `(opacity_multiplier, dx, dy)` for a standalone cue at timestamp `at`."""
    if transition is None or not transition.enabled:
        return 1.0, 0, 0
    window = _sequential_window(cue_start, cue_end, transition)
    return evaluate_transition_window(at, window, transition)
