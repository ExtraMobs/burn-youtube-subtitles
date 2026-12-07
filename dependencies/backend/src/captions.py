from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Sequence

from .json3 import apply_json3
from .models import CaptionRun, Cue
from .webvtt import _parse_runs, _safe_text, declares_ruby, declares_vtt_region, parse_webvtt, timestamp

__all__ = [
    "declares_vtt_region", "declares_ruby", "has_complex_bidi", "timestamp",
    "parse_webvtt", "parse_caption_data",
]


def has_complex_bidi(cues: Sequence[Cue]) -> bool:
    """True if any cue mixes strong left-to-right and strong right-to-left/Arabic
    text — genuine bidi reordering, which this renderer does not implement."""
    for cue in cues:
        text = "".join(run.text for run in cue.runs) or cue.text
        categories = {unicodedata.bidirectional(character) for character in text}
        if "L" in categories and categories & {"R", "AL"}:
            return True
    return False


def parse_caption_data(path: Path, style_path: Path | None = None) -> list[Cue]:
    if path.suffix.lower() in {".vtt", ".webvtt"}:
        cues = parse_webvtt(path)
        return apply_json3(cues, style_path) if style_path else cues
    if style_path is not None:
        raise ValueError("style_path JSON3 só pode enriquecer captions WebVTT")
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("cues", data) if isinstance(data, dict) else data
        cues = []
        for item in items:
            payload = str(item["text"])
            runs = _parse_runs(payload, ()) or (CaptionRun(""),)
            cues.append(Cue(float(item["start"]), float(item["end"]), _safe_text(payload),
                            item.get("id"), dict(item.get("settings", {})), runs))
        return cues
    raise ValueError("Captions devem ser .vtt, .webvtt ou .json")
