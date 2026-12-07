from __future__ import annotations

import io
import logging
import math
import os
from collections import OrderedDict
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path
from typing import Iterable, Mapping, Sequence

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame
import pygame.freetype

from .caption_rules import (
    BLUR_SCALE, PIXELS, BoxPlacement, CaptionAppearance, CaptionTransition,
    Shadow, compute_transition_windows, cue_runs, edge_shadows,
    evaluate_transition_window, explicit_lines, fractional_offset,
    parse_hex_color, pixel_value, place_box, resolve_blur_radius,
    resolve_color, resolve_overlaps, settings_with_geometry, snap_direction,
    tokens, width_limit, with_opacity,
)
from .models import CaptionRun, Cue


LOG = logging.getLogger(__name__)
_PREPARED_CACHE_LIMIT = 64
_ROBOTO_DIR = Path(__file__).parent / "assets" / "roboto"
_ROBOTO_FILES = {
    (False, False): "Roboto-Regular.ttf",
    (True, False): "Roboto-Bold.ttf",
    (False, True): "Roboto-Italic.ttf",
    (True, True): "Roboto-BoldItalic.ttf",
}
_YOUTUBE_FONT_DIR = Path(__file__).parent / "assets" / "youtube_fonts"
_YOUTUBE_FONT_FILES = {
    1: ("CutiveMono-Regular.ttf", "CutiveMono-Regular.ttf"),
    2: ("NotoSerif.ttf", "NotoSerif-Italic.ttf"),
    3: ("DroidSansMono.ttf", "DroidSansMono.ttf"),
    5: ("ComingSoon-Regular.ttf", "ComingSoon-Regular.ttf"),
    6: ("DancingScript.ttf", "DancingScript.ttf"),
    7: ("CarroisGothicSC-Regular.ttf", "CarroisGothicSC-Regular.ttf"),
}
_FONT_STYLE_CODES = (None, 1, 2, 3, 4, 5, 6, 7)
_NOTO_SANS_DIR = Path(__file__).parent / "assets" / "noto_sans"
_NOTO_SANS_FILES = {
    False: "NotoSans-Regular.ttf",
    True: "NotoSans-Italic.ttf",
}
_NOTO_SYMBOLS_FILES = (
    "NotoSansSymbols-Regular.ttf",
    "NotoSansSymbols2-Regular.ttf",
    "NotoSansCanadianAboriginal-Regular.ttf",
)
# Format/zero-width characters that must stay invisible and must not force a
# font switch: soft hyphen, ZWNJ/ZWJ, variation selectors, word joiner & co.
_FORMAT_CHARS = frozenset(
    "\u00ad\u200c\u200d"
    + "".join(map(chr, range(0xFE00, 0xFE10)))
    + "".join(map(chr, range(0x2060, 0x2065)))
)


@dataclass(frozen=True, slots=True)
class _RenderedRun:
    image: pygame.Surface
    rect: pygame.Rect
    offset: int
    backgrounds: tuple[tuple[int, int, tuple[int, int, int, int]], ...]
    advance: int

    @property
    def width(self) -> int:
        return self.advance


@dataclass(frozen=True, slots=True)
class _PreparedCue:
    index: int
    lines: tuple[tuple[_RenderedRun, ...], ...]
    widths: tuple[int, ...]
    placement: BoxPlacement
    line_box_heights: tuple[int, ...]
    baselines: tuple[int, ...]
    box_width: int
    box_height: int
    snap_direction: bool | None

    @property
    def bounds(self) -> pygame.Rect:
        return pygame.Rect(
            self.placement.x, self.placement.y, self.box_width, self.box_height
        )


