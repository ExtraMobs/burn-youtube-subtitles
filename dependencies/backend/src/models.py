from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class CaptionRun:
    text: str
    color: str | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    classes: tuple[str, ...] = ()
    timestamp: float | None = None
    font_style: int | None = None
    font_size: int | None = None
    opacity: float | None = None
    background_color: str | None = None
    background_opacity: float | None = None
    edge_type: int | None = None
    edge_color: str | None = None


@dataclass(frozen=True, slots=True)
class CaptionGeometry:
    window_position_id: int | None = None
    window_style_id: int | None = None
    anchor_point: int | None = None
    horizontal_position: float | None = None
    vertical_position: float | None = None
    justification: int | None = None
    print_direction: int | None = None
    scroll_direction: int | None = None


@dataclass(frozen=True, slots=True)
class Cue:
    start: float
    end: float
    text: str
    identifier: str | None = None
    settings: dict[str, str] = field(default_factory=dict)
    runs: tuple[CaptionRun, ...] = ()
    geometry: CaptionGeometry | None = None


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    duration: float
    fps: Fraction
    audio_codec: str | None
    frame_count: int | None = None
    sample_aspect_ratio: str | None = None
    color_transfer: str | None = None
