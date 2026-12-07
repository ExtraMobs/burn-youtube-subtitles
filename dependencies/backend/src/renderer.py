from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import subprocess
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from .caption_rules import CaptionTransition
from .media import (
    create_temporary_sibling, original_frame, replace_file, require_ffmpeg,
    require_libx264, unlink_file,
)
from .models import Cue, VideoInfo
from .progress import get_reporter
from .pygame_renderer import PygameCaptionRenderer


LOG = logging.getLogger(__name__)
WINDOW_STYLE = {"fontFamily", "fontSize", "fontStyle", "fontWeight", "lineHeight",
                "letterSpacing", "color", "opacity", "textShadow", "textAlign"}
SEGMENT_STYLE = {"background", "backgroundColor", "padding", "paddingTop", "paddingRight",
                 "paddingBottom", "paddingLeft", "borderRadius", "boxShadow"}


def style_from_diagnostic(
    path: Path, output_width: int, output_height: int
) -> dict[str, dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    observations = data.get("observations", [])
    if not observations:
        raise ValueError(f"Diagnóstico sem observações de texto: {path}")
    observation = next((item for item in observations if "segment" in item.get("className", "")), None)
    if not observation:
        observation = next((item for item in observations
                            if item.get("style", {}).get("backgroundColor") not in
                            {None, "rgba(0, 0, 0, 0)", "transparent"}), observations[0])
    relative = observation.get("relativeRect", {})
    rectangle = observation.get("rect", {})
    relative_width = float(relative.get("width") or 0)
    pixel_width = float(rectangle.get("width") or 0)
    relative_height = float(relative.get("height") or 0)
    pixel_height = float(rectangle.get("height") or 0)
    source_width = pixel_width / relative_width if relative_width else 0
    source_height = pixel_height / relative_height if relative_height else 0
    if source_width:
        scale = output_width / source_width
    elif source_height:
        scale = output_height / source_height
    else:
        scale = 1

    def scaled(value: str) -> str:
        return re.sub(r"(-?\d+(?:\.\d+)?)px",
                      lambda match: f"{float(match.group(1)) * scale:.3f}px", value)

    source = observation["style"]
    return {
        "window": {key: scaled(str(source[key])) for key in WINDOW_STYLE if source.get(key)},
        "segment": {key: scaled(str(source[key])) for key in SEGMENT_STYLE if source.get(key)},
    }


def _rate(value: Fraction | float) -> Fraction:
    return value if isinstance(value, Fraction) else Fraction(value).limit_denominator(1_000_000)


def _pixel_format(info: VideoInfo) -> str:
    return "yuv420p" if info.width % 2 == 0 and info.height % 2 == 0 else "yuv444p"


_HWACCEL_ENCODERS = {"nvenc": "h264_nvenc", "qsv": "h264_qsv", "amf": "h264_amf"}


def _quality_flags(encoder: str, crf: int, preset: str) -> list[str]:
    """Map the CLI's --crf/--preset knobs onto each encoder's own rate-control options."""
    if encoder == "h264_nvenc":
        return ["-preset", "p4", "-rc", "vbr", "-cq", str(crf)]
    if encoder == "h264_qsv":
        return ["-global_quality", str(crf)]
    if encoder == "h264_amf":
        return ["-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf), "-qp_b", str(crf)]
    return ["-preset", preset, "-crf", str(crf)]


def _probe_hwaccel(
    ffmpeg: str, encoder: str, pixel_format: str,
    width: int = 256, height: int = 256,
) -> bool:
    """A build can list an encoder without a working driver behind it; only a real
    throwaway encode tells us whether the hardware actually works. Default to
    256x256 (above NVENC's minimum frame dimensions) when no video dimensions are
    supplied, or probe with the video's actual dimensions so out-of-range sizes
    fall back cleanly to libx264."""
    result = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", f"color=c=black:s={width}x{height}:d=0.1",
         "-frames:v", "1", "-pix_fmt", pixel_format, "-c:v", encoder, "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8",
    )
    return result.returncode == 0


def _select_encoder(
    ffmpeg: str, pixel_format: str, hwaccel: str | None,
    *, width: int | None = None, height: int | None = None,
) -> str:
    """'auto' probes each hardware encoder in priority order and uses the first that
    actually works; a named encoder only probes itself; 'none' (or unset) skips straight
    to libx264. Any hardware failure always falls back to libx264."""
    if not hwaccel or hwaccel == "none":
        return "libx264"
    candidates = _HWACCEL_ENCODERS.values() if hwaccel == "auto" else (_HWACCEL_ENCODERS[hwaccel],)
    for encoder in candidates:
        ok = (
            _probe_hwaccel(ffmpeg, encoder, pixel_format, width, height)
            if width is not None and height is not None
            else _probe_hwaccel(ffmpeg, encoder, pixel_format)
        )
        if ok:
            LOG.info("Usando encoder de hardware %s", encoder)
            return encoder
    if hwaccel == "auto":
        LOG.info("Nenhum encoder de hardware compatível encontrado; usando libx264 (software)")
    else:
        LOG.warning("Encoder de hardware %s indisponível nesta máquina; usando libx264 (software)", hwaccel)
    return "libx264"


def _ffmpeg_command(ffmpeg: str, video: Path, output: Path, info: VideoInfo,
                    overwrite: bool, encoder: str, crf: int, preset: str) -> list[str]:
    frame_rate = _rate(info.fps)
    copy_audio = info.audio_codec in {"aac", "mp3", "ac3", "eac3", "alac"}
    audio_options = ["-c:a", "copy"] if copy_audio else ["-c:a", "aac", "-b:a", "192k"]
    LOG.info("Áudio: %s", "cópia direta" if copy_audio else
             f"AAC (origem: {info.audio_codec or 'sem áudio'})")
    return [
        ffmpeg, "-y" if overwrite else "-n", "-loglevel", "error", "-i", str(video),
        "-f", "rawvideo", "-pix_fmt", "rgba",
        "-video_size", f"{info.width}x{info.height}",
        "-framerate", f"{frame_rate.numerator}/{frame_rate.denominator}",
        "-i", "pipe:0",
        "-filter_complex",
        "[0:V:0][1:v]overlay=0:0:eof_action=pass:shortest=0:repeatlast=0:format=auto[v]",
        "-map", "[v]", "-map", "0:a:0?", "-map_metadata", "0", "-map_chapters", "0",
        "-c:v", encoder, *_quality_flags(encoder, crf, preset),
        "-pix_fmt", _pixel_format(info),
        *audio_options, "-movflags", "+faststart", str(output),
    ]


def _validate_destination(video: Path, output: Path, overwrite: bool) -> None:
    if video.resolve() == output.resolve():
        raise ValueError("O vídeo de entrada e o arquivo de saída devem ser diferentes")
    if output.suffix.lower() != ".mp4":
        raise ValueError("A saída deve ter extensão .mp4")
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} já existe; use --overwrite")


