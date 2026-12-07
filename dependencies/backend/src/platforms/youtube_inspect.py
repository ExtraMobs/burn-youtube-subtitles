from __future__ import annotations

import asyncio
from contextlib import nullcontext
from importlib import import_module
import json
import logging
import math
import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .youtube import _validate_start, choose_official_track, normalize_video_url
from .youtube_pot import configured_provider, running_provider

if TYPE_CHECKING:
    from playwright.async_api import Page


LOG = logging.getLogger(__name__)
STYLE_PROPERTIES = [
    "display", "position", "left", "right", "top", "bottom", "width", "height",
    "fontFamily", "fontSize", "fontStyle", "fontWeight", "lineHeight", "letterSpacing",
    "color", "background", "backgroundColor", "opacity", "textShadow", "padding",
    "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "textAlign",
    "transform", "transformOrigin", "whiteSpace", "writingMode", "direction",
    "borderRadius", "boxShadow",
]


def _playwright_context() -> Any:
    try:
        module = import_module("playwright.async_api")
    except ImportError as error:
        raise RuntimeError(
            "O modo inspect requer o extra Playwright. Instale-o com "
            "'python -m pip install -e \".[inspect]\"' e depois execute "
            "'python -m playwright install chromium'."
        ) from error
    return module.async_playwright()


def _timedtext_pattern(language_code: str) -> re.Pattern[str]:
    return re.compile(rf"/api/timedtext\?.*[&?]lang={re.escape(language_code)}(&|$)")


def _fetch_official_srv3(url: str, language_code: str, provider: Path | None) -> str:
    """Fetch one official track as srv3 XML via yt-dlp, the same format the player's own
    /api/timedtext normally serves. Used when the player marks the track unservable: the
    signed baseUrl embedded in ytInitialPlayerResponse is dead server-side (confirmed by
    fetching it directly with no browser/cookies at all and getting the same empty 200), so
    only a properly PO-Token-authorized request — like yt-dlp already makes for downloads —
    can retrieve real content."""
    from yt_dlp import YoutubeDL

    context = running_provider(provider) if provider else nullcontext(None)
    with context as provider_url:
        options: dict[str, Any] = {
            "quiet": True, "no_warnings": False, "noprogress": True, "noplaylist": True,
            "ignoreconfig": True, "js_runtimes": {"node": {}},
            "skip_download": True, "writesubtitles": True,
            "subtitleslangs": [language_code], "subtitlesformat": "srv3",
        }
        if provider_url:
            options["extractor_args"] = {"youtubepot-bgutilhttp": {"base_url": [provider_url]}}
        with tempfile.TemporaryDirectory() as directory:
            options["outtmpl"] = str(Path(directory) / "track.%(ext)s")
            with YoutubeDL(options) as ydl:
                ydl.extract_info(url, download=True)
            tracks = list(Path(directory).glob(f"track.{language_code}.*"))
            if not tracks:
                raise RuntimeError(
                    f"yt-dlp não conseguiu obter a legenda {language_code} em srv3 mesmo com PO Token"
                )
            return tracks[0].read_text(encoding="utf-8")


async def _dismiss_consent(page: Page) -> None:
    for label in ("Accept all", "Reject all", "Aceitar tudo", "Rejeitar tudo"):
        button = page.get_by_role("button", name=label, exact=True)
        if await button.count():
            await button.first.click()
            return


async def _tracks(page: Page) -> list[dict[str, Any]]:
    return await page.evaluate("""
    () => (window.ytInitialPlayerResponse?.captions
      ?.playerCaptionsTracklistRenderer?.captionTracks || []).map(t => ({
        languageCode: t.languageCode, kind: t.kind || null,
        name: t.name?.simpleText || t.name?.runs?.map(r => r.text).join('') || '',
        isTranslatable: Boolean(t.isTranslatable)
      }))
    """)


async def _wait_for_video_metadata(page: Page) -> None:
    await page.wait_for_function("""
    () => {
      const video = document.querySelector('video');
      return Boolean(video && video.readyState >= 1 && video.videoWidth > 0 &&
        video.videoHeight > 0 && !Number.isNaN(video.duration) &&
        window.ytInitialPlayerResponse?.videoDetails);
    }
    """, timeout=60_000)


