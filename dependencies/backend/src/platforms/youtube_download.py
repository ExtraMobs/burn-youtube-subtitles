from __future__ import annotations

import logging
import shutil
import tempfile
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from ..media import normalize_mp4_aac
from .youtube import normalize_video_url
from .youtube_pot import configured_provider, running_provider


LOG = logging.getLogger(__name__)
MEDIA_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}


@dataclass(frozen=True, slots=True)
class DownloadedYoutubeMedia:
    video: Path
    captions: Path
    language: str
    title: str
    automatic_captions: bool
    caption_styles: Path | None = None


class _YtDlpLogger:
    def __init__(self) -> None:
        self.warnings: list[str] = []

    def debug(self, message: str) -> None:
        LOG.debug("yt-dlp: %s", message)

    def info(self, message: str) -> None:
        LOG.debug("yt-dlp: %s", message)

    def warning(self, message: str) -> None:
        self.warnings.append(message)
        LOG.debug("yt-dlp: %s", message)

    def error(self, message: str) -> None:
        LOG.error("yt-dlp: %s", message)

    @property
    def subtitles_need_po_token(self) -> bool:
        return any("po token" in warning.lower()
                   and ("subtitle" in warning.lower() or "subs" in warning.lower())
                   for warning in self.warnings)


def _matching_language(tracks: dict[str, Any], language: str) -> str | None:
    tracks = {code: formats for code, formats in tracks.items() if code != "live_chat"}
    requested = language.lower()
    if exact := next((code for code in tracks if code.lower() == requested), None):
        return exact
    base = requested.split("-", 1)[0]
    if generic := next((code for code in tracks if code.lower() == base), None):
        return generic
    if original := next((code for code in tracks if code.lower() == f"{base}-orig"), None):
        return original
    return next((code for code in tracks if code.lower().split("-", 1)[0] == base), None)


def choose_subtitle(subtitles: dict[str, Any], automatic_captions: dict[str, Any],
                    language: str, allow_automatic: bool = False) -> tuple[str, bool]:
    if official := _matching_language(subtitles, language):
        return official, False
    if allow_automatic and (automatic := _matching_language(automatic_captions, language)):
        return automatic, True
    official_languages = {code: formats for code, formats in subtitles.items() if code != "live_chat"}
    official = ", ".join(sorted(official_languages, key=str.lower)) or "nenhuma"
    automatic = ", ".join(sorted(automatic_captions, key=str.lower)) or "nenhuma"
    fallback = ("" if allow_automatic else
                "\nUse --allow-auto-captions para aceitar uma faixa autogerada compatível.")
    raise ValueError(
        f"Não há legenda oficial para '{language}'.\n"
        f"Legendas oficiais disponíveis: {official}.\n"
        f"Legendas autogeradas disponíveis (não utilizadas): {automatic}.{fallback}"
    )


def choose_official_subtitle(subtitles: dict[str, Any], language: str,
                             automatic_captions: dict[str, Any] | None = None) -> str:
    return choose_subtitle(subtitles, automatic_captions or {}, language)[0]


def _progress(data: dict[str, Any]) -> None:
    if data.get("status") == "finished":
        LOG.info("Download concluído: %s", Path(str(data.get("filename", "arquivo"))).name)


def download_youtube(url: str, language: str, directory: Path,
                     allow_automatic: bool = False,
                     provider_directory: Path | None = None,
                     cookies: Path | None = None,
                     cookies_from_browser: str | None = None) -> DownloadedYoutubeMedia:
    clean_url = normalize_video_url(url)
    directory.mkdir(parents=True, exist_ok=True)
    if not shutil.which("node"):
        raise RuntimeError("Node.js não foi encontrado no PATH; ele é necessário para o YouTube")
    provider = configured_provider(provider_directory)
    context = running_provider(provider) if provider else nullcontext(None)
    with tempfile.TemporaryDirectory(prefix=".burn-youtube-", dir=directory) as staging_name:
        staging = Path(staging_name)
        with context as provider_url:
            downloaded = _download(
                clean_url, language, staging, allow_automatic, provider, provider_url,
                cookies, cookies_from_browser,
            )
        video = directory / downloaded.video.name
        captions = directory / downloaded.captions.name
        if downloaded.caption_styles is None:
            raise RuntimeError("O download terminou sem o sidecar JSON3 de estilos")
        caption_styles = directory / downloaded.caption_styles.name
        downloaded.video.replace(video)
        downloaded.captions.replace(captions)
        downloaded.caption_styles.replace(caption_styles)
        return DownloadedYoutubeMedia(
            video, captions, downloaded.language, downloaded.title,
            downloaded.automatic_captions, caption_styles,
        )


