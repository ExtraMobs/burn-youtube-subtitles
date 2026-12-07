from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from .models import CaptionGeometry, CaptionRun, Cue
from .webvtt import _append_run


def _resolved_pens(raw: object, path: Path) -> tuple[dict[str, Any], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(pen, dict) for pen in raw):
        raise ValueError(f"JSON3 inválido em {path}: 'pens' deve ser uma lista de objetos")
    pens: list[dict[str, Any]] = raw
    cache: dict[int, dict[str, Any]] = {}
    resolving: set[int] = set()

    def resolve(index: int) -> dict[str, Any]:
        if index in cache:
            return cache[index]
        if not 0 <= index < len(pens):
            raise ValueError(f"JSON3 inválido em {path}: pen {index} não existe")
        if index in resolving:
            raise ValueError(f"JSON3 inválido em {path}: ciclo em pParentId do pen {index}")
        resolving.add(index)
        pen = pens[index]
        parent = pen.get("pParentId")
        if parent is not None and (not isinstance(parent, int) or isinstance(parent, bool)):
            raise ValueError(
                f"JSON3 inválido em {path}: pParentId do pen {index} não é inteiro"
            )
        resolved = (
            dict(resolve(parent))
            if parent is not None and parent != index
            else {}
        )
        resolved.update(pen)
        resolving.remove(index)
        cache[index] = resolved
        return resolved

    return tuple(resolve(index) for index in range(len(pens)))


def _optional_int(value: object, field: str, path: Path) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"JSON3 inválido em {path}: {field} deve ser inteiro")
    return value


def _json3_color(value: object, field: str, path: Path) -> str | None:
    color = _optional_int(value, field, path)
    if color is None:
        return None
    if not 0 <= color <= 0xFFFFFF:
        raise ValueError(f"JSON3 inválido em {path}: {field} fora de 0..16777215")
    return f"#{color:06X}"


def _json3_opacity(value: object, field: str, path: Path) -> float | None:
    alpha = _optional_int(value, field, path)
    if alpha is None:
        return None
    if not 0 <= alpha <= 255:
        raise ValueError(f"JSON3 inválido em {path}: {field} fora de 0..255")
    return alpha / 255


def _json3_runs(event: dict[str, Any], pens: Sequence[dict[str, Any]],
                path: Path, event_index: int) -> tuple[CaptionRun, ...]:
    segments = event.get("segs", [])
    if not isinstance(segments, list):
        raise ValueError(
            f"JSON3 inválido em {path}: segs do evento {event_index} não é uma lista"
        )
    default_pen_id = event.get("pPenId")
    runs: list[CaptionRun] = []
    for segment_index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise ValueError(
                f"JSON3 inválido em {path}: segmento {segment_index} do evento "
                f"{event_index} não é um objeto"
            )
        text = segment.get("utf8")
        if text in (None, ""):
            continue
        if not isinstance(text, str):
            raise ValueError(
                f"JSON3 inválido em {path}: utf8 do segmento {segment_index} do "
                f"evento {event_index} não é texto"
            )
        pen_id = segment.get("pPenId", default_pen_id)
        if pen_id is None:
            style: dict[str, Any] = {}
        else:
            if not isinstance(pen_id, int) or isinstance(pen_id, bool):
                raise ValueError(
                    f"JSON3 inválido em {path}: pPenId do segmento {segment_index} "
                    f"do evento {event_index} não é inteiro"
                )
            if not 0 <= pen_id < len(pens):
                raise ValueError(
                    f"JSON3 inválido em {path}: pPenId {pen_id} do segmento "
                    f"{segment_index} do evento {event_index} não existe"
                )
            style = pens[pen_id]
        _append_run(runs, CaptionRun(
            text=text,
            color=_json3_color(style.get("fcForeColor"), "fcForeColor", path),
            bold=bool(style.get("bAttr", False)),
            italic=bool(style.get("iAttr", False)),
            underline=bool(style.get("uAttr", False)),
            font_style=_optional_int(
                style.get("fsFontStyle", style.get("fs")), "fsFontStyle", path
            ),
            font_size=_optional_int(
                style.get("szPenSize", style.get("sz")), "szPenSize", path
            ),
            opacity=_json3_opacity(style.get("foForeAlpha"), "foForeAlpha", path),
            background_color=_json3_color(
                style.get("bcBackColor"), "bcBackColor", path
            ),
            background_opacity=_json3_opacity(
                style.get("boBackAlpha"), "boBackAlpha", path
            ),
            edge_type=_optional_int(style.get("etEdgeType"), "etEdgeType", path),
            edge_color=_json3_color(
                style.get("ecEdgeColor"), "ecEdgeColor", path
            ),
        ))
    return tuple(runs)


def _json3_number(event: dict[str, Any], field: str, path: Path,
                  event_index: int) -> float:
    value = event.get(field)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(
            f"JSON3 inválido em {path}: {field} do evento {event_index} não é numérico"
        )
    return float(value)