async def _start_video(page: Page) -> None:
    await page.evaluate("""
    () => {
      const video = document.querySelector('video');
      const player = document.querySelector('#movie_player');
      video.muted = true;
      player?.mute?.();
      if (player?.playVideo) player.playVideo();
      else void video.play();
    }
    """)
    await page.wait_for_function("""
    () => {
      const video = document.querySelector('video');
      const player = document.querySelector('#movie_player');
      return Boolean(video && !video.paused && video.readyState >= 2 &&
        player?.getPlayerState?.() === 1 && !player.classList.contains('ad-showing'));
    }
    """, timeout=60_000)


async def _select_track(page: Page, language_code: str, force: bool = False) -> dict[str, Any]:
    loaded = await page.evaluate("""
    language => {
      const player = document.querySelector('#movie_player');
      if (!player?.setOption) return false;
      player.loadModule?.('captions');
      return true;
    }
    """, language_code)
    if not loaded:
        raise RuntimeError("O player mudou e não aceitou a seleção programática da faixa")
    await page.wait_for_function("""
    language => {
      const player = document.querySelector('#movie_player');
      const tracks = player?.getOption?.('captions', 'tracklist');
      return Array.isArray(tracks) &&
        tracks.some(t => t.languageCode === language && t.kind !== 'asr');
    }
    """, arg=language_code, timeout=20_000)
    selected: dict[str, Any] = await page.evaluate("""
    language => {
      const player = document.querySelector('#movie_player');
      const tracks = player?.getOption?.('captions', 'tracklist') || [];
      const internal = tracks.find(t => t.languageCode === language && t.kind !== 'asr');
      return {requested: language, internalTrack: internal || null};
    }
    """, language_code)
    internal_track = selected.get("internalTrack")
    if not force and internal_track and internal_track.get("is_servable") is False:
        LOG.warning("A faixa oficial %s foi anunciada, mas não está servível", language_code)
        return selected
    await page.evaluate("""
    language => {
      const player = document.querySelector('#movie_player');
      const tracks = player?.getOption?.('captions', 'tracklist') || [];
      const internal = tracks.find(t => t.languageCode === language && t.kind !== 'asr');
      player.setOption('captions', 'track', internal);
    }
    """, language_code)
    await page.wait_for_function("""
    language => document.querySelector('#movie_player')
      ?.getOption?.('captions', 'track')?.languageCode === language
    """, arg=language_code, timeout=20_000)
    button = page.locator("button.ytp-subtitles-button")
    if await button.count() and await button.first.get_attribute("aria-pressed") != "true":
        await button.first.click()
    LOG.debug("Seleção interna de captions: %s", selected)
    return selected


async def _sample(page: Page) -> dict[str, Any]:
    return await page.evaluate("""
    properties => {
      const video = document.querySelector('video');
      if (!video) return {time: null, videoRect: null, nodes: [], roots: [], ended: false};
      const vr = video.getBoundingClientRect();
      const insideVideo = r => r.width > 0 && r.height > 0 && r.left < vr.right &&
        r.right > vr.left && r.top < vr.bottom && r.bottom > vr.top;
      const player = document.querySelector('#movie_player');
      const captionRoots = [...player.querySelectorAll('*')].filter(el => {
        const tokens = String(el.className).toLowerCase().split(/\\s+/);
        const semantic = tokens.some(token => /^(?:ytp-)?caption(?:s|-)/.test(token) &&
          token !== 'ytp-modern-caption');
        if (!semantic) return false;
        return ![...el.parentElement?.classList || []].some(token =>
          /^(?:ytp-)?caption(?:s|-)/.test(token) && token !== 'ytp-modern-caption');
      });
      const nodes = captionRoots.flatMap(root => [root, ...root.querySelectorAll('*')]).filter(el => {
        const text = (el.innerText || '').trim(), r = el.getBoundingClientRect();
        if (!text || !insideVideo(r)) return false;
        const own = [...el.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
        const s = getComputedStyle(el);
        return own || s.backgroundColor !== 'rgba(0, 0, 0, 0)';
      }).map(el => {
        const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        const ancestry = []; let current = el;
        while (current && ancestry.length < 8) {
          ancestry.push({tag: current.tagName.toLowerCase(), className: String(current.className), id: current.id});
          current = current.parentElement;
        }
        return {
          text: (el.innerText || '').trim(), tag: el.tagName.toLowerCase(),
          className: String(el.className), ancestry,
          rect: {x:r.x-vr.x, y:r.y-vr.y, width:r.width, height:r.height},
          relativeRect: {x:(r.x-vr.x)/vr.width, y:(r.y-vr.y)/vr.height,
            width:r.width/vr.width, height:r.height/vr.height},
          lineBreaks: (el.innerText || '').split('\\n'),
          style: Object.fromEntries(properties.map(p => [p, s[p]])),
          html: el.outerHTML.slice(0, 4000)
        };
      });
      const roots = captionRoots.map(el => ({tag:el.tagName.toLowerCase(), id:el.id,
        className:String(el.className), dataLayer:el.getAttribute('data-layer'), html:el.outerHTML.slice(0,4000)}));
      return {time: video.currentTime, ended: video.ended,
        videoRect: {x:vr.x,y:vr.y,width:vr.width,height:vr.height}, nodes, roots};
    }
    """, STYLE_PROPERTIES)


