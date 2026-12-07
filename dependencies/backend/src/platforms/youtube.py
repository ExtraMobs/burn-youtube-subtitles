from __future__ import annotations

import math
from typing import Any
from urllib.parse import parse_qs, urlparse


def normalize_video_url(value: str) -> str:
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme.lower() not in {"http", "https"}:
        host = ""
    if host in {"youtu.be", "www.youtu.be"}:
        parts = [part for part in parsed.path.split("/") if part]
        video_id = parts[0] if parts else ""
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        parts = [part for part in parsed.path.split("/") if part]
        if parsed.path in {"/watch", "/watch/"}:
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        elif len(parts) >= 2 and parts[0] in {"shorts", "embed", "live"}:
            video_id = parts[1]
        else:
            video_id = ""
    else:
        video_id = ""
    if not video_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for char in video_id):
        raise ValueError("Informe uma URL válida de um vídeo do YouTube")
    return f"https://www.youtube.com/watch?v={video_id}"


def _validate_start(start: float, duration: float) -> None:
    if math.isfinite(duration) and duration > 0 and start >= duration:
        raise ValueError(
            f"--start ({start:.3f}s) deve ser menor que a duração do vídeo "
            f"({duration:.3f}s)"
        )


def choose_official_track(tracks: list[dict[str, Any]], language: str) -> dict[str, Any]:
    official = [track for track in tracks if track.get("kind") != "asr"]
    language_lower = language.lower()
    chosen = next((t for t in official if t["languageCode"].lower() == language_lower), None)
    if not chosen:
        base = language_lower.split("-", 1)[0]
        chosen = next((t for t in official if t["languageCode"].lower().split("-", 1)[0] == base), None)
    if not chosen:
        automatic = [track for track in tracks if track.get("kind") == "asr"]
        available = ", ".join(f'{t["languageCode"]} ({t["name"]})' for t in official) or "nenhuma"
        generated = ", ".join(
            f'{t["languageCode"]} ({t["name"]})' for t in automatic
        ) or "nenhuma"
        raise ValueError(
            f"Não há legenda oficial para '{language}'. "
            f"Faixas oficiais: {available}. Faixas autogeradas (não utilizadas): {generated}"
        )
    return chosen
