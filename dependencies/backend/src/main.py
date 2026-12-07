from __future__ import annotations

import argparse
import asyncio
import logging
import math
import re
import signal
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .caption_rules import (
    TRANSITION_MAX_PIXELS, TRANSITION_OVERLAP_MODES, CaptionTransition,
    deduplicate_cues, parse_hex_color,
)
from .captions import declares_ruby, declares_vtt_region, has_complex_bidi, parse_caption_data, timestamp
from .media import probe_video, require_ffmpeg
from .models import Cue, VideoInfo
from .platforms.youtube import normalize_video_url
from .platforms.youtube_download import download_youtube
from .platforms.youtube_pot import setup_provider
from .progress import ProgressReporter, get_reporter, set_reporter
from .renderer import burn, burn_alpha_only, debug_comparison, style_from_diagnostic


def _path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _time(value: str) -> float:
    try:
        return timestamp(value) if ":" in value else float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"Timestamp inválido: {value}") from error


def _transparency(value: str) -> float:
    try:
        transparency = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"Transparência inválida: {value}; use um número não negativo"
        ) from error
    if not math.isfinite(transparency) or transparency < 0:
        raise argparse.ArgumentTypeError(
            f"Transparência inválida: {value}; use um número não negativo"
        )
    return min(100.0, transparency)


def _scale(value: str) -> float:
    try:
        scale = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"Escala inválida: {value}; use um número positivo"
        ) from error
    if not math.isfinite(scale) or scale <= 0:
        raise argparse.ArgumentTypeError(
            f"Escala inválida: {value}; use um número positivo"
        )
    return scale


def _color(value: str) -> str:
    try:
        return parse_hex_color(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _transition_pixels(value: str) -> int:
    try:
        pixels = int(value.strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"Deslocamento em pixels inválido: {value}; use um inteiro entre "
            f"{-TRANSITION_MAX_PIXELS} e {TRANSITION_MAX_PIXELS}"
        ) from error
    if not -TRANSITION_MAX_PIXELS <= pixels <= TRANSITION_MAX_PIXELS:
        raise argparse.ArgumentTypeError(
            f"Deslocamento em pixels inválido: {value}; use um inteiro entre "
            f"{-TRANSITION_MAX_PIXELS} e {TRANSITION_MAX_PIXELS}"
        )
    return pixels


def _transition_duration(value: str) -> float:
    try:
        duration = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"Duração de transição inválida: {value}; use entre 0.05 e 2.0s"
        ) from error
    if not math.isfinite(duration) or not 0.05 <= duration <= 2.0:
        raise argparse.ArgumentTypeError(
            f"Duração de transição inválida: {value}; use entre 0.05 e 2.0s"
        )
    return duration


def _transition_part_duration(value: str) -> float:
    try:
        duration = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"Duração de transição inválida: {value}; use entre 0.0 e 2.0s"
        ) from error
    if not math.isfinite(duration) or not 0.0 <= duration <= 2.0:
        raise argparse.ArgumentTypeError(
            f"Duração de transição inválida: {value}; use entre 0.0 e 2.0s"
        )
    return duration


def _viewport(value: str) -> tuple[int, int]:
    width_text, separator, height_text = value.lower().partition("x")
    try:
        width, height = int(width_text), int(height_text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"Viewport inválido: {value}; use LARGURAxALTURA"
        ) from error
    if not separator or width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError(
            f"Viewport inválido: {value}; use LARGURAxALTURA"
        )
    return width, height