def _temporary_output(output: Path, suffix: str = ".tmp.mp4") -> Path:
    return create_temporary_sibling(output, suffix)


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=10)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()


async def _stream_frames(command: list[str], renderer: PygameCaptionRenderer, total: int,
                         frame_rate: Fraction, temporary: Path, output: Path,
                         overwrite: bool,
                         progress_callback: Callable[[int, int], None] | None = None) -> None:
    """Feed each frame's RGBA raw frames into an already-built ffmpeg command's stdin,
    then atomically replace `output` with the result. Shared by burn() (composites onto a
    source video) and burn_alpha_only() (encodes the overlay alone) — both need the
    same careful pipe/error handling, only the ffmpeg command differs."""
    process: asyncio.subprocess.Process | None = None
    stderr_task: asyncio.Task[bytes] | None = None
    render_frame = getattr(renderer, "frame_rgba", renderer.frame)
    try:
        get_reporter().temp_file(temporary)
        process = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        assert process.stdin and process.stderr
        stderr_task = asyncio.create_task(process.stderr.read())
        progress_step = max(1, total // 100)
        try:
            for frame_number in range(total):
                process.stdin.write(render_frame(float(Fraction(frame_number, 1) / frame_rate)))
                await process.stdin.drain()
                current = frame_number + 1
                if progress_callback and (current == 1 or current == total or current % progress_step == 0):
                    progress_callback(current, total)
                if frame_number and frame_number % max(1, total // 10) == 0:
                    LOG.info("Renderização: %d%%", round(frame_number * 100 / total))
        except (BrokenPipeError, ConnectionResetError) as error:
            process.stdin.close()
            await _stop_process(process)
            stderr = (await stderr_task).decode(errors="replace")
            raise RuntimeError(f"FFmpeg interrompeu o pipe de imagens:\n{stderr.strip()}") from error
        process.stdin.close()
        return_code = await process.wait()
        stderr = (await stderr_task).decode(errors="replace")
        if return_code:
            raise RuntimeError(f"FFmpeg terminou com código {return_code}:\n{stderr.strip()}")
        if output.exists() and not overwrite:
            raise FileExistsError(f"{output} já existe; use --overwrite")
        await asyncio.to_thread(replace_file, temporary, output)
    except BaseException:
        if process:
            if process.stdin:
                process.stdin.close()
            await _stop_process(process)
        if stderr_task and not stderr_task.done():
            await stderr_task
        raise
    finally:
        await asyncio.to_thread(unlink_file, temporary)


async def burn(video: Path, output: Path, cues: list[Cue], info: VideoInfo,
               crf: int = 18, preset: str = "medium", overwrite: bool = False,
               font_path: Path | None = None,
               style: dict[str, dict[str, str]] | None = None,
               background_transparency: float = 0.0,
               caption_scale: float = 1.0,
               hwaccel: str | None = None,
               progress_callback: Callable[[int, int], None] | None = None,
               text_color: str | None = None,
               bold: bool = False,
               transition: CaptionTransition | None = None) -> None:
    _validate_destination(video, output, overwrite)
    ffmpeg, _ = require_ffmpeg()
    frame_rate = _rate(info.fps)
    if frame_rate <= 0 or info.duration <= 0:
        raise ValueError("FPS ou duração inválidos no vídeo")
    pixel_format = _pixel_format(info)
    require_libx264(ffmpeg, pixel_format)
    encoder = _select_encoder(
        ffmpeg, pixel_format, hwaccel, width=info.width, height=info.height,
    )
    total = getattr(info, "frame_count", None) or math.ceil(info.duration * float(frame_rate))
    renderer = PygameCaptionRenderer(
        cues, info.width, info.height, font_path, style,
        background_transparency=background_transparency,
        caption_scale=caption_scale,
        text_color=text_color,
        bold=bold,
        transition=transition,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_output(output)
    command = _ffmpeg_command(ffmpeg, video, temporary, info, True, encoder, crf, preset)
    await _stream_frames(command, renderer, total, frame_rate, temporary, output, overwrite,
                         progress_callback=progress_callback)


def _validate_alpha_destination(output: Path, overwrite: bool) -> None:
    if output.suffix.lower() != ".mkv":
        raise ValueError("A saída deve ter extensão .mkv")
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} já existe; use --overwrite")


async def burn_alpha_only(output: Path, cues: list[Cue], info: VideoInfo,
                          overwrite: bool = False, font_path: Path | None = None,
                          style: dict[str, dict[str, str]] | None = None,
                          background_transparency: float = 0.0,
                          caption_scale: float = 1.0,
                          progress_callback: Callable[[int, int], None] | None = None,
                          text_color: str | None = None,
                          bold: bool = False,
                          transition: CaptionTransition | None = None) -> None:
    """Encode just the caption overlay, with real alpha, as lossless FFV1/gbrap in a
    Matroska container — no source video or audio involved. Verified round-trip: FFV1
    with a native RGB pixel format (gbrap) survives byte-identical, unlike yuva420p
    (chroma-subsampled, off by a couple of levels) or VP9 (its WebM alpha side-channel
    didn't survive a plain ffmpeg decode at all in testing)."""
    _validate_alpha_destination(output, overwrite)
    ffmpeg, _ = require_ffmpeg()
    frame_rate = _rate(info.fps)
    if frame_rate <= 0 or info.duration <= 0:
        raise ValueError("FPS ou duração inválidos no vídeo")
    total = getattr(info, "frame_count", None) or math.ceil(info.duration * float(frame_rate))
    renderer = PygameCaptionRenderer(
        cues, info.width, info.height, font_path, style,
        background_transparency=background_transparency,
        caption_scale=caption_scale,
        text_color=text_color,
        bold=bold,
        transition=transition,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_output(output, ".tmp.mkv")
    command = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba",
        "-video_size", f"{info.width}x{info.height}",
        "-framerate", f"{frame_rate.numerator}/{frame_rate.denominator}",
        "-i", "pipe:0", "-c:v", "ffv1", "-pix_fmt", "gbrap", str(temporary),
    ]
    await _stream_frames(command, renderer, total, frame_rate, temporary, output, overwrite,
                         progress_callback=progress_callback)


async def debug_comparison(video: Path, cues: list[Cue], info: VideoInfo, at: float,
                           directory: Path, font_path: Path | None = None,
                           style: dict[str, dict[str, str]] | None = None,
                           background_transparency: float = 0.0,
                           caption_scale: float = 1.0,
                           text_color: str | None = None,
                           bold: bool = False,
                           transition: CaptionTransition | None = None) -> None:
    if not 0 <= at < info.duration:
        raise ValueError(
            f"Timestamp de debug fora do vídeo (0 <= t < {info.duration:.3f}s)"
        )
    directory.mkdir(parents=True, exist_ok=True)
    original = directory / f"original-{at:.3f}.png"
    overlay = directory / f"overlay-{at:.3f}.png"
    composite = directory / f"composite-{at:.3f}.png"
    await asyncio.to_thread(original_frame, video, at, original)
    renderer = PygameCaptionRenderer(
        cues, info.width, info.height, font_path, style,
        background_transparency=background_transparency,
        caption_scale=caption_scale,
        text_color=text_color,
        bold=bold,
        transition=transition,
    )
    overlay.write_bytes(renderer.frame(at))
    ffmpeg, _ = require_ffmpeg()
    process = await asyncio.create_subprocess_exec(
        ffmpeg, "-y", "-loglevel", "error", "-i", str(original), "-i", str(overlay),
        "-filter_complex", "[0:v][1:v]overlay=0:0:format=auto", "-frames:v", "1", str(composite),
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await process.communicate()
    if process.returncode:
        raise RuntimeError(stderr.decode(errors="replace"))
    LOG.info("Comparação salva em %s", directory)
