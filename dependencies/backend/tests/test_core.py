from __future__ import annotations

import argparse
import asyncio
import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from src.captions import parse_webvtt, timestamp
from src.main import (
    _burn_parser,
    _inspect_parser,
    _render,
    _resolve_output,
    _run_burn,
    _run_inspect,
    _scale,
    _slugify,
    _transparency,
    _viewport,
)
from src.platforms.youtube import (
    _validate_start,
    choose_official_track,
    normalize_video_url,
)
from src.platforms.youtube_download import (
    DownloadedYoutubeMedia,
    _download,
    choose_official_subtitle,
    choose_subtitle,
    download_youtube,
)
from src.platforms.youtube_pot import configured_provider, running_provider
from src.renderer import style_from_diagnostic


class CoreTests(unittest.TestCase):
    def test_webvtt_parser_preserves_lines_and_settings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.vtt"
            path.write_text(
                "WEBVTT\n\nintro\n00:00:01.000 --> 00:00:03.250 align:start position:20%\n"
                "Olá <b>mundo</b>\nsegunda linha\n",
                encoding="utf-8",
            )
            cue = parse_webvtt(path)[0]
        self.assertEqual((cue.start, cue.end), (1.0, 3.25))
        self.assertEqual(cue.identifier, "intro")
        self.assertEqual(cue.settings, {"align": "start", "position": "20%"})
        self.assertEqual(cue.text, "Olá <b>mundo</b>\nsegunda linha")

    def test_timestamp(self) -> None:
        self.assertEqual(timestamp("01:02:03.500"), 3723.5)

    def test_youtube_url_drops_playlist(self) -> None:
        self.assertEqual(normalize_video_url("https://youtu.be/efn3gA1bzcM?list=abc"),
                         "https://www.youtube.com/watch?v=efn3gA1bzcM")

    def test_youtube_url_accepts_live_path(self) -> None:
        self.assertEqual(
            normalize_video_url("https://www.youtube.com/live/efn3gA1bzcM?list=abc"),
            "https://www.youtube.com/watch?v=efn3gA1bzcM",
        )

    def test_youtube_url_rejects_lookalike_host(self) -> None:
        with self.assertRaises(ValueError):
            normalize_video_url("https://notyoutube.com/watch?v=efn3gA1bzcM")

    def test_official_track_beats_asr(self) -> None:
        tracks = [
            {"languageCode": "pt", "kind": "asr", "name": "automática"},
            {"languageCode": "pt-BR", "kind": None, "name": "Brasil"},
        ]
        self.assertEqual(choose_official_track(tracks, "pt")["languageCode"], "pt-BR")

    def test_inspect_language_error_lists_official_and_automatic_tracks(self) -> None:
        tracks = [
            {"languageCode": "pt", "kind": "asr", "name": "automática"},
            {"languageCode": "en", "kind": None, "name": "English"},
        ]
        with self.assertRaises(ValueError) as raised:
            choose_official_track(tracks, "fr")
        self.assertIn("Faixas oficiais: en (English)", str(raised.exception))
        self.assertIn("Faixas autogeradas (não utilizadas): pt (automática)",
                      str(raised.exception))

    def test_inspect_dependency_error_explains_optional_install(self) -> None:
        args = _inspect_parser().parse_args([
            "https://youtu.be/efn3gA1bzcM", "--language", "pt-BR", "--headless"
        ])
        with patch("src.platforms.youtube_inspect.import_module", side_effect=ImportError):
            with self.assertRaises(RuntimeError) as raised:
                asyncio.run(_run_inspect(args))
        self.assertIn(".[inspect]", str(raised.exception))
        self.assertIn("playwright install chromium", str(raised.exception))

    def test_inspect_rejects_negative_start_before_launch(self) -> None:
        args = _inspect_parser().parse_args([
            "https://youtu.be/efn3gA1bzcM", "--language", "pt-BR", "--start", "-0.1"
        ])
        with self.assertRaisesRegex(ValueError, "--start"):
            asyncio.run(_run_inspect(args))

    def test_inspect_rejects_start_at_or_after_duration(self) -> None:
        with self.assertRaisesRegex(ValueError, "menor que a duração"):
            _validate_start(147.2, 147.2)

    def test_debug_only_requires_timestamp_before_reading_inputs(self) -> None:
        args = _burn_parser().parse_args([
            "--video", "missing.mp4", "--captions", "missing.vtt",
            "--debug-only",
        ])
        with self.assertRaisesRegex(ValueError, "--debug-time"):
            asyncio.run(_run_burn(args))

    def test_viewport_parser(self) -> None:
        self.assertEqual(_viewport("1920X816"), (1920, 816))
        with self.assertRaises(argparse.ArgumentTypeError):
            _viewport("1920")

    def test_slugify_strips_accents_and_unsafe_characters(self) -> None:
        self.assertEqual(_slugify("Título: Ep. 01 (Final)!"), "Titulo-Ep-01-Final")

    def test_slugify_falls_back_when_nothing_survives(self) -> None:
        self.assertEqual(_slugify("日本語"), "output")

    def test_resolve_output_prefers_explicit_name_and_strips_mp4_suffix(self) -> None:
        args = argparse.Namespace(output_path=Path("/tmp/out"), output_name="Custom.mp4",
                                  alpha_only=False)
        self.assertEqual(_resolve_output(args, "fallback"), Path("/tmp/out/Custom.mp4"))

    def test_resolve_output_uses_default_name_when_unset(self) -> None:
        args = argparse.Namespace(output_path=Path("/tmp/out"), output_name=None,
                                  alpha_only=False)
        self.assertEqual(_resolve_output(args, "My Video"), Path("/tmp/out/My-Video.mp4"))

    def test_resolve_output_uses_mkv_extension_for_alpha_only(self) -> None:
        args = argparse.Namespace(output_path=Path("/tmp/out"), output_name="Custom.mkv",
                                  alpha_only=True)
        self.assertEqual(_resolve_output(args, "fallback"), Path("/tmp/out/Custom.mkv"))

    def test_transparency_argument_caps_only_finite_non_negative_numbers(self) -> None:
        base = [
            "--video", "input.mp4", "--captions", "captions.vtt",
        ]
        self.assertEqual(_burn_parser().parse_args(base).transparency, 100.0)
        self.assertEqual(
            _burn_parser().parse_args([*base, "--transparency", "12.5"]).transparency,
            12.5,
        )
        self.assertEqual(
            _burn_parser().parse_args([*base, "--transparency", "100"]).transparency,
            100.0,
        )
        self.assertEqual(
            _burn_parser().parse_args([*base, "--transparency", "150"]).transparency,
            100.0,
        )
        for value in ("-1", "nan", "inf", "texto"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                _transparency(value)

    def test_caption_scale_is_a_positive_percentage(self) -> None:
        base = [
            "--video", "input.mp4", "--captions", "captions.vtt",
        ]
        self.assertEqual(_burn_parser().parse_args(base).scale, 100.0)
        self.assertEqual(
            _burn_parser().parse_args([*base, "--scale", "125.5"]).scale,
            125.5,
        )
        for value in ("0", "-1", "nan", "inf", "texto"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                _scale(value)

    def test_local_video_rejects_url_only_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = _burn_parser().parse_args([
                "--video", str(root / "input.mp4"),
                "--captions", str(root / "captions.vtt"),
                "--output-path", str(root),
                "--download-dir", str(root / "downloads"),
            ])
            with self.assertRaisesRegex(ValueError, "--download-dir"):
                asyncio.run(_run_burn(args))

    def test_url_rejects_caption_styles_argument(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = _burn_parser().parse_args([
                "--url", "https://youtu.be/efn3gA1bzcM",
                "--language", "pt-BR",
                "--caption-styles", str(root / "captions.json3"),
            ])
            with self.assertRaisesRegex(ValueError, "--caption-styles"):
                asyncio.run(_run_burn(args))

    def test_output_cannot_replace_preserved_download(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            downloads = Path(directory)
            args = _burn_parser().parse_args([
                "--url", "https://youtu.be/efn3gA1bzcM",
                "--language", "pt-BR",
                "--download-dir", str(downloads),
                "--output-path", str(downloads), "--output-name", "efn3gA1bzcM",
                "--overwrite",
            ])

            with self.assertRaisesRegex(ValueError, "MP4 preservado"):
                asyncio.run(_run_burn(args))

    def test_download_selects_only_official_subtitles(self) -> None:
        official = {"live_chat": [{"ext": "json"}], "en": [{"ext": "vtt"}],
                    "pt-BR": [{"ext": "vtt"}]}
        self.assertEqual(choose_official_subtitle(official, "pt"), "pt-BR")

    def test_missing_subtitle_lists_official_and_automatic(self) -> None:
        with self.assertRaisesRegex(ValueError, "oficiais disponíveis: en, fr") as raised:
            choose_official_subtitle({"live_chat": [], "fr": [], "en": []}, "pt-BR",
                                     {"es": [], "pt": []})
        self.assertIn("autogeradas disponíveis (não utilizadas): es, pt", str(raised.exception))

    def test_automatic_subtitle_requires_explicit_fallback(self) -> None:
        with self.assertRaises(ValueError):
            choose_subtitle({}, {"pt": []}, "pt-BR")
        self.assertEqual(choose_subtitle({}, {"pt": []}, "pt-BR", allow_automatic=True),
                         ("pt", True))

    def test_official_subtitle_wins_when_fallback_is_enabled(self) -> None:
        self.assertEqual(
            choose_subtitle({"pt-BR": []}, {"pt": []}, "pt-BR", allow_automatic=True),
            ("pt-BR", False),
        )

    def test_download_stages_only_current_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            stale = destination / "video.source.webm"
            stale.write_text("stale", encoding="utf-8")

            def fake_download(clean_url: str, language: str, staging: Path,
                              allow_automatic: bool, provider: Path | None,
                              provider_url: str | None, cookies: Path | None = None,
                              cookies_from_browser: str | None = None) -> DownloadedYoutubeMedia:
                self.assertEqual(staging.parent, destination)
                self.assertNotEqual(staging, destination)
                video = staging / "video.mp4"
                captions = staging / "video.pt-BR.vtt"
                styles = staging / "video.pt-BR.json3"
                video.write_text("new video", encoding="utf-8")
                captions.write_text(
                    "WEBVTT\n\nREGION\nid:first\n\nREGION\nid:second\n",
                    encoding="utf-8",
                )
                styles.write_text("{}", encoding="utf-8")
                return DownloadedYoutubeMedia(
                    video, captions, "pt-BR", "title", False, styles
                )

            with patch("src.platforms.youtube_download.shutil.which", return_value="node"), \
                    patch("src.platforms.youtube_download.configured_provider", return_value=None), \
                    patch("src.platforms.youtube_download._download", side_effect=fake_download):
                downloaded = download_youtube(
                    "https://youtu.be/efn3gA1bzcM", "pt-BR", destination
                )

            self.assertEqual(downloaded.video, destination / "video.mp4")
            self.assertEqual(downloaded.captions, destination / "video.pt-BR.vtt")
            self.assertEqual(downloaded.caption_styles, destination / "video.pt-BR.json3")
            self.assertEqual(downloaded.video.read_text(encoding="utf-8"), "new video")
            self.assertEqual(downloaded.caption_styles.read_text(encoding="utf-8"), "{}")
            self.assertIn("REGION", downloaded.captions.read_text(encoding="utf-8"))
            self.assertEqual(stale.read_text(encoding="utf-8"), "stale")
            self.assertFalse(list(destination.glob(".burn-youtube-*")))

    def test_download_requests_vtt_and_requires_json3(self) -> None:
        for include_json3 in (True, False):
            with self.subTest(include_json3=include_json3), \
                    tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                options_seen: list[dict] = []
                download_flags: list[bool] = []

                class FakeYoutubeDL:
                    def __init__(self, options: dict) -> None:
                        self.options = options
                        options_seen.append(options)

                    def __enter__(self) -> "FakeYoutubeDL":
                        return self

                    def __exit__(self, *args: object) -> None:
                        return None

                    def extract_info(self, url: str, download: bool) -> dict:
                        download_flags.append(download)
                        subtitle_format = self.options.get("subtitlesformat")
                        if subtitle_format is None:
                            return {
                                "id": "video",
                                "title": "metadata title",
                                "subtitles": {"pt-BR": [{"ext": "vtt"}]},
                                "automatic_captions": {},
                            }
                        if subtitle_format == "vtt":
                            (root / "video.source.webm").write_bytes(b"video")
                            (root / "video.source.pt-BR.vtt").write_text(
                                "WEBVTT\n", encoding="utf-8"
                            )
                        elif include_json3:
                            (root / "video.source.pt-BR.json3").write_text(
                                "{}", encoding="utf-8"
                            )
                        return {"title": "download title"}

                def normalize(source: Path, output: Path) -> None:
                    output.write_bytes(source.read_bytes())

                with patch("src.platforms.youtube_download.YoutubeDL", FakeYoutubeDL), \
                        patch("src.platforms.youtube_download.normalize_mp4_aac",
                              side_effect=normalize) as normalize_mock:
                    if include_json3:
                        downloaded = _download(
                            "https://www.youtube.com/watch?v=video", "pt-BR", root,
                            False, None, None,
                        )
                    else:
                        with self.assertRaisesRegex(RuntimeError, "JSON3.*fonte e tamanho"):
                            _download(
                                "https://www.youtube.com/watch?v=video", "pt-BR", root,
                                False, None, None,
                            )

                self.assertEqual(
                    [options.get("subtitlesformat") for options in options_seen],
                    [None, "vtt", "json3"],
                )
                self.assertEqual(download_flags, [False, True, True])
                self.assertTrue(options_seen[2]["skip_download"])
                self.assertTrue(options_seen[2]["writesubtitles"])
                self.assertFalse(options_seen[2]["writeautomaticsub"])
                if include_json3:
                    self.assertEqual(downloaded.caption_styles, root / "video.pt-BR.json3")
                    self.assertTrue(downloaded.caption_styles.is_file())
                    normalize_mock.assert_called_once()
                else:
                    normalize_mock.assert_not_called()

    def test_render_passes_and_validates_json3_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, captions = root / "video.mp4", root / "captions.vtt"
            styles = root / "captions.json3"
            video.write_bytes(b"video")
            captions.write_text("WEBVTT\n", encoding="utf-8")
            styles.write_text("{}", encoding="utf-8")
            args = argparse.Namespace(
                debug_only=False, output_path=root, output_name=None, style_diagnostic=None,
                debug_time=0.5, debug_dir=root / "debug", font=None, crf=18,
                preset="medium", overwrite=False, transparency=25.0, scale=125.0,
                hwaccel="auto", alpha_only=False,
            )
            info = Mock(width=2, height=2, duration=1.0, fps=1,
                        sample_aspect_ratio="1:1", color_transfer="bt709")
            with patch("src.main.parse_caption_data", return_value=[]) as parse, \
                    patch("src.main.probe_video", return_value=info), \
                    patch("src.main.debug_comparison", new=AsyncMock()) as debug, \
                    patch("src.main.burn", new=AsyncMock()) as burn:
                asyncio.run(_render(args, video, captions, styles, "output"))

            parse.assert_called_once_with(captions, styles)
            self.assertEqual(debug.await_args.kwargs["background_transparency"], 0.25)
            self.assertEqual(burn.await_args.kwargs["background_transparency"], 0.25)
            self.assertEqual(debug.await_args.kwargs["caption_scale"], 1.25)
            self.assertEqual(burn.await_args.kwargs["caption_scale"], 1.25)
            styles.unlink()
            with self.assertRaises(FileNotFoundError):
                asyncio.run(_render(args, video, captions, styles, "output"))

    def test_render_warns_about_unimplemented_features_regardless_of_entry_point(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, captions = root / "video.mp4", root / "captions.vtt"
            video.write_bytes(b"video")
            captions.write_text(
                "WEBVTT\n\n"
                "REGION\nid:r\n\n"
                "00:00:00.000 --> 00:00:01.000\n"
                "<ruby>Mal<rt>Ma-lê</rt></ruby> אA\n",
                encoding="utf-8",
            )
            args = argparse.Namespace(
                debug_only=False, output_path=root, output_name=None, style_diagnostic=None,
                debug_time=0.5, debug_dir=root / "debug", font=None, crf=18,
                preset="medium", overwrite=False, transparency=100.0, scale=100.0,
                hwaccel="auto", alpha_only=False,
            )
            info = Mock(width=2, height=2, duration=1.0, fps=1,
                        sample_aspect_ratio="4:3", color_transfer="smpte2084")
            with patch("src.main.probe_video", return_value=info), \
                    patch("src.main.debug_comparison", new=AsyncMock()), \
                    patch("src.main.burn", new=AsyncMock()), \
                    self.assertLogs("root", "WARNING") as logs:
                asyncio.run(_render(args, video, captions, None, "output"))

            joined = "\n".join(logs.output)
            self.assertIn("VTTRegion", joined)
            self.assertIn("ruby", joined)
            self.assertIn("esquerda-para-direita", joined)
            self.assertIn("sample aspect ratio", joined)
            self.assertIn("HDR", joined)

    def test_url_render_receives_downloaded_json3(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = DownloadedYoutubeMedia(
                root / "video.mp4", root / "video.pt-BR.vtt", "pt-BR", "title", False,
                root / "video.pt-BR.json3",
            )
            args = _burn_parser().parse_args([
                "--url", "https://youtu.be/efn3gA1bzcM", "--language", "pt-BR",
                "--download-dir", str(root / "downloads"),
            ])
            with patch("src.main.require_ffmpeg"), \
                    patch("src.main.download_youtube", return_value=media), \
                    patch("src.main._render", new=AsyncMock()) as render:
                asyncio.run(_run_burn(args))

            render.assert_awaited_once_with(
                args, media.video, media.captions, media.caption_styles, media.title
            )

    def test_local_video_render_receives_caption_styles(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = _burn_parser().parse_args([
                "--video", str(root / "input.mp4"), "--captions", str(root / "captions.vtt"),
                "--caption-styles", str(root / "captions.json3"),
                "--output-path", str(root),
            ])
            with patch("src.main.require_ffmpeg"), \
                    patch("src.main._render", new=AsyncMock()) as render:
                asyncio.run(_run_burn(args))

            render.assert_awaited_once_with(
                args, args.video, args.captions, args.caption_styles, "input-legendado"
            )

    def test_pot_provider_requires_both_compiled_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            build = root / "server" / "build"
            build.mkdir(parents=True)
            (build / "main.js").touch()
            self.assertIsNone(configured_provider(root))
            (build / "generate_once.js").touch()
            self.assertEqual(configured_provider(root), (root / "server").resolve())

    def test_pot_server_is_stopped_after_use(self) -> None:
        class Response:
            status = 200

            def __enter__(self) -> "Response":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        class Opener:
            def open(self, url: str, timeout: float) -> Response:
                return Response()

        process = unittest.mock.MagicMock()
        process.poll.return_value = None
        with tempfile.TemporaryDirectory() as directory, \
                patch("src.platforms.youtube_pot._command", return_value="node"), \
                patch("src.platforms.youtube_pot._available_port", return_value=43210), \
                patch("src.platforms.youtube_pot.build_opener", return_value=Opener()), \
                patch("src.platforms.youtube_pot.subprocess.Popen", return_value=process):
            with running_provider(Path(directory)) as base_url:
                self.assertEqual(base_url, "http://127.0.0.1:43210")
        process.terminate.assert_called_once()
        process.wait.assert_called_once_with(timeout=10)

    def test_missing_pot_token_has_specific_setup_error(self) -> None:
        class FakeYoutubeDL:
            def __init__(self, options: dict) -> None:
                self.options = options

            def __enter__(self) -> "FakeYoutubeDL":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def extract_info(self, url: str, download: bool) -> dict:
                self.options["logger"].warning(
                    "Some web_safari client subtitles require a PO Token"
                )
                return {"id": "video", "subtitles": {}, "automatic_captions": {"pt": []}}

        with tempfile.TemporaryDirectory() as directory, \
                patch("src.platforms.youtube_download.YoutubeDL", FakeYoutubeDL), \
                patch("src.platforms.youtube_download.configured_provider", return_value=None), \
                patch("src.platforms.youtube_download.shutil.which", return_value="node"):
            with self.assertRaisesRegex(ValueError, "PO Token.*setup-pot"):
                download_youtube("https://youtu.be/efn3gA1bzcM", "pt-BR", Path(directory))

    def test_diagnostic_style_scales_to_output_dimensions(self) -> None:
        data = {"observations": [{"className": "ytp-caption-segment",
            "rect": {"width": 20, "height": 20},
            "relativeRect": {"width": 0.05, "height": 0.05},
            "style": {"fontSize": "20px", "color": "rgb(255, 255, 255)",
                      "backgroundColor": "rgba(8, 8, 8, 0.75)", "padding": "2px 5px"}}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "diagnostic.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            style = style_from_diagnostic(path, 800, 600)
        self.assertEqual(style["window"]["fontSize"], "40.000px")
        self.assertEqual(style["segment"]["padding"], "4.000px 10.000px")

    def test_burn_parser_handles_text_color_and_deduplicate_lines(self) -> None:
        defaults = _burn_parser().parse_args([
            "--video", "input.mp4", "--captions", "captions.vtt",
        ])
        self.assertIsNone(defaults.text_color)
        self.assertFalse(defaults.bold)
        self.assertFalse(defaults.deduplicate_lines)

        configured = _burn_parser().parse_args([
            "--video", "input.mp4", "--captions", "captions.vtt",
            "--text-color", "ffea00", "--bold", "--deduplicate-lines",
        ])
        self.assertEqual(configured.text_color, "#FFEA00")
        self.assertTrue(configured.bold)
        self.assertTrue(configured.deduplicate_lines)

        with self.assertRaises(SystemExit):
            _burn_parser().parse_args([
                "--video", "input.mp4", "--captions", "captions.vtt",
                "--text-color", "invalid",
            ])

    def test_burn_parser_handles_transition_flags(self) -> None:
        defaults = _burn_parser().parse_args([
            "--video", "input.mp4", "--captions", "captions.vtt",
        ])
        self.assertFalse(defaults.transition_fade)
        self.assertEqual(defaults.transition_x, 0)
        self.assertEqual(defaults.transition_y, 0)
        self.assertAlmostEqual(defaults.transition_duration, 0.25)
        self.assertIsNone(defaults.transition_in_duration)
        self.assertIsNone(defaults.transition_out_duration)
        self.assertEqual(defaults.transition_overlap, "sequential")

        configured = _burn_parser().parse_args([
            "--video", "input.mp4", "--captions", "captions.vtt",
            "--transition-fade", "--transition-x", "40",
            "--transition-y", "-30", "--transition-duration", "0.4",
            "--transition-in-duration", "0.5", "--transition-out-duration", "0.0",
            "--transition-overlap", "sync",
        ])
        self.assertTrue(configured.transition_fade)
        self.assertEqual(configured.transition_x, 40)
        self.assertEqual(configured.transition_y, -30)
        self.assertAlmostEqual(configured.transition_duration, 0.4)
        self.assertAlmostEqual(configured.transition_in_duration, 0.5)
        self.assertEqual(configured.transition_out_duration, 0.0)
        self.assertEqual(configured.transition_overlap, "sync")

        for bad_args in (
            ["--transition-x", "abc"],
            ["--transition-y", "5000"],
            ["--transition-duration", "5.0"],
            ["--transition-in-duration", "-0.1"],
            ["--transition-out-duration", "3.0"],
            ["--transition-overlap", "crossfade"],
        ):
            with self.subTest(bad_args=bad_args):
                with self.assertRaises(SystemExit):
                    _burn_parser().parse_args([
                        "--video", "input.mp4", "--captions", "captions.vtt",
                        *bad_args,
                    ])


if __name__ == "__main__":
    unittest.main()