def _slugify(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", normalized).strip("-")
    return slug[:150].strip("-") or "output"


def _resolve_output(args: argparse.Namespace, default_name: str) -> Path:
    extension = ".mkv" if args.alpha_only else ".mp4"
    name = args.output_name or default_name
    if name.lower().endswith(extension):
        name = name[:-len(extension)]
    return args.output_path / f"{_slugify(name)}{extension}"


def _check_output_missing(output: Path, overwrite: bool, debug_only: bool) -> None:
    if output.exists() and not overwrite and not debug_only:
        raise FileExistsError(f"{output} já existe; use --overwrite")


def _burn_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Baixa ou recebe um vídeo e queima captions em overlay RGBA com Pygame."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=_path, help="Vídeo local")
    source.add_argument("--url", help="URL do vídeo do YouTube")
    parser.add_argument("--captions", type=_path, help="WebVTT ou JSON local")
    parser.add_argument("--caption-styles", type=_path, metavar="ARQUIVO",
                        help="Sidecar JSON3 de estilos (salvo via --download-dir) para "
                             "enriquecer --captions sem baixar de novo")
    parser.add_argument("--language", help="Legenda oficial da URL, por exemplo pt-BR")
    parser.add_argument("--allow-auto-captions", action="store_true",
                        help="Aceita legenda autogerada somente se não houver uma oficial compatível")
    parser.add_argument("--pot-provider-dir", type=_path,
                        help="Diretório alternativo do provedor BgUtils")
    parser.add_argument("--cookies", type=_path, metavar="ARQUIVO",
                        help="Arquivo de cookies Netscape (exportado do browser) para autenticar com o YouTube")
    parser.add_argument("--cookies-from-browser", metavar="BROWSER",
                        help="Extrai cookies diretamente do browser: chrome, firefox, edge, etc.")
    parser.add_argument("--output-path", type=_path, default=_path("."),
                        help="Pasta de saída; sem ele usa a pasta atual do CLI")
    parser.add_argument("--output-name", metavar="NOME",
                        help="Nome do arquivo final sem extensão; sem ele usa o título "
                             "original (--url) ou o nome do vídeo de entrada (--video), "
                             "adaptado para ser seguro em qualquer sistema de arquivos")
    parser.add_argument("--download-dir", type=_path,
                        help="Preserva vídeo, VTT e estilos JSON3 baixados nesta pasta")
    parser.add_argument("--crf", type=int, default=18)
    parser.add_argument("--preset", default="medium")
    parser.add_argument("--hwaccel", choices=["auto", "nvenc", "qsv", "amf", "none"],
                        default="auto",
                        help="Encoder H.264: 'auto' detecta hardware compatível (padrão), "
                             "um nome específico força esse encoder, 'none' força libx264; "
                             "cai para libx264 automaticamente se o hardware não funcionar")
    parser.add_argument("--font", type=_path,
                        help="Força uma única fonte .ttf/.otf; sem ele respeita as famílias da faixa")
    parser.add_argument("--scale", type=_scale, default=100.0, metavar="PERCENT",
                        help="Escala visual das legendas; 100 preserva o tamanho original")
    parser.add_argument("--style-diagnostic", type=_path,
                        help="JSON criado pelo inspect para reproduzir o CSS medido")
    parser.add_argument("--transparency", type=_transparency, default=100.0, metavar="0-100",
                        help="Transparência do fundo: 0 opaco e 100 invisível (padrão)")
    parser.add_argument("--text-color", type=_color, default=None, metavar="#RRGGBB",
                        help="Cor preferível do texto em hex (ex.: #FFFF00); "
                             "usada quando a faixa não define cor autoral")
    parser.add_argument("--bold", action="store_true",
                        help="Ativa negrito como peso padrão da legenda")
    parser.add_argument("--deduplicate-lines", action="store_true",
                        help="Remove linhas repetidas no mesmo cue e cues duplicados idênticos simultâneos")
    parser.add_argument("--transition-fade", action="store_true",
                        help="Ativa transição de fade na entrada e saída de cada legenda")
    parser.add_argument("--transition-x", type=_transition_pixels, default=0,
                        metavar="PX",
                        help="Deslocamento horizontal em pixels "
                             "(< 0 esquerda, > 0 direita; padrão 0)")
    parser.add_argument("--transition-y", type=_transition_pixels, default=0,
                        metavar="PX",
                        help="Deslocamento vertical em pixels "
                             "(< 0 cima, > 0 baixo; padrão 0)")
    parser.add_argument("--transition-duration", type=_transition_duration, default=0.25,
                        metavar="SEGUNDOS",
                        help="Duração do efeito de transição em segundos (0.05 a 2.0; padrão 0.25)")
    parser.add_argument("--transition-in-duration", type=_transition_part_duration,
                        default=None, metavar="SEGUNDOS",
                        help="Duração da entrada (fade/movimento in) em segundos "
                             "(0 a 2.0; 0 desativa entrada)")
    parser.add_argument("--transition-out-duration", type=_transition_part_duration,
                        default=None, metavar="SEGUNDOS",
                        help="Duração da saída (fade/movimento out) em segundos "
                             "(0 a 2.0; 0 desativa saída)")
    parser.add_argument("--transition-overlap", choices=list(TRANSITION_OVERLAP_MODES),
                        default="sequential",
                        help="Sobreposição entre transições seguidas: "
                             "'sequential' espera terminar (padrão), 'sync' encaixa saída "
                             "e entrada no mesmo instante e 'overlap' deixa sobrepor livremente")
    parser.add_argument("--alpha-only", action="store_true",
                        help="Exporta só a legenda com transparência real, sem compor sobre o "
                             "vídeo (FFV1 lossless em .mkv; --crf/--preset/--hwaccel são ignorados)")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--debug-time", type=_time, help="Segundos ou HH:MM:SS.mmm")
    parser.add_argument("--debug-dir", type=_path, default=_path("debug"))
    parser.add_argument("--debug-only", action="store_true")
    parser.add_argument("--json-progress", action="store_true",
                        help="Emite progresso estruturado em JSON (uma linha por evento) no stdout")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def _inspect_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspeciona captions oficiais renderizadas pelo YouTube.")
    parser.add_argument("url", help="URL do vídeo; parâmetros de playlist são descartados")
    parser.add_argument("--language", required=True, help="Código BCP 47, por exemplo pt-BR")
    parser.add_argument("--output", type=_path, default=_path("diagnostics/youtube-inspection.json"))
    parser.add_argument("--duration", type=float, default=30, help="Janela de coleta em segundos")
    parser.add_argument("--start", type=_time, default=0, help="Ponto inicial do vídeo")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--screenshots", type=_path, help="Pasta para screenshots quando o DOM mudar")
    parser.add_argument("--browser-channel", help="Canal Playwright, por exemplo: chrome")
    parser.add_argument("--viewport", type=_viewport, metavar="LARGURAxALTURA",
                        help="Viewport do navegador; sem ele não há emulação de tamanho")
    parser.add_argument("--pot-provider-dir", type=_path,
                        help="Diretório alternativo do provedor BgUtils")
    parser.add_argument("--json-progress", action="store_true",
                        help="Emite progresso estruturado em JSON (uma linha por evento) no stdout")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def _setup_pot_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Instala o gerador Node usado pelo provedor automático de PO Token."
    )
    parser.add_argument("--directory", type=_path, help="Diretório alternativo de instalação")
    parser.add_argument("--json-progress", action="store_true",
                        help="Emite progresso estruturado em JSON (uma linha por evento) no stdout")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def _warn_unimplemented_features(captions: Path, cues: list[Cue], info: VideoInfo) -> None:
    if captions.suffix.lower() in {".vtt", ".webvtt"}:
        if declares_vtt_region(captions):
            logging.warning(
                "A legenda declara VTTRegion, que o renderer atual não suporta; "
                "a região será ignorada."
            )
        if declares_ruby(captions):
            logging.warning(
                "A legenda declara ruby (<ruby>/<rt>), que o renderer atual não "
                "suporta; o texto de apoio será renderizado como texto comum."
            )
    if has_complex_bidi(cues):
        logging.warning(
            "A legenda mistura texto da esquerda-para-direita com texto da "
            "direita-para-esquerda; o renderer atual não reordena bidi, então o "
            "resultado pode sair fora de ordem."
        )
    if info.sample_aspect_ratio not in (None, "1:1", "0:1"):
        logging.warning(
            "O vídeo declara sample aspect ratio %s (pixels não quadrados); o "
            "renderer atual não corrige isso, então a legenda pode sair distorcida.",
            info.sample_aspect_ratio,
        )
    if info.color_transfer in {"smpte2084", "arib-std-b67"}:
        logging.warning(
            "O vídeo é HDR (color_transfer=%s); este pipeline compõe a legenda em "
            "RGBA sRGB sem gestão de cor, então as cores e o contraste da legenda "
            "podem sair incorretos sobre o frame PQ/HLG.", info.color_transfer,
        )