def _resolved_json3_objects(
    raw: object, field: str, parent_field: str, path: Path
) -> tuple[dict[str, Any], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
        raise ValueError(f"JSON3 inválido em {path}: '{field}' deve ser uma lista de objetos")
    objects: list[dict[str, Any]] = raw
    cache: dict[int, dict[str, Any]] = {}
    resolving: set[int] = set()

    def resolve(index: int) -> dict[str, Any]:
        if index in cache:
            return cache[index]
        if not 0 <= index < len(objects):
            raise ValueError(f"JSON3 inválido em {path}: {field} {index} não existe")
        if index in resolving:
            raise ValueError(f"JSON3 inválido em {path}: ciclo em {parent_field}")
        resolving.add(index)
        item = objects[index]
        parent = _optional_int(item.get(parent_field), parent_field, path)
        resolved = dict(resolve(parent)) if parent is not None and parent != index else {}
        resolved.update(item)
        resolving.remove(index)
        cache[index] = resolved
        return resolved

    return tuple(resolve(index) for index in range(len(objects)))


def _json3_reference(
    event: dict[str, Any], id_field: str, objects: Sequence[dict[str, Any]],
    object_field: str, path: Path, event_index: int,
) -> tuple[int | None, dict[str, Any]]:
    object_id = _optional_int(event.get(id_field), id_field, path)
    if object_id is None:
        return None, {}
    if not 0 <= object_id < len(objects):
        raise ValueError(
            f"JSON3 inválido em {path}: {id_field} {object_id} do evento "
            f"{event_index} não existe em {object_field}"
        )
    return object_id, objects[object_id]


def _json3_optional_number(value: object, field: str, path: Path) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"JSON3 inválido em {path}: {field} deve ser numérico")
    number = float(value)
    if not 0 <= number <= 100:
        raise ValueError(f"JSON3 inválido em {path}: {field} fora de 0..100")
    return number


def _json3_geometry(
    event: dict[str, Any], positions: Sequence[dict[str, Any]],
    styles: Sequence[dict[str, Any]], path: Path, event_index: int,
) -> CaptionGeometry | None:
    position_id, position = _json3_reference(
        event, "wpWinPosId", positions, "wpWinPositions", path, event_index
    )
    style_id, style = _json3_reference(
        event, "wsWinStyleId", styles, "wsWinStyles", path, event_index
    )
    if position_id is None and style_id is None:
        return None

    anchor = _optional_int(position.get("apPoint"), "apPoint", path)
    horizontal = _json3_optional_number(position.get("ahHorPos"), "ahHorPos", path)
    vertical = _json3_optional_number(position.get("avVerPos"), "avVerPos", path)
    coordinates = (anchor, horizontal, vertical)
    if any(value is not None for value in coordinates) and any(
        value is None for value in coordinates
    ):
        raise ValueError(
            f"JSON3 inválido em {path}: posição do evento {event_index} deve "
            "declarar apPoint, ahHorPos e avVerPos"
        )
    if anchor is not None and not 0 <= anchor <= 8:
        raise ValueError(f"JSON3 inválido em {path}: apPoint fora de 0..8")

    return CaptionGeometry(
        window_position_id=position_id,
        window_style_id=style_id,
        anchor_point=anchor,
        horizontal_position=horizontal,
        vertical_position=vertical,
        justification=_optional_int(style.get("juJustifCode"), "juJustifCode", path),
        print_direction=_optional_int(style.get("pdPrintDir"), "pdPrintDir", path),
        scroll_direction=_optional_int(style.get("sdScrollDir"), "sdScrollDir", path),
    )


def apply_json3(cues: Sequence[Cue], style_path: Path) -> list[Cue]:
    data = json.loads(style_path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError(f"JSON3 inválido em {style_path}: 'events' deve ser uma lista")
    events = data["events"]
    if len(events) != len(cues):
        raise ValueError(
            f"VTT/JSON3 incompatíveis: {len(cues)} cues em VTT e "
            f"{len(events)} eventos em {style_path}"
        )
    pens = _resolved_pens(data.get("pens"), style_path)
    positions = _resolved_json3_objects(
        data.get("wpWinPositions"), "wpWinPositions", "wpParentId", style_path
    )
    styles = _resolved_json3_objects(
        data.get("wsWinStyles"), "wsWinStyles", "wsParentId", style_path
    )
    enriched: list[Cue] = []
    for index, (cue, event) in enumerate(zip(cues, events, strict=True)):
        if not isinstance(event, dict):
            raise ValueError(
                f"JSON3 inválido em {style_path}: evento {index} não é um objeto"
            )
        start_ms = _json3_number(event, "tStartMs", style_path, index)
        duration_ms = _json3_number(event, "dDurationMs", style_path, index)
        cue_start_ms = cue.start * 1000
        cue_duration_ms = (cue.end - cue.start) * 1000
        if abs(cue_start_ms - start_ms) > 1 or abs(cue_duration_ms - duration_ms) > 1:
            raise ValueError(
                f"VTT/JSON3 incompatíveis no índice {index}: "
                f"VTT início={cue_start_ms:.3f}ms duração={cue_duration_ms:.3f}ms; "
                f"JSON3 início={start_ms:.3f}ms duração={duration_ms:.3f}ms "
                "(tolerância 1ms)"
            )
        geometry = _json3_geometry(event, positions, styles, style_path, index)
        enriched.append(Cue(
            cue.start,
            cue.end,
            cue.text,
            cue.identifier,
            cue.settings,
            _json3_runs(event, pens, style_path, index),
            geometry,
        ))
    return enriched
