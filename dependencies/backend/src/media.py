from __future__ import annotations

import json
import logging
import math
import os
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

from .models import VideoInfo


LOG = logging.getLogger(__name__)
_MILLISECOND = Fraction(1, 1000)


def require_ffmpeg() -> tuple[str, str]:
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        bin_dir = os.environ.get("FFMPEG_BIN_DIR", "").strip()
        if bin_dir:
            ffmpeg = ffmpeg or shutil.which("ffmpeg", path=bin_dir)
            ffprobe = ffprobe or shutil.which("ffprobe", path=bin_dir)
    if not ffmpeg or not ffprobe:
        raise RuntimeError("ffmpeg e ffprobe não foram encontrados no PATH")
    return ffmpeg, ffprobe


def require_libx264(ffmpeg: str, pixel_format: str) -> None:
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-h", "encoder=libx264"],
        capture_output=True, text=True, encoding="utf-8",
    )
    details = result.stdout + result.stderr
    if "Encoder libx264 " not in details:
        raise RuntimeError("O FFmpeg instalado não possui o encoder libx264")
    formats = next((line.partition(":")[2].split() for line in details.splitlines()
                    if "Supported pixel formats:" in line), [])
    if pixel_format not in formats:
        raise RuntimeError(f"O libx264 instalado não aceita o pixel format {pixel_format}")


def _positive_fraction(value: object) -> Fraction | None:
    try:
        rate = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        return None
    return rate if rate > 0 else None


def _frame_rate_candidates(stream: dict[str, object]) -> tuple[Fraction, ...]:
    average = _positive_fraction(stream.get("avg_frame_rate"))
    nominal = _positive_fraction(stream.get("r_frame_rate"))
    rates = tuple(dict.fromkeys(rate for rate in (nominal, average) if rate))
    if not rates:
        raise ValueError("ffprobe não informou um framerate válido")
    return rates


def _declared_frame_count(stream: dict[str, object]) -> int | None:
    try:
        count = int(str(stream.get("nb_frames")))
    except (TypeError, ValueError):
        return None
    return count if count > 0 else None


def _timestamp_quantum(
    timestamps: list[Fraction], stream_time_base: Fraction | None
) -> Fraction | None:
    """Return the coarsest timestamp grid affecting packet PTS values.

    Remuxing a 1 ms container (MKV/WebM) into MP4 with `-c:v copy` often
    upscales `time_base` (e.g. `1/16000`) while preserving millisecond-rounded
    timestamps, so detect millisecond-quantized deltas explicitly.
    """
    first = timestamps[0]
    inferred = (
        _MILLISECOND
        if len(timestamps) >= 2
        and all(((timestamp - first) * 1000).denominator == 1 for timestamp in timestamps)
        else None
    )
    if stream_time_base is None:
        return inferred
    if inferred is None:
        return stream_time_base
    return max(stream_time_base, inferred)


def _cfr_tolerance(interval: Fraction, quantum: Fraction | None) -> Fraction:
    tolerance = interval / 50
    if quantum is not None and quantum < interval and interval % quantum != 0:
        tolerance = max(tolerance, min(quantum * 2, interval / 4))
    return tolerance


def _derived_rate_candidates(
    timestamps: list[Fraction], header_rates: tuple[Fraction, ...]
) -> tuple[Fraction, ...]:
    """Derive clean integer or NTSC rational rates from packet span when container
    headers (e.g. Matroska with 1 ms duration rounding) report a slightly perturbed
    rate like 22171/739 instead of 30/1."""
    span = timestamps[-1] - timestamps[0]
    if span <= 0:
        return ()
    span_rate = Fraction(len(timestamps) - 1, 1) / span
    best_header_distance = min(abs(rate - span_rate) for rate in header_rates)
    raw_candidates = (
        Fraction(round(span_rate), 1),
        Fraction(round(span_rate * Fraction(1001, 1000)) * 1000, 1001),
    )
    candidates: list[Fraction] = []
    for candidate in sorted(raw_candidates, key=lambda rate: abs(rate - span_rate)):
        if (
            candidate > 0
            and candidate not in header_rates
            and candidate not in candidates
            and abs(candidate - span_rate) < best_header_distance
            and any(abs(candidate - rate) <= rate / 100 for rate in header_rates)
        ):
            candidates.append(candidate)
    return tuple(candidates)