async def _render(args: argparse.Namespace, video: Path, captions: Path,
                  style_path: Path | None, default_name: str) -> None:
    reporter = get_reporter()
    for path in (video, captions, style_path):
        if path is not None and not path.is_file():
            raise FileNotFoundError(path)
    output = _resolve_output(args, default_name)
    _check_output_missing(output, args.overwrite, args.debug_only)
    if not args.debug_only and video.resolve() == output.resolve():
        raise ValueError("O vídeo de entrada e a saída devem ser arquivos diferentes")
    reporter.stage("parsing", "Analisando legendas e metadados do vídeo...")
    cues = parse_caption_data(captions, style_path)
    if getattr(args, "deduplicate_lines", False):
        before = len(cues)
        cues = deduplicate_cues(cues)
        if len(cues) != before:
            logging.info("Deduplicação: %d → %d cues", before, len(cues))
    info = await asyncio.to_thread(probe_video, video)
    _warn_unimplemented_features(captions, cues, info)
    style = (
        style_from_diagnostic(args.style_diagnostic, info.width, info.height)
        if args.style_diagnostic else None
    )
    logging.info("Vídeo: %dx%d, %.3fs, %s fps; %d cues", info.width, info.height,
                 info.duration, info.fps, len(cues))
    background_transparency = args.transparency / 100.0
    caption_scale = args.scale / 100.0
    text_color = getattr(args, "text_color", None)
    bold = getattr(args, "bold", False)
    transition_fade = bool(getattr(args, "transition_fade", False))
    transition_x = int(getattr(args, "transition_x", 0))
    transition_y = int(getattr(args, "transition_y", 0))
    transition: CaptionTransition | None = None
    if transition_fade or transition_x != 0 or transition_y != 0:
        candidate = CaptionTransition(
            fade=transition_fade,
            move_x=transition_x,
            move_y=transition_y,
            duration=float(getattr(args, "transition_duration", 0.25)),
            in_duration=getattr(args, "transition_in_duration", None),
            out_duration=getattr(args, "transition_out_duration", None),
            overlap_mode=getattr(args, "transition_overlap", "sequential"),
        )
        if candidate.enabled:
            transition = candidate
    if args.debug_time is not None:
        reporter.stage("debug", "Gerando frames de comparação...")
        await debug_comparison(video, cues, info, args.debug_time,
                               args.debug_dir, args.font, style,
                               background_transparency=background_transparency,
                               caption_scale=caption_scale,
                               text_color=text_color,
                               bold=bold,
                               transition=transition)
    if args.debug_only:
        if args.debug_time is None:
            raise ValueError("--debug-only requer --debug-time")
        reporter.done(args.debug_dir, "Frames de debug gerados")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    reporter.stage("rendering", "Renderizando legendas...")
    on_progress = lambda current, total: reporter.progress("rendering", current, total)
    if args.alpha_only:
        await burn_alpha_only(output, cues, info, args.overwrite, args.font, style,
                              background_transparency=background_transparency,
                              caption_scale=caption_scale,
                              progress_callback=on_progress,
                              text_color=text_color,
                              bold=bold,
                              transition=transition)
        logging.info("MKV com alpha criado em %s", output)
    else:
        await burn(video, output, cues, info, args.crf, args.preset,
                   args.overwrite, args.font, style,
                   background_transparency=background_transparency,
                   caption_scale=caption_scale, hwaccel=args.hwaccel,
                   progress_callback=on_progress,
                   text_color=text_color,
                   bold=bold,
                   transition=transition)
        logging.info("MP4 criado em %s", output)
    reporter.done(output)