def _translate_alpha(
    surface: pygame.Surface, fraction_x: float, fraction_y: float
) -> pygame.Surface:
    if fraction_x == 0 and fraction_y == 0:
        return surface
    translated = pygame.Surface(
        (
            surface.get_width() + int(fraction_x > 0),
            surface.get_height() + int(fraction_y > 0),
        ),
        pygame.SRCALPHA,
        32,
    )
    translated.fill((0, 0, 0, 0))
    for x, weight_x in ((0, 1 - fraction_x), (1, fraction_x)):
        for y, weight_y in ((0, 1 - fraction_y), (1, fraction_y)):
            alpha = round(255 * weight_x * weight_y)
            if not alpha:
                continue
            weighted = surface.copy()
            weighted.fill(
                (255, 255, 255, alpha),
                special_flags=pygame.BLEND_RGBA_MULT,
            )
            translated.blit(weighted, (x, y), special_flags=pygame.BLEND_RGBA_ADD)
    return translated


def _cap_height(font: pygame.freetype.Font) -> float:
    metrics = font.get_metrics("H", size=100)
    return metrics[0][3] if metrics and metrics[0] else 0.0


class PygameCaptionRenderer:
    def __init__(self, cues: Sequence[Cue], width: int, height: int,
                 font_path: Path | None = None,
                 style: Mapping[str, Mapping[str, str]] | None = None,
                 background_transparency: float = 0.0,
                 caption_scale: float = 1.0,
                 text_color: str | None = None,
                 bold: bool = False,
                 transition: CaptionTransition | None = None) -> None:
        if width <= 0 or height <= 0:
            raise ValueError("Dimensões inválidas para o overlay")
        if not 0.0 <= background_transparency <= 1.0:
            raise ValueError("A transparência do fundo deve estar entre 0 e 1")
        if not math.isfinite(caption_scale) or caption_scale <= 0:
            raise ValueError("A escala das legendas deve ser positiva")
        resolved_text_color: tuple[int, int, int, int] | None = None
        if text_color is not None:
            normalized = parse_hex_color(text_color)
            resolved_text_color = resolve_color(normalized, (254, 254, 254, 255))
        pygame.freetype.init()
        self.cues = tuple(cues)
        self.width = width
        self.height = height
        self.transition = transition if (transition and transition.enabled) else None
        self._windows = compute_transition_windows(self.cues, self.transition)
        appearance = CaptionAppearance.measured(width, height, style)
        self._base_appearance = appearance
        self.appearance = replace(
            appearance,
            font_size=max(1, round(appearance.font_size * caption_scale)),
            horizontal_padding=max(
                0, round(appearance.horizontal_padding * caption_scale)
            ),
            vertical_padding=max(
                0, round(appearance.vertical_padding * caption_scale)
            ),
            line_gap=max(0, round(appearance.line_gap * caption_scale)),
            text_color=resolved_text_color or appearance.text_color,
            background_color=(
                *appearance.background_color[:3],
                round(255 * (1.0 - background_transparency)),
            ),
            default_bold=appearance.default_bold or bold,
        )
        window_style = style.get("window", {}) if style else {}
        loaded: dict[Path, pygame.freetype.Font] = {}
        self.fonts: dict[
            tuple[int | None, bool, bool], pygame.freetype.Font
        ] = {}
        self._synthetic_styles: dict[tuple[int | None, bool, bool], int] = {}

        def load(path: Path) -> pygame.freetype.Font:
            if path not in loaded:
                loaded[path] = pygame.freetype.Font(
                    str(path), self.appearance.font_size
                )
            return loaded[path]

        if font_path:
            if not font_path.is_file():
                raise FileNotFoundError(font_path)
            custom_font = load(font_path)
            for family in _FONT_STYLE_CODES:
                for bold, italic in _ROBOTO_FILES:
                    key = family, bold, italic
                    self.fonts[key] = custom_font
                    self._synthetic_styles[key] = (
                        (pygame.freetype.STYLE_STRONG if bold else 0)
                        | (pygame.freetype.STYLE_OBLIQUE if italic else 0)
                    )
        else:
            for family in _FONT_STYLE_CODES:
                for (bold, italic), roboto_name in _ROBOTO_FILES.items():
                    key = family, bold, italic
                    if family in (None, 4):
                        path = _ROBOTO_DIR / roboto_name
                        synthetic = 0
                    else:
                        regular, italic_name = _YOUTUBE_FONT_FILES[family]
                        path = _YOUTUBE_FONT_DIR / (italic_name if italic else regular)
                        synthetic = pygame.freetype.STYLE_STRONG if bold else 0
                        if italic and regular == italic_name:
                            synthetic |= pygame.freetype.STYLE_OBLIQUE
                    self.fonts[key] = load(path)
                    self._synthetic_styles[key] = synthetic
        self._fallback_fonts: dict[bool, pygame.freetype.Font] = {
            italic: load(_NOTO_SANS_DIR / name)
            for italic, name in _NOTO_SANS_FILES.items()
        }
        self._symbol_fonts: tuple[pygame.freetype.Font, ...] = tuple(
            load(_NOTO_SANS_DIR / name) for name in _NOTO_SYMBOLS_FILES
        )
        self._glyph_cache: dict[tuple[int, str], bool] = {}
        self._uncovered_reported: set[str] = set()
        # The bundled JSON3 category fonts are not metric-matched to Roboto:
        # the same pixel size yields visibly different glyph heights. YouTube's
        # player normalizes this; reproduce it by scaling each family so its
        # cap height ("H") matches Roboto's at the same nominal size.
        reference_cap = _cap_height(self.fonts[(None, False, False)])
        self._font_scale: dict[int, float] = {}
        for font in loaded.values():
            cap = _cap_height(font)
            self._font_scale[id(font)] = (
                reference_cap / cap if cap and reference_cap else 1.0
            )
        LOG.info(
            "Fontes das captions: %s",
            ", ".join(sorted({str(font.path) for font in loaded.values()})),
        )
        natural_line_height = max(
            self.fonts[(None, bold, italic)].get_sized_height(
                self.appearance.font_size
            )
            for bold, italic in _ROBOTO_FILES
        )
        line_height_value = window_style.get("lineHeight")
        self._base_line_height_override = (
            max(1, pixel_value(line_height_value, 1))
            if line_height_value and PIXELS.search(line_height_value) else None
        )
        self._line_height_override = (
            max(1, round(self._base_line_height_override * caption_scale))
            if self._base_line_height_override is not None else None
        )
        self.line_height = max(
            1, self._line_height_override or natural_line_height
        )
        self._cue_surface = pygame.Surface(
            (self.width, self.height), pygame.SRCALPHA, 32
        )
        self._cue_surface.fill((0, 0, 0, 0))
        self._frame_surface = pygame.Surface(
            (self.width, self.height), pygame.SRCALPHA, 32
        )
        self._frame_surface.fill((0, 0, 0, 0))
        self._prepared_cache: OrderedDict[int, _PreparedCue] = OrderedDict()
        self._empty_rgba: bytes | None = None
        self._last_rgba_key: tuple[tuple[int, int, int, int, bool], ...] | None = None
        self._last_rgba_bytes: bytes | None = None
        self._empty_png: bytes | None = None
        self._last_png_key: tuple[tuple[int, int, int, int, bool], ...] | None = None
        self._last_png_bytes: bytes | None = None

    def active(self, at: float) -> tuple[int, ...]:
        return tuple(
            index for index, window in enumerate(self._windows)
            if window.render_start <= at < window.render_end
        )

    def _font_style(
        self, run: CaptionRun, base_size: bool = False
    ) -> tuple[pygame.freetype.Font, int, int]:
        bold = run.bold or self.appearance.default_bold
        family = run.font_style if run.font_style in _FONT_STYLE_CODES else None
        key = family, bold, run.italic
        style = pygame.freetype.STYLE_UNDERLINE if run.underline else pygame.freetype.STYLE_NORMAL
        style |= self._synthetic_styles[key]
        size = (
            self._base_appearance.font_size
            if base_size else self.appearance.font_size
        )
        if run.font_size and run.font_size > 0:
            # Regra do player (captions.js): fontSizeIncrement = sz/100 - 1,
            # aplicado como 1 + 0.25*increment — amplitude 4x menor que o ratio.
            size = max(1, round(size * (1 + 0.25 * (run.font_size / 100 - 1))))
        return self.fonts[key], style, size

    def _covers(self, font: pygame.freetype.Font, character: str) -> bool:
        cache_key = (id(font), character)
        covered = self._glyph_cache.get(cache_key)
        if covered is None:
            covered = font.get_metrics(character)[0] is not None
            self._glyph_cache[cache_key] = covered
        return covered

    def _fallback_style(self, run: CaptionRun) -> int:
        style = pygame.freetype.STYLE_UNDERLINE if run.underline else pygame.freetype.STYLE_NORMAL
        if run.bold or self.appearance.default_bold:
            style |= pygame.freetype.STYLE_STRONG
        return style

    def _fallback_chain(
        self, run: CaptionRun
    ) -> tuple[tuple[pygame.freetype.Font, int], ...]:
        style = self._fallback_style(run)
        return (
            (self._fallback_fonts[run.italic], style),
            *((font, style) for font in self._symbol_fonts),
        )

    def _piece_font_style(
        self,
        run: CaptionRun,
        character: str,
        primary: tuple[pygame.freetype.Font, int],
        current: tuple[pygame.freetype.Font, int] | None,
    ) -> tuple[pygame.freetype.Font, int] | None:
        if character in _FORMAT_CHARS:
            candidates = (
                ([current] if current else [])
                + [primary]
                + list(self._fallback_chain(run))
            )
            for font, style in candidates:
                if self._covers(font, character):
                    return font, style
            return None  # invisible everywhere: drop instead of drawing tofu
        if self._covers(primary[0], character):
            return primary
        for font, style in self._fallback_chain(run):
            if self._covers(font, character):
                return font, style
        if character not in self._uncovered_reported:
            self._uncovered_reported.add(character)
            LOG.warning(
                "Nenhuma fonte cobre U+%04X; o glifo .notdef será renderizado",
                ord(character),
            )
        return self._fallback_chain(run)[0]

    def _split_by_glyph_coverage(
        self, run: CaptionRun, base_size: bool = False
    ) -> list[tuple[CaptionRun, pygame.freetype.Font, int, int]]:
        primary_font, primary_style, size = self._font_style(run, base_size)
        if not run.text:
            return [(run, primary_font, primary_style, size)]
        pieces: list[tuple[CaptionRun, pygame.freetype.Font, int, int]] = []
        text = ""
        current: tuple[pygame.freetype.Font, int] | None = None
        for character in run.text:
            chosen = self._piece_font_style(
                run, character, (primary_font, primary_style), current
            )
            if chosen is None:
                continue
            if text and chosen != current:
                assert current is not None
                pieces.append(self._piece(run, text, current, size))
                text = ""
            text += character
            current = chosen
        if text:
            assert current is not None
            pieces.append(self._piece(run, text, current, size))
        return pieces

    def _piece(
        self,
        run: CaptionRun,
        text: str,
        font_style: tuple[pygame.freetype.Font, int],
        size: int,
    ) -> tuple[CaptionRun, pygame.freetype.Font, int, int]:
        font, style = font_style
        scaled = max(1, round(size * self._font_scale.get(id(font), 1.0)))
        return replace(run, text=text), font, style, scaled

    def _typographic_groups(
        self, runs: Sequence[CaptionRun], base_size: bool = False
    ) -> Iterable[tuple[pygame.freetype.Font, int, int, list[CaptionRun]]]:
        pieces = [
            piece
            for run in runs
            for piece in self._split_by_glyph_coverage(run, base_size)
        ]
        key = lambda item: (item[1], item[2], item[3])
        for (font, style, size), grouped in groupby(pieces, key=key):
            yield font, style, size, [item[0] for item in grouped]

    @staticmethod
    def _text_width(text: str, font: pygame.freetype.Font, style: int, size: int) -> int:
        return font.get_rect(text, style=style, size=size).width

    def _measure(self, runs: Sequence[CaptionRun]) -> int:
        return sum(
            self._text_width("".join(run.text for run in grouped), font, style, size)
            for font, style, size, grouped in self._typographic_groups(runs)
        )

    def _render_group(
        self, runs: Sequence[CaptionRun], font: pygame.freetype.Font,
        style: int, size: int
    ) -> _RenderedRun:
        text = "".join(run.text for run in runs)
        glyphs, rect = font.render(
            text, (255, 255, 255, 255), style=style, size=size
        )
        foreground = glyphs.copy()
        shadow_spans: list[tuple[int, int, tuple[Shadow, ...]]] = []
        backgrounds: list[tuple[int, int, tuple[int, int, int, int]]] = []
        padding = 0
        start = 0
        prefix = ""
        for index, run in enumerate(runs):
            prefix += run.text
            end = (
                foreground.get_width()
                if index == len(runs) - 1
                else self._text_width(prefix, font, style, size)
            )
            end = min(foreground.get_width(), max(start, end))
            background = resolve_color(run.background_color, self.appearance.background_color)
            backgrounds.append((
                start,
                end,
                (
                    *background[:3],
                    round(255 * run.background_opacity)
                    if run.background_opacity is not None
                    and run.background_opacity > 0
                    else self.appearance.background_color[3],
                ),
            ))
            if end > start:
                color = resolve_color(run.color, self.appearance.text_color)
                if run.opacity is not None:
                    color = with_opacity(
                        color, min(1.0, max(0.0, run.opacity))
                    )
                foreground.fill(
                    color,
                    pygame.Rect(start, 0, end - start, foreground.get_height()),
                    special_flags=pygame.BLEND_RGBA_MULT,
                )
                if run.edge_color:
                    dark = light = resolve_color(
                        run.edge_color, (34, 34, 34, color[3])
                    )
                else:
                    dark = (34, 34, 34, color[3])
                    light = (204, 204, 204, color[3])
                shadows = edge_shadows(
                    run.edge_type, self.appearance.font_size, dark, light
                )
                shadow_spans.append((start, end, shadows))
                for dx, dy, css_blur, _, _ in shadows:
                    blur_radius = resolve_blur_radius(css_blur)
                    spread = math.ceil(
                        2 * blur_radius / BLUR_SCALE
                    )
                    padding = max(
                        padding,
                        math.ceil(abs(dx) + spread) + 1,
                        math.ceil(abs(dy) + spread) + 1,
                    )
            start = end

        if padding == 0:
            return _RenderedRun(
                foreground, rect, 0, tuple(backgrounds), foreground.get_width()
            )

        outlined = pygame.Surface(
            (
                foreground.get_width() + 2 * padding,
                foreground.get_height() + 2 * padding,
            ),
            pygame.SRCALPHA,
            32,
        )
        outlined.fill((0, 0, 0, 0))
        for start, end, shadows in shadow_spans:
            if not shadows:
                continue
            glyph = glyphs.subsurface(
                pygame.Rect(start, 0, end - start, glyphs.get_height())
            ).copy()
            if not glyph.get_width() or not glyph.get_height():
                continue
            high_glyph = pygame.transform.scale(
                glyph,
                (
                    glyph.get_width() * BLUR_SCALE,
                    glyph.get_height() * BLUR_SCALE,
                ),
            )
            rendered: dict[
                tuple[float, float, int, tuple[int, int, int, int]],
                pygame.Surface,
            ] = {}
            for dx, dy, css_blur, color, repeats in reversed(shadows):
                whole_x, fraction_x = fractional_offset(dx)
                whole_y, fraction_y = fractional_offset(dy)
                blur_radius = resolve_blur_radius(css_blur)
                key = fraction_x, fraction_y, blur_radius, color
                if key not in rendered:
                    spread = math.ceil(
                        2 * blur_radius / BLUR_SCALE
                    )
                    width = glyph.get_width() + 2 * spread
                    height = glyph.get_height() + 2 * spread
                    high_shadow = pygame.Surface(
                        (
                            width * BLUR_SCALE,
                            height * BLUR_SCALE,
                        ),
                        pygame.SRCALPHA,
                        32,
                    )
                    high_shadow.fill((0, 0, 0, 0))
                    high_shadow.blit(
                        high_glyph,
                        (
                            spread * BLUR_SCALE,
                            spread * BLUR_SCALE,
                        ),
                    )
                    if blur_radius:
                        high_shadow = pygame.transform.gaussian_blur(
                            high_shadow, blur_radius, False
                        )
                    shadow = pygame.transform.smoothscale(
                        high_shadow, (width, height)
                    )
                    shadow = _translate_alpha(
                        shadow, fraction_x, fraction_y
                    )
                    if color[3] < 255:
                        shadow.fill(
                            (255, 255, 255, color[3]),
                            special_flags=pygame.BLEND_RGBA_MULT,
                        )
                    rendered[key] = pygame.transform.solid_overlay(
                        shadow, color, keep_alpha=True
                    )
                spread = math.ceil(
                    2 * blur_radius / BLUR_SCALE
                )
                destination = (
                    padding + start + whole_x - spread,
                    padding + whole_y - spread,
                )
                for _ in range(repeats):
                    outlined.blit(rendered[key], destination)
        outlined.blit(foreground, (padding, padding))
        outlined_rect = rect.copy()
        outlined_rect.y += padding
        return _RenderedRun(
            outlined, outlined_rect, -padding, tuple(backgrounds), foreground.get_width()
        )

    def _render_line(self, runs: Sequence[CaptionRun]) -> tuple[list[_RenderedRun], int]:
        rendered: list[_RenderedRun] = []
        group_offset = 0
        for font, style, size, grouped in self._typographic_groups(runs):
            painted = self._render_group(grouped, font, style, size)
            rendered.append(replace(painted, offset=group_offset + painted.offset))
            group_offset += painted.width
        return rendered, group_offset

    def _line_metrics(
        self, runs: Sequence[CaptionRun], base_size: bool = False
    ) -> tuple[int, int]:
        groups = list(self._typographic_groups(
            runs or (CaptionRun(""),), base_size
        ))
        ascender = max(
            max(0, font.get_sized_ascender(size))
            for font, _, size, _ in groups
        )
        descender = max(
            max(0, -font.get_sized_descender(size))
            for font, _, size, _ in groups
        )
        natural_height = max(
            ascender + descender,
            *(font.get_sized_height(size) for font, _, size, _ in groups),
        )
        line_height_override = (
            self._base_line_height_override
            if base_size else self._line_height_override
        )
        line_height = line_height_override or natural_height
        baseline = ascender + (line_height - ascender - descender) // 2
        return line_height, baseline

    def _split_token(self, token: Sequence[CaptionRun], maximum: int) -> list[list[CaptionRun]]:
        chunks: list[list[CaptionRun]] = []
        current: list[CaptionRun] = []
        for run in token:
            for character in run.text:
                piece = replace(run, text=character)
                candidate = [*current, piece]
                if current and self._measure(candidate) > maximum:
                    chunks.append(current)
                    current = []
                if current and replace(current[-1], text="") == replace(piece, text=""):
                    current[-1] = replace(current[-1], text=current[-1].text + character)
                else:
                    current.append(piece)
        if current:
            chunks.append(current)
        return chunks

    def _wrap(self, runs: Sequence[CaptionRun], maximum: int) -> list[list[CaptionRun]]:
        if self._measure(runs) <= maximum:
            return [list(runs)]
        lines: list[list[CaptionRun]] = [[]]
        pending_space: list[CaptionRun] = []
        for is_space, token in tokens(runs):
            if is_space:
                if lines[-1]:
                    pending_space = token
                continue
            if lines[-1] and self._measure([*lines[-1], *pending_space, *token]) > maximum:
                lines.append([])
                pending_space = []
            if not lines[-1] and self._measure(token) > maximum:
                chunks = self._split_token(token, maximum)
                lines[-1].extend(chunks[0])
                lines.extend(chunks[1:])
            else:
                lines[-1].extend(pending_space)
                lines[-1].extend(token)
            pending_space = []
        return lines

    def _prepare_cue(self, index: int) -> _PreparedCue:
        cue = self.cues[index]
        # Internal timestamps classify :past/:future; they do not hide runs without CSS.
        runs = cue_runs(cue)
        appearance = self.appearance
        settings = (
            settings_with_geometry(cue.settings, cue.geometry)
            if cue.geometry else cue.settings
        )
        maximum = max(1, width_limit(self.width, settings)
                      - 2 * appearance.horizontal_padding)
        lines = [wrapped
                 for explicit in explicit_lines(runs)
                 for wrapped in self._wrap(explicit, maximum)]
        prepared = [self._render_line(line) for line in lines]
        rendered = [line for line, _ in prepared]
        widths = [width for _, width in prepared]
        metrics = [self._line_metrics(line) for line in lines]
        line_box_heights = [
            line_height + 2 * appearance.vertical_padding
            for line_height, _ in metrics
        ]
        baselines = [
            baseline + appearance.vertical_padding for _, baseline in metrics
        ]
        position_line_height = 1
        line_setting = settings.get("line", "").split(",", 1)[0]
        if line_setting.lstrip("-").isdigit():
            base_metrics = [
                self._line_metrics(line, base_size=True) for line in lines
            ]
            position_line_height = max((
                line_height + 2 * self._base_appearance.vertical_padding
                for line_height, _ in base_metrics
            ), default=1) + self._base_appearance.line_gap
        box_width = max((width + 2 * appearance.horizontal_padding for width in widths), default=1)
        box_height = sum(line_box_heights) + max(0, len(lines) - 1) * appearance.line_gap
        placement = place_box(
            self.width, self.height, box_width, box_height,
            position_line_height,
            appearance.bottom_margin, settings,
        )
        return _PreparedCue(
            index,
            tuple(tuple(line) for line in rendered),
            tuple(widths),
            placement,
            tuple(line_box_heights),
            tuple(baselines),
            box_width,
            box_height,
            snap_direction(settings),
        )

    def _draw_prepared(
        self, surface: pygame.Surface, cue: _PreparedCue, opacity: float
    ) -> None:
        if opacity <= 0:
            return
        layer = self._cue_surface
        appearance = self.appearance
        dirty: pygame.Rect | None = None
        y = cue.placement.y
        for line, text_width, line_box_height, baseline_offset in zip(
            cue.lines, cue.widths, cue.line_box_heights, cue.baselines, strict=True
        ):
            line_width = text_width + 2 * appearance.horizontal_padding
            if cue.placement.text_align == "left":
                x = cue.placement.x
            elif cue.placement.text_align == "right":
                x = cue.placement.x + cue.box_width - line_width
            else:
                x = cue.placement.x + (cue.box_width - line_width) // 2
            text_x = x + appearance.horizontal_padding
            if line:
                cursor = 0
                for run_index, run in enumerate(line):
                    for span_index, (start, end, color) in enumerate(run.backgrounds):
                        left = (
                            appearance.horizontal_padding
                            if run_index == 0 and span_index == 0 else 0
                        )
                        right = (
                            appearance.horizontal_padding
                            if run_index == len(line) - 1
                            and span_index == len(run.backgrounds) - 1 else 0
                        )
                        background = pygame.Rect(
                            text_x + cursor + start - left,
                            y,
                            end - start + left + right,
                            line_box_height,
                        )
                        pygame.draw.rect(layer, color, background)
                        dirty = background if dirty is None else dirty.union(background)
                    cursor += run.width
            else:
                background = pygame.Rect(x, y, line_width, line_box_height)
                pygame.draw.rect(layer, appearance.background_color, background)
                dirty = background if dirty is None else dirty.union(background)
            baseline = y + baseline_offset
            for run in line:
                painted = layer.blit(
                    run.image, (text_x + run.offset, baseline - run.rect.y)
                )
                dirty = painted if dirty is None else dirty.union(painted)
            y += line_box_height + appearance.line_gap
        if dirty is None or not (dirty := dirty.clip(layer.get_rect())):
            return
        layer.set_alpha(round(opacity * 255))
        surface.blit(layer, dirty.topleft, dirty)
        layer.fill((0, 0, 0, 0), dirty)

    def _prepare_cue_cached(self, index: int) -> _PreparedCue:
        cached = self._prepared_cache.get(index)
        if cached is not None:
            self._prepared_cache.move_to_end(index)
            return cached
        prepared = self._prepare_cue(index)
        self._prepared_cache[index] = prepared
        if len(self._prepared_cache) > _PREPARED_CACHE_LIMIT:
            self._prepared_cache.popitem(last=False)
        return prepared

    def _frame_state(self, at: float) -> tuple[tuple[int, int, int, int, bool], ...]:
        active_indices = self.active(at)
        if not active_indices:
            return ()
        base_opacity = self.appearance.opacity
        if self.transition is None:
            alpha_byte = max(0, min(255, round(base_opacity * 255)))
            return tuple((index, alpha_byte, 0, 0, False) for index in active_indices)
        state: list[tuple[int, int, int, int, bool]] = []
        for index in active_indices:
            window = self._windows[index]
            alpha_mult, dx, dy = evaluate_transition_window(
                at, window, self.transition
            )
            alpha_byte = max(0, min(255, round(base_opacity * alpha_mult * 255)))
            in_exit_tail = window.suppress_exit_stacking and at >= window.exit_start
            state.append((index, alpha_byte, dx, dy, in_exit_tail))
        return tuple(state)

    def _render_surface(
        self, frame_state: tuple[tuple[int, int, int, int, bool], ...]
    ) -> pygame.Surface:
        surface = self._frame_surface
        surface.fill((0, 0, 0, 0))
        if not frame_state:
            return surface
        prepared = [
            self._prepare_cue_cached(index) for index, _, _, _, _ in frame_state
        ]
        stack_positions = [
            pos
            for pos, (_, _, _, _, in_exit_tail) in enumerate(frame_state)
            if not in_exit_tail
        ]
        stack_cues = [prepared[pos] for pos in stack_positions]
        boxes = [
            (cue.placement.x, cue.placement.y, cue.box_width, cue.box_height)
            for cue in stack_cues
        ]
        directions = [cue.snap_direction for cue in stack_cues]
        steps = [
            cue.line_box_heights[0] if cue.line_box_heights else 0
            for cue in stack_cues
        ]
        resolved_stack_ys = resolve_overlaps(boxes, steps, directions, self.height)
        resolved_ys: list[int | None] = [cue.placement.y for cue in prepared]
        for pos, resolved_y in zip(stack_positions, resolved_stack_ys, strict=True):
            resolved_ys[pos] = resolved_y
        for cue, y, (_, alpha_byte, dx, dy, _) in zip(
            prepared, resolved_ys, frame_state, strict=True
        ):
            if y is None or alpha_byte <= 0:
                continue
            if y != cue.placement.y or dx != 0 or dy != 0:
                cue = replace(
                    cue,
                    placement=replace(
                        cue.placement,
                        x=cue.placement.x + dx,
                        y=y + dy,
                    ),
                )
            self._draw_prepared(surface, cue, alpha_byte / 255.0)
        return surface

    def frame_rgba(self, at: float) -> bytes:
        frame_state = self._frame_state(at)
        if not frame_state:
            if self._empty_rgba is None:
                self._empty_rgba = bytes(self.width * self.height * 4)
            return self._empty_rgba
        if frame_state == self._last_rgba_key and self._last_rgba_bytes is not None:
            return self._last_rgba_bytes
        payload = pygame.image.tobytes(self._render_surface(frame_state), "RGBA")
        self._last_rgba_key = frame_state
        self._last_rgba_bytes = payload
        return payload

    def frame(self, at: float) -> bytes:
        frame_state = self._frame_state(at)
        if not frame_state:
            if self._empty_png is None:
                buffer = io.BytesIO()
                pygame.image.save(self._render_surface(()), buffer, "overlay.png")
                self._empty_png = buffer.getvalue()
            return self._empty_png
        if frame_state == self._last_png_key and self._last_png_bytes is not None:
            return self._last_png_bytes
        buffer = io.BytesIO()
        pygame.image.save(self._render_surface(frame_state), buffer, "overlay.png")
        payload = buffer.getvalue()
        self._last_png_key = frame_state
        self._last_png_bytes = payload
        return payload