def _verify_packet_timestamps(
    ffprobe: str, path: Path, rates: tuple[Fraction, ...], declared_count: int | None,
    time_base: Fraction | None = None,
) -> tuple[Fraction, int]:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "V:0",
         "-show_entries", "packet=pts_time", "-of", "json", str(path)],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )
    packets = json.loads(result.stdout).get("packets", [])
    timestamps = sorted(
        Fraction(str(packet["pts_time"]))
        for packet in packets
        if isinstance(packet, dict) and packet.get("pts_time") not in {None, "N/A"}
    )
    if len(timestamps) != len(packets):
        raise ValueError("Nem todos os pacotes de vídeo possuem PTS; contagem insegura")
    if declared_count is not None and declared_count != len(timestamps):
        raise ValueError(
            f"Contagem de frames inconsistente: stream={declared_count}, pacotes={len(timestamps)}"
        )
    if not timestamps:
        raise ValueError("Não foi possível confirmar que o vídeo usa framerate constante")
    if len(timestamps) == 1:
        return rates[0], 1
    first = timestamps[0]
    quantum = _timestamp_quantum(timestamps, time_base)
    for rate in (*rates, *_derived_rate_candidates(timestamps, rates)):
        interval = Fraction(1, 1) / rate
        tolerance = _cfr_tolerance(interval, quantum)
        if all(abs((timestamp - first) - index * interval) <= tolerance
               for index, timestamp in enumerate(timestamps)):
            return rate, len(timestamps)
    raise ValueError(
        "Vídeo VFR detectado pelos timestamps; o renderer atual aceita somente vídeo CFR"
    )


def _duration(stream: dict[str, object], container: dict[str, object]) -> float:
    for value in (stream.get("duration"), container.get("duration")):
        try:
            duration = float(str(value))
        except (TypeError, ValueError):
            continue
        if math.isfinite(duration) and duration > 0:
            return duration
    return 0.0


def _effective_dimensions(stream: dict[str, object]) -> tuple[int, int]:
    width, height = int(stream["width"]), int(stream["height"])
    side_data = stream.get("side_data_list")
    tags = stream.get("tags")
    rotations: list[object] = []
    if isinstance(side_data, list):
        rotations.extend(item.get("rotation") for item in side_data if isinstance(item, dict))
    if isinstance(tags, dict):
        rotations.append(tags.get("rotate"))
    rotation = next((value for value in rotations if value is not None), 0)
    try:
        quarter_turn = round(float(str(rotation))) % 360 in {90, 270}
    except (TypeError, ValueError):
        quarter_turn = False
    return (height, width) if quarter_turn else (width, height)


def _is_attached_picture(stream: dict[str, object]) -> bool:
    disposition = stream.get("disposition")
    return bool(disposition.get("attached_pic")) if isinstance(disposition, dict) else False


def probe_video(path: Path) -> VideoInfo:
    _, ffprobe = require_ffmpeg()
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((stream for stream in streams
                  if stream.get("codec_type") == "video" and not _is_attached_picture(stream)), None)
    if not video:
        raise ValueError(f"Arquivo sem stream de vídeo: {path}")
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    width, height = _effective_dimensions(video)
    duration = _duration(video, data.get("format", {}))
    rate, frame_count = _verify_packet_timestamps(
        ffprobe, path, _frame_rate_candidates(video), _declared_frame_count(video),
        _positive_fraction(video.get("time_base")),
    )
    return VideoInfo(width, height, duration, rate,
                     audio.get("codec_name") if audio else None,
                     frame_count, video.get("sample_aspect_ratio"),
                     video.get("color_transfer"))


def original_frame(video: Path, at: float, output: Path) -> None:
    ffmpeg, _ = require_ffmpeg()
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(video), "-ss", f"{at:.3f}",
                    "-map", "0:V:0", "-frames:v", "1", str(output)], check=True)


def create_temporary_sibling(output: Path, suffix: str = ".tmp.mp4") -> Path:
    with tempfile.NamedTemporaryFile(
        dir=output.parent, prefix=f".{output.stem}-", suffix=suffix, delete=False
    ) as temporary_file:
        return Path(temporary_file.name)


def replace_file(
    source: Path, destination: Path, *, attempts: int = 10, delay: float = 0.2
) -> None:
    for attempt in range(attempts):
        try:
            source.replace(destination)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def unlink_file(path: Path, *, attempts: int = 10, delay: float = 0.2) -> None:
    for attempt in range(attempts):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError as error:
            if attempt == attempts - 1:
                LOG.warning("Não foi possível remover arquivo temporário %s: %s", path, error)
                return
            time.sleep(delay)


def normalize_mp4_aac(source: Path, output: Path) -> None:
    """Keep the downloaded video stream and guarantee MP4 with AAC audio."""
    if source.resolve() == output.resolve():
        raise ValueError("O vídeo de origem e o arquivo de saída devem ser diferentes")
    ffmpeg, _ = require_ffmpeg()
    info = probe_video(source)
    audio = ["-c:a", "copy"] if info.audio_codec == "aac" else ["-c:a", "aac", "-b:a", "320k"]
    if info.audio_codec:
        LOG.info("Áudio baixado: %s → %s", info.audio_codec, "AAC preservado" if info.audio_codec == "aac" else "AAC 320k")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = create_temporary_sibling(output, ".tmp.mp4")
    try:
        result = subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(source), "-map", "0:V:0",
             "-map", "0:a:0?", "-map_metadata", "0", "-map_chapters", "0", "-c:v", "copy",
             *audio, "-movflags", "+faststart", str(temporary)],
            capture_output=True, text=True, encoding="utf-8",
        )
        if result.returncode:
            raise RuntimeError(
                f"Não foi possível normalizar o download para MP4/AAC:\n{result.stderr.strip()}"
            )
        replace_file(temporary, output)
    finally:
        unlink_file(temporary)