async def _run_burn(args: argparse.Namespace) -> None:
    reporter = get_reporter()
    if args.debug_only and args.debug_time is None:
        raise ValueError("--debug-only requer --debug-time")
    local_default_name = f"{args.video.stem}-legendado" if args.video else None
    known_name = args.output_name or local_default_name
    if known_name is not None:
        _check_output_missing(_resolve_output(args, known_name), args.overwrite, args.debug_only)
    if not 0 <= args.crf <= 51:
        raise ValueError("--crf deve estar entre 0 e 51")
    if args.font and not args.font.is_file():
        raise FileNotFoundError(args.font)
    if args.style_diagnostic and not args.style_diagnostic.is_file():
        raise FileNotFoundError(args.style_diagnostic)
    if args.video:
        if not args.captions:
            raise ValueError("--video requer --captions")
        url_only = [name for name, enabled in (
            ("--language", args.language is not None),
            ("--allow-auto-captions", args.allow_auto_captions),
            ("--pot-provider-dir", args.pot_provider_dir is not None),
            ("--download-dir", args.download_dir is not None),
            ("--cookies", args.cookies is not None),
            ("--cookies-from-browser", args.cookies_from_browser is not None),
        ) if enabled]
        if url_only:
            raise ValueError(f"{', '.join(url_only)} só pode ser usado com --url")
        require_ffmpeg()
        await _render(args, args.video, args.captions, args.caption_styles, local_default_name)
        return
    if not args.language:
        raise ValueError("--url requer --language")
    if args.captions:
        raise ValueError("--captions não deve ser usado com --url; a legenda será baixada")
    if args.caption_styles:
        raise ValueError(
            "--caption-styles não deve ser usado com --url; os estilos serão baixados automaticamente"
        )
    if known_name is not None and args.download_dir:
        clean_url = normalize_video_url(args.url)
        video_id = parse_qs(urlparse(clean_url).query)["v"][0]
        downloaded_video = (args.download_dir / f"{video_id}.mp4").resolve()
        if downloaded_video == _resolve_output(args, known_name).resolve():
            raise ValueError(
                "A saída não pode coincidir com o MP4 preservado em --download-dir"
            )
    require_ffmpeg()
    reporter.stage("downloading", "Baixando vídeo e legendas do YouTube...")
    if args.download_dir:
        downloaded = await asyncio.to_thread(
            download_youtube, args.url, args.language, args.download_dir,
            args.allow_auto_captions, args.pot_provider_dir,
            args.cookies, args.cookies_from_browser,
        )
        logging.info("Download preservado em %s", args.download_dir)
        await _render(args, downloaded.video, downloaded.captions, downloaded.caption_styles,
                      downloaded.title)
    else:
        with tempfile.TemporaryDirectory(prefix="burn-youtube-") as directory:
            downloaded = await asyncio.to_thread(
                download_youtube, args.url, args.language, Path(directory),
                args.allow_auto_captions, args.pot_provider_dir,
                args.cookies, args.cookies_from_browser,
            )
            await _render(args, downloaded.video, downloaded.captions, downloaded.caption_styles,
                          downloaded.title)