async def _caption_css(page: Page) -> list[str]:
    return await page.evaluate("""
    () => {
      const rules = [];
      for (const sheet of document.styleSheets) {
        try {
          for (const rule of sheet.cssRules || [])
            if ((rule.selectorText || '').toLowerCase().includes('caption')) rules.push(rule.cssText);
        } catch (_) {}
      }
      return [...new Set(rules)];
    }
    """)


async def inspect_youtube(url: str, language: str, output: Path, duration: float,
                          start: float = 0, headless: bool = False,
                          screenshots: Path | None = None, channel: str | None = None,
                          viewport: tuple[int, int] | None = None,
                          provider_directory: Path | None = None) -> None:
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("A duração da inspeção deve ser positiva")
    if not math.isfinite(start) or start < 0:
        raise ValueError("O início da inspeção deve ser um timestamp não negativo")
    clean_url = normalize_video_url(url)
    provider = configured_provider(provider_directory)
    async with _playwright_context() as playwright:
        try:
            browser = await playwright.chromium.launch(channel=channel, headless=headless,
                args=["--autoplay-policy=no-user-gesture-required"])
        except Exception as error:
            detail = str(error).lower()
            if "executable doesn't exist" in detail or "playwright install" in detail:
                raise RuntimeError(
                    "O navegador Chromium do modo inspect não está instalado. Execute "
                    "'python -m playwright install chromium' e tente novamente."
                ) from error
            raise
        try:
            if viewport:
                page = await browser.new_page(
                    viewport={"width": viewport[0], "height": viewport[1]}
                )
            else:
                page = await browser.new_page(no_viewport=True)
            await page.goto(
                f"{clean_url}&hl={language}",
                wait_until="domcontentloaded", timeout=60_000,
            )
            await _dismiss_consent(page)
            await _wait_for_video_metadata(page)
            video = page.locator("video").first
            video_meta = await video.evaluate(
                "v => ({duration:v.duration, videoWidth:v.videoWidth, videoHeight:v.videoHeight})"
            )
            video_duration = float(video_meta["duration"])
            _validate_start(start, video_duration)
            if start:
                await page.goto(
                    f"{clean_url}&hl={language}&t={math.floor(start)}s",
                    wait_until="domcontentloaded", timeout=60_000,
                )
                await _dismiss_consent(page)
                await _wait_for_video_metadata(page)
                video = page.locator("video").first
            tracks = await _tracks(page)
            chosen = choose_official_track(tracks, language)
            # The player probes /api/timedtext as soon as loadModule('captions') runs, inside
            # _select_track() itself — even before any explicit setOption. That first probe is
            # what the dead signed baseUrl (embedded server-side in ytInitialPlayerResponse,
            # confirmed dead by fetching it directly outside the browser too) answers with an
            # empty 200, which is what leaves the track marked is_servable=false. So the route
            # must be registered before the *first* selection attempt, not after detecting
            # failure — by then the player has already given up on this track.
            used_pot_fallback = provider is not None
            if used_pot_fallback:
                LOG.info(
                    "Provedor de PO Token disponível; buscando a faixa %s via yt-dlp e "
                    "injetando o conteúdo nas requisições de captions do player",
                    chosen["languageCode"],
                )
                srv3 = await asyncio.to_thread(
                    _fetch_official_srv3, clean_url, chosen["languageCode"], provider
                )
                pattern = _timedtext_pattern(chosen["languageCode"])

                async def _serve_srv3(route: Any, *_args: Any) -> None:
                    await route.fulfill(
                        status=200, content_type="text/html; charset=UTF-8", body=srv3
                    )

                await page.route(pattern, _serve_srv3)
            selection = await _select_track(page, chosen["languageCode"], force=used_pot_fallback)
            if used_pot_fallback:
                # The yt-dlp fetch above takes real wall-clock time; the page autoplays
                # (--autoplay-policy=no-user-gesture-required) the whole time, so playback
                # has drifted well past --start by now. Re-seek before resuming.
                await page.evaluate(
                    "(t) => { document.querySelector('video').currentTime = t; }", start
                )
            await _start_video(page)
            await _wait_for_video_metadata(page)
            video_meta = await video.evaluate(
                "v => ({duration:v.duration, videoWidth:v.videoWidth, videoHeight:v.videoHeight})"
            )
            LOG.debug("Metadados da mídia ativa: %s", video_meta)
            video_duration = float(video_meta["duration"])
            _validate_start(start, video_duration)
            try:
                await page.wait_for_function("""
                start => {
                  const video = document.querySelector('video');
                  return Boolean(video && !video.seeking &&
                    video.currentTime >= start - 0.05 && video.currentTime <= start + 1);
                }
                """, arg=start, timeout=20_000)
            except Exception as error:
                state = await page.evaluate("""
                () => {
                  const video = document.querySelector('video');
                  const player = document.querySelector('#movie_player');
                  return {currentTime:video?.currentTime, duration:video?.duration,
                    paused:video?.paused, seeking:video?.seeking, readyState:video?.readyState,
                    playerState:player?.getPlayerState?.(), playerClass:String(player?.className),
                    playability:window.ytInitialPlayerResponse?.playabilityStatus};
                }
                """)
                raise RuntimeError(
                    f"O player não alcançou --start={start:.3f}s em 20s. Estado: {state}"
                ) from error
            observations: dict[str, dict[str, Any]] = {}
            roots: list[dict[str, Any]] = []
            target_time = start + duration
            if math.isfinite(video_duration):
                target_time = min(target_time, video_duration)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + max(30.0, duration * 2.0)
            last_media_time = start
            ended = False
            first_sample = True
            shot_index = 0
            if screenshots:
                screenshots.mkdir(parents=True, exist_ok=True)
            while loop.time() < deadline and (first_sample or last_media_time + 0.05 < target_time):
                first_sample = False
                sample = await _sample(page)
                if isinstance(sample["time"], (int, float)):
                    last_media_time = float(sample["time"])
                ended = bool(sample["ended"])
                roots = sample["roots"] or roots
                for node in sample["nodes"]:
                    key = json.dumps(
                        [node["text"], node["relativeRect"], node["style"]], sort_keys=True
                    )
                    if key not in observations:
                        observations[key] = {
                            **node, "firstSeen": sample["time"], "lastSeen": sample["time"]
                        }
                        if screenshots:
                            await page.screenshot(
                                path=screenshots /
                                f"caption-{shot_index:04d}-{last_media_time:.3f}.png"
                            )
                            shot_index += 1
                    else:
                        observations[key]["lastSeen"] = sample["time"]
                if ended:
                    break
                await page.wait_for_timeout(100)
            notes: list[str] = []
            if last_media_time + 0.05 < target_time and not ended:
                notes.append(
                    "A coleta atingiu o timeout antes de percorrer toda a janela de tempo de mídia."
                )
            internal_track = selection.get("internalTrack")
            if internal_track and internal_track.get("is_servable") is False:
                notes.append(
                    "O player anunciou a faixa oficial, mas marcou is_servable=false nesta sessão"
                    + (" (contornado: conteúdo srv3 obtido via yt-dlp/PO Token e injetado)."
                       if used_pot_fallback else
                       "; configure o provedor de PO Token com 'setup-pot' para contornar.")
                )
            if not observations:
                notes.append("Nenhum texto de caption ficou visível durante a janela de inspeção.")
            diagnostic = {
                "schemaVersion": 1, "platform": "youtube", "url": clean_url,
                "pageTitle": await page.title(), "requestedLanguage": language,
                "selectedTrack": chosen, "playerSelection": selection,
                "ignoredAutomaticTracks": [t for t in tracks if t.get("kind") == "asr"],
                "officialTracks": [t for t in tracks if t.get("kind") != "asr"],
                "video": video_meta, "styleProperties": STYLE_PROPERTIES,
                "captionRoots": roots, "captionCss": await _caption_css(page),
                "observations": list(observations.values()),
                "notes": notes,
            }
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(diagnostic, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            LOG.info("Diagnóstico salvo em %s (%d observações)", output, len(observations))
        finally:
            await browser.close()
