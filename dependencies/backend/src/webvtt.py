from __future__ import annotations

import html
import re
from dataclasses import replace
from pathlib import Path
from typing import Sequence

from .models import CaptionRun, Cue


_TIMING = re.compile(
    r"^(?P<start>(?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})\s+-->\s+"
    r"(?P<end>(?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})(?:\s+(?P<settings>.*))?$"
)
_TAG = re.compile(r"<(/?)(?:b|i|u|c(?:\.[^ >]+)?|v(?:\s+[^>]*)?|lang(?:\s+[^>]*)?|ruby|rt)>|<\d{2}:\d{2}(?::\d{2})?\.\d{3}>", re.I)
# Kept separate from _TAG (which also matches ruby/rt, among other tags, to strip
# them during parsing) because this one is used to *detect* ruby specifically.
_RUBY_TAG = re.compile(r"<(/?)(?:ruby|rt)>", re.I)
_STYLE_RULE = re.compile(
    r"::cue\(\s*(?:c)?(?P<classes>(?:\.[^\s.)]+)+)\s*\)\s*\{(?P<body>.*?)\}",
    re.I | re.S,
)
_COLOR = re.compile(r"(?:^|;)\s*color\s*:\s*(?P<value>[^;!}]+)", re.I)

ColorRule = tuple[frozenset[str], str]


def declares_vtt_region(path: Path) -> bool:
    raw = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n[ \t]*\n", raw)
    return any(
        lines[0].strip() == "REGION" and not any("-->" in line for line in lines[1:])
        for block in blocks
        if (lines := block.splitlines())
    )


def declares_ruby(path: Path) -> bool:
    raw = path.read_text(encoding="utf-8-sig")
    return bool(_RUBY_TAG.search(raw))


def timestamp(value: str) -> float:
    parts = value.replace(",", ".").split(":")
    if len(parts) == 2:
        hours, minutes, seconds = 0, int(parts[0]), float(parts[1])
    elif len(parts) == 3:
        hours, minutes, seconds = int(parts[0]), int(parts[1]), float(parts[2])
    else:
        raise ValueError(f"Timestamp inválido: {value}")
    return hours * 3600 + minutes * 60 + seconds


def _safe_text(value: str) -> str:
    """Keep basic WebVTT emphasis while escaping arbitrary markup."""
    tokens: list[str] = []

    def hold(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.lower().startswith(("<c", "</c", "<v", "</v", "<lang", "</lang")):
            token = ""
        elif token.startswith("<") and token[1:3].isdigit():
            token = ""
        tokens.append(token)
        return f"\x00{len(tokens) - 1}\x00"

    value = _TAG.sub(hold, value)
    value = html.escape(value, quote=False)
    for index, token in enumerate(tokens):
        value = value.replace(f"\x00{index}\x00", token)
    return value


def _color_rules(raw: str) -> tuple[ColorRule, ...]:
    rules: list[ColorRule] = []
    for match in _STYLE_RULE.finditer(raw):
        color = _COLOR.search(match.group("body"))
        if color:
            classes = frozenset(part for part in match.group("classes").split(".") if part)
            rules.append((classes, color.group("value").strip()))
    return tuple(rules)


def _resolved_color(classes: tuple[str, ...], rules: Sequence[ColorRule]) -> str | None:
    present = frozenset(classes)
    color = None
    for required, value in rules:
        if required <= present:
            color = value
    return color


def _same_style(left: CaptionRun, right: CaptionRun) -> bool:
    return (
        left.color == right.color
        and left.bold == right.bold
        and left.italic == right.italic
        and left.underline == right.underline
        and left.classes == right.classes
        and left.timestamp == right.timestamp
        and left.font_style == right.font_style
        and left.font_size == right.font_size
        and left.opacity == right.opacity
        and left.background_color == right.background_color
        and left.background_opacity == right.background_opacity
        and left.edge_type == right.edge_type
        and left.edge_color == right.edge_color
    )


def _append_run(runs: list[CaptionRun], run: CaptionRun) -> None:
    if runs and _same_style(runs[-1], run):
        runs[-1] = replace(runs[-1], text=runs[-1].text + run.text)
    else:
        runs.append(run)


def _parse_runs(value: str, color_rules: Sequence[ColorRule]) -> tuple[CaptionRun, ...]:
    runs: list[CaptionRun] = []
    class_stack: list[tuple[str, ...]] = []
    bold = italic = underline = 0
    run_timestamp: float | None = None

    def append(text: str) -> None:
        if not text:
            return
        classes = tuple(dict.fromkeys(name for group in class_stack for name in group))
        run = CaptionRun(
            html.unescape(text),
            _resolved_color(classes, color_rules),
            bold > 0,
            italic > 0,
            underline > 0,
            classes,
            run_timestamp,
        )
        _append_run(runs, run)

    offset = 0
    for match in _TAG.finditer(value):
        append(value[offset:match.start()])
        token = match.group(0)
        lowered = token.lower()
        if token[1:3].isdigit():
            try:
                run_timestamp = timestamp(token[1:-1])
            except ValueError:
                append(token)
        elif lowered == "<b>":
            bold += 1
        elif lowered == "</b>":
            bold = max(0, bold - 1)
        elif lowered == "<i>":
            italic += 1
        elif lowered == "</i>":
            italic = max(0, italic - 1)
        elif lowered == "<u>":
            underline += 1
        elif lowered == "</u>":
            underline = max(0, underline - 1)
        elif lowered.startswith("<c") and not lowered.startswith("</c"):
            class_stack.append(tuple(part for part in token[2:-1].split(".") if part))
        elif lowered == "</c>" and class_stack:
            class_stack.pop()
        offset = match.end()
    append(value[offset:])
    return tuple(runs)


def parse_webvtt(path: Path) -> list[Cue]:
    raw = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    if not raw.lstrip().startswith("WEBVTT"):
        raise ValueError(f"{path} não começa com WEBVTT")
    blocks = re.split(r"\n{2,}", raw.strip())
    color_rules = _color_rules(raw)
    cues: list[Cue] = []
    for block in blocks[1:]:
        lines = block.splitlines()
        if not lines or lines[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        timing_index = 0 if "-->" in lines[0] else 1
        if timing_index >= len(lines):
            continue
        match = _TIMING.match(lines[timing_index].strip())
        if not match:
            continue
        settings = {}
        for item in (match.group("settings") or "").split():
            if ":" in item:
                key, value = item.split(":", 1)
                settings[key] = value
        start, end = timestamp(match.group("start")), timestamp(match.group("end"))
        if end <= start:
            raise ValueError(f"Cue termina antes de começar: {lines[timing_index]}")
        payload = "\n".join(lines[timing_index + 1 :])
        cues.append(Cue(start, end, _safe_text(payload),
                        lines[0] if timing_index else None, settings,
                        _parse_runs(payload, color_rules)))
    if not cues:
        raise ValueError(f"Nenhum cue válido em {path}")
    return cues