async def _run_inspect(args: argparse.Namespace) -> None:
    reporter = get_reporter()
    if not math.isfinite(args.duration) or args.duration <= 0:
        raise ValueError("--duration deve ser positivo")
    if not math.isfinite(args.start) or args.start < 0:
        raise ValueError("--start deve ser um timestamp não negativo")
    from .platforms.youtube_inspect import inspect_youtube

    reporter.stage("inspecting", "Inspecionando player do YouTube...")
    await inspect_youtube(args.url, args.language, args.output, args.duration, args.start,
                          args.headless, args.screenshots, args.browser_channel, args.viewport,
                          args.pot_provider_dir)
    reporter.done(args.output, "Inspeção concluída")


async def _run_setup_pot(args: argparse.Namespace) -> None:
    reporter = get_reporter()
    reporter.stage("setup_pot", "Instalando provedor PO Token...")
    await asyncio.to_thread(setup_provider, args.directory)
    reporter.done(args.directory, "Provedor PO Token configurado")


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in {"inspect", "setup-pot"} else "burn"
    parser = {"inspect": _inspect_parser, "setup-pot": _setup_pot_parser}.get(mode, _burn_parser)()
    args = parser.parse_args(sys.argv[2:] if mode != "burn" else sys.argv[1:])
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(message)s")
    reporter = ProgressReporter(enabled=getattr(args, "json_progress", False))
    token = set_reporter(reporter)
    previous_sigterm = None
    if hasattr(signal, "SIGTERM"):
        def _handle_sigterm(signum: int, frame: object) -> None:
            raise KeyboardInterrupt
        previous_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)
    try:
        runners = {"inspect": _run_inspect, "setup-pot": _run_setup_pot, "burn": _run_burn}
        asyncio.run(runners[mode](args))
        return 0
    except KeyboardInterrupt:
        reporter.error("Interrompido")
        logging.error("Interrompido")
    except Exception as error:
        reporter.error(str(error))
        logging.error("%s", error)
        if args.verbose:
            logging.exception("Detalhes")
    finally:
        if previous_sigterm is not None:
            signal.signal(signal.SIGTERM, previous_sigterm)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