def _download(clean_url: str, language: str, directory: Path, allow_automatic: bool,
              provider: Path | None, provider_url: str | None,
              cookies: Path | None = None,
              cookies_from_browser: str | None = None) -> DownloadedYoutubeMedia:
    logger = _YtDlpLogger()
    metadata_options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "noplaylist": True,
        "ignoreconfig": True,
        "js_runtimes": {"node": {}},
        "logger": logger,
    }
    if cookies:
        metadata_options["cookiefile"] = str(cookies)
    if cookies_from_browser:
        metadata_options["cookiesfrombrowser"] = (cookies_from_browser, None, None, None)
    if provider_url:
        metadata_options["extractor_args"] = {
            "youtubepot-bgutilhttp": {"base_url": [provider_url]}
        }
        LOG.info("Provedor automático de PO Token: %s", provider_url)
    else:
        LOG.debug("Provedor de PO Token ainda não preparado")
    try:
        with YoutubeDL(metadata_options) as ydl:
            metadata = ydl.extract_info(clean_url, download=False)
        try:
            selected, automatic = choose_subtitle(
                metadata.get("subtitles") or {}, metadata.get("automatic_captions") or {},
                language, allow_automatic,
            )
        except ValueError as error:
            if logger.subtitles_need_po_token:
                action = (
                    "Execute 'python -m src.main setup-pot' e tente novamente."
                    if provider is None else
                    "O provedor configurado não conseguiu obter o token; execute com -v para detalhes."
                )
                raise ValueError(
                    f"{error}\nO YouTube ocultou uma ou mais faixas porque exige um PO Token "
                    f"específico para legendas. {action}"
                ) from error
            raise
        video_id = str(metadata["id"])
        LOG.info("Legenda %s selecionada: %s",
                 "autogerada" if automatic else "oficial", selected)
        subtitle_options = {
            "outtmpl": str(directory / f"{video_id}.source.%(ext)s"),
            "writesubtitles": not automatic,
            "writeautomaticsub": automatic,
            "subtitleslangs": [selected],
        }
        options = {
            **metadata_options,
            **subtitle_options,
            "format": "bestvideo+bestaudio/best",
            "subtitlesformat": "vtt",
            "merge_output_format": "mkv",
            "progress_hooks": [_progress],
        }
        with YoutubeDL(options) as ydl:
            downloaded = ydl.extract_info(clean_url, download=True)
        with YoutubeDL({
            **metadata_options,
            **subtitle_options,
            "skip_download": True,
            "subtitlesformat": "json3",
        }) as ydl:
            ydl.extract_info(clean_url, download=True)
    except DownloadError as error:
        raise RuntimeError(f"Falha no download do YouTube: {error}") from error

    videos = [path for path in directory.glob(f"{video_id}.source.*") if path.suffix.lower() in MEDIA_EXTENSIONS]
    captions = list(directory.glob(f"{video_id}.source.{selected}.vtt"))
    caption_styles = list(directory.glob(f"{video_id}.source.{selected}.json3"))
    if not videos:
        raise RuntimeError("yt-dlp terminou sem produzir um arquivo de vídeo")
    if not captions:
        kind = "autogerada" if automatic else "oficial"
        raise RuntimeError(f"yt-dlp não produziu a legenda {kind} {selected} em WebVTT")
    if not caption_styles:
        kind = "autogerada" if automatic else "oficial"
        raise RuntimeError(
            f"yt-dlp não produziu os estilos da legenda {kind} {selected} em JSON3; "
            "não é possível preservar mudanças de fonte e tamanho"
        )
    raw_video = max(videos, key=lambda path: path.stat().st_size)
    video = directory / f"{video_id}.mp4"
    caption = directory / f"{video_id}.{selected}.vtt"
    styles = directory / f"{video_id}.{selected}.json3"
    normalize_mp4_aac(raw_video, video)
    captions[0].replace(caption)
    caption_styles[0].replace(styles)
    for path in videos:
        path.unlink(missing_ok=True)
    return DownloadedYoutubeMedia(
        video, caption, selected,
        str(downloaded.get("title") or metadata.get("title") or ""), automatic, styles,
    )
