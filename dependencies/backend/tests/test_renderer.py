from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import pygame

from src.media import probe_video, require_libx264
from src.models import CaptionRun, Cue, VideoInfo
from src.renderer import (
    _ffmpeg_command,
    _probe_hwaccel,
    _quality_flags,
    _select_encoder,
    burn,
    burn_alpha_only,
    debug_comparison,
)


class EncodingCommandTests(unittest.TestCase):
    def test_command_preserves_fractional_rate_and_does_not_truncate(self) -> None:
        info = VideoInfo(1920, 816, 147.146, Fraction(24000, 1001), "aac", 3528)
        command = _ffmpeg_command(
            "ffmpeg", Path("input.mp4"), Path("output.mp4"), info, False, "libx264", 18, "medium"
        )

        self.assertIn("24000/1001", command)
        self.assertIn("rawvideo", command)
        self.assertIn("rgba", command)
        self.assertIn("1920x816", command)
        self.assertNotIn("-shortest", command)
        self.assertNotIn("-r", command)
        self.assertNotIn("-fps_mode:v", command)
        self.assertIn("eof_action=pass:shortest=0:repeatlast=0", " ".join(command))
        self.assertIn("[0:V:0]", " ".join(command))
        self.assertIn("0:a:0?", command)
        self.assertEqual(command[command.index("-c:a") + 1], "copy")

    def test_odd_dimensions_use_yuv444p(self) -> None:
        info = VideoInfo(853, 481, 1.0, Fraction(2, 1), None, 2)

        command = _ffmpeg_command(
            "ffmpeg", Path("input.mp4"), Path("output.mp4"), info, False, "libx264", 18, "medium"
        )

        output_flags = command[command.index("-c:v"):]
        self.assertEqual(output_flags[output_flags.index("-pix_fmt") + 1], "yuv444p")

    def test_burn_rejects_input_as_output(self) -> None:
        info = VideoInfo(2, 2, 1.0, Fraction(1, 1), None, 1)
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "same.mp4"
            video.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError, "entrada.*saída"):
                asyncio.run(burn(video, video, [], info, overwrite=True))

    def test_burn_rejects_non_mp4_output(self) -> None:
        info = VideoInfo(2, 2, 1.0, Fraction(1, 1), None, 1)

        with self.assertRaisesRegex(ValueError, "extensão .mp4"):
            asyncio.run(burn(Path("input.mp4"), Path("output.mkv"), [], info))

    def test_debug_rejects_timestamp_at_end_of_video(self) -> None:
        info = VideoInfo(2, 2, 1.0, Fraction(1, 1), None, 1)
        with self.assertRaisesRegex(ValueError, "t < 1.000"):
            asyncio.run(debug_comparison(
                Path("input.mp4"), [], info, 1.0, Path("debug")
            ))

    def test_failed_burn_preserves_existing_output(self) -> None:
        class Writer:
            def write(self, _: bytes) -> None:
                return None

            async def drain(self) -> None:
                return None

            def close(self) -> None:
                return None

        class Reader:
            async def read(self) -> bytes:
                return b"falha simulada"

        class Process:
            def __init__(self) -> None:
                self.stdin, self.stderr = Writer(), Reader()
                self.returncode: int | None = None

            async def wait(self) -> int:
                self.returncode = 1
                return 1

            def terminate(self) -> None:
                self.returncode = 1

            def kill(self) -> None:
                self.returncode = 1

        class Renderer:
            def __init__(self, *_: object, **__: object) -> None:
                pass

            def frame(self, _: float) -> bytes:
                return b"png"

        info = VideoInfo(2, 2, 1.0, Fraction(1, 1), None, 1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, output = root / "input.mp4", root / "output.mp4"
            video.write_bytes(b"input")
            output.write_bytes(b"resultado anterior")
            with patch("src.renderer.require_ffmpeg", return_value=("ffmpeg", "ffprobe")), \
                    patch("src.renderer.require_libx264"), \
                    patch("src.renderer.PygameCaptionRenderer", Renderer), \
                    patch("src.renderer.asyncio.create_subprocess_exec", return_value=Process()):
                with self.assertRaisesRegex(RuntimeError, "falha simulada"):
                    asyncio.run(burn(video, output, [], info, overwrite=True))

            self.assertEqual(output.read_bytes(), b"resultado anterior")
            self.assertEqual(list(root.glob(".*.tmp.mp4")), [])

    def test_broken_pipe_reports_concurrently_drained_stderr(self) -> None:
        class Reader:
            started = False

            async def read(self) -> bytes:
                self.started = True
                await asyncio.sleep(0)
                return "erro específico do ffmpeg".encode()

        reader = Reader()

        class Writer:
            started_before_failure = False

            def write(self, _: bytes) -> None:
                return None

            async def drain(self) -> None:
                await asyncio.sleep(0)
                self.started_before_failure = reader.started
                raise BrokenPipeError

            def close(self) -> None:
                return None

        writer = Writer()

        class Process:
            def __init__(self) -> None:
                self.stdin, self.stderr = writer, reader
                self.returncode: int | None = None

            async def wait(self) -> int:
                self.returncode = 1
                return 1

            def terminate(self) -> None:
                self.returncode = 1

            def kill(self) -> None:
                self.returncode = 1

        class Renderer:
            def __init__(self, *_: object, **__: object) -> None:
                pass

            def frame(self, _: float) -> bytes:
                return b"png"

        info = VideoInfo(2, 2, 1.0, Fraction(1, 1), None, 1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, output = root / "input.mp4", root / "output.mp4"
            video.write_bytes(b"input")
            with patch("src.renderer.require_ffmpeg", return_value=("ffmpeg", "ffprobe")), \
                    patch("src.renderer.require_libx264"), \
                    patch("src.renderer.PygameCaptionRenderer", Renderer), \
                    patch("src.renderer.asyncio.create_subprocess_exec", return_value=Process()):
                with self.assertRaisesRegex(RuntimeError, "erro específico do ffmpeg"):
                    asyncio.run(burn(video, output, [], info))

            self.assertTrue(writer.started_before_failure)
            self.assertFalse(output.exists())
            self.assertEqual(list(root.glob(".*.tmp.mp4")), [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg ausente")
    def test_odd_resolution_end_to_end(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        assert ffmpeg
        try:
            require_libx264(ffmpeg, "yuv444p")
        except RuntimeError as error:
            self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, output = root / "odd-input.mp4", root / "odd-output.mp4"
            subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                 "testsrc=size=853x481:rate=2:duration=1", "-c:v", "libx264",
                 "-pix_fmt", "yuv444p", str(video)],
                check=True,
            )
            source = probe_video(video)
            output.write_bytes(b"previous output")

            asyncio.run(burn(video, output, [], source, preset="ultrafast", overwrite=True))

            result = subprocess.run(
                [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "V:0",
                 "-show_entries", "stream=width,height,pix_fmt,nb_frames", "-of", "json",
                 str(output)],
                check=True, capture_output=True, text=True, encoding="utf-8",
            )
            stream = json.loads(result.stdout)["streams"][0]
            self.assertEqual((stream["width"], stream["height"]), (853, 481))
            self.assertEqual(stream["pix_fmt"], "yuv444p")
            self.assertEqual(int(stream["nb_frames"]), source.frame_count)
            self.assertEqual(list(root.glob(".*.tmp.mp4")), [])

    def test_alpha_only_encodes_lossless_ffv1_with_real_alpha(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        assert ffmpeg
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "captions-alpha.mkv"
            info = VideoInfo(
                width=64, height=64, duration=1.0, fps=Fraction(1),
                audio_codec=None, frame_count=1,
            )
            cue = Cue(0, 1, "X", runs=(CaptionRun("X", color="#FF0000", opacity=0.5),))

            asyncio.run(burn_alpha_only(output, [cue], info, overwrite=True, style={
                "segment": {"backgroundColor": "rgba(0,0,0,0)"},
            }, background_transparency=1.0))

            probe = subprocess.run(
                [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=codec_name,pix_fmt", "-of", "json", str(output)],
                check=True, capture_output=True, text=True, encoding="utf-8",
            )
            stream = json.loads(probe.stdout)["streams"][0]
            self.assertEqual(stream["codec_name"], "ffv1")
            self.assertIn("a", stream["pix_fmt"])  # alpha component present

            frame_png = root / "frame.png"
            subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(output),
                 "-frames:v", "1", "-pix_fmt", "rgba", str(frame_png)],
                check=True,
            )
            pygame.display.init()
            pygame.display.set_mode((1, 1), pygame.HIDDEN)
            decoded = pygame.image.load(str(frame_png))
            alphas = {decoded.get_at((x, y)).a for x in range(64) for y in range(64)}
            self.assertIn(0, alphas)  # transparent background survives
            self.assertTrue(any(0 < a < 255 for a in alphas))  # the 0.5-opacity glyph survives
            self.assertEqual(list(root.glob(".*.tmp.mkv")), [])


class HwaccelSelectionTests(unittest.TestCase):
    def test_quality_flags_map_crf_per_encoder(self) -> None:
        self.assertEqual(_quality_flags("libx264", 20, "slow"), ["-preset", "slow", "-crf", "20"])
        self.assertEqual(
            _quality_flags("h264_nvenc", 20, "slow"),
            ["-preset", "p4", "-rc", "vbr", "-cq", "20"],
        )
        self.assertEqual(_quality_flags("h264_qsv", 20, "slow"), ["-global_quality", "20"])
        self.assertEqual(
            _quality_flags("h264_amf", 20, "slow"),
            ["-rc", "cqp", "-qp_i", "20", "-qp_p", "20", "-qp_b", "20"],
        )

    def test_no_hwaccel_skips_probing_entirely(self) -> None:
        with patch("src.renderer._probe_hwaccel") as probe:
            self.assertEqual(_select_encoder("ffmpeg", "yuv420p", None), "libx264")
            self.assertEqual(_select_encoder("ffmpeg", "yuv420p", "none"), "libx264")
        probe.assert_not_called()

    def test_auto_tries_encoders_in_priority_order_until_one_works(self) -> None:
        # nvenc fails, qsv works: auto must stop there without trying amf.
        with patch("src.renderer._probe_hwaccel", side_effect=[False, True]) as probe:
            self.assertEqual(_select_encoder("ffmpeg", "yuv420p", "auto"), "h264_qsv")
        self.assertEqual(probe.call_count, 2)

    def test_auto_falls_back_to_libx264_when_nothing_works(self) -> None:
        with patch("src.renderer._probe_hwaccel", return_value=False):
            with self.assertLogs("src.renderer", "INFO") as logs:
                self.assertEqual(_select_encoder("ffmpeg", "yuv420p", "auto"), "libx264")
        self.assertTrue(any("libx264" in line for line in logs.output))

    def test_named_hwaccel_only_probes_itself_and_warns_on_failure(self) -> None:
        with patch("src.renderer._probe_hwaccel", return_value=False) as probe:
            with self.assertLogs("src.renderer", "WARNING") as logs:
                self.assertEqual(_select_encoder("ffmpeg", "yuv420p", "nvenc"), "libx264")
        probe.assert_called_once_with("ffmpeg", "h264_nvenc", "yuv420p")
        self.assertIn("nvenc", logs.output[0])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg ausente")
    def test_probe_hwaccel_fails_cleanly_for_an_unknown_encoder(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        assert ffmpeg
        self.assertFalse(_probe_hwaccel(ffmpeg, "h264_not_a_real_encoder", "yuv420p"))

    def test_probe_hwaccel_uses_safe_default_and_explicit_dimensions(self) -> None:
        with patch("src.renderer.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0)
            self.assertTrue(_probe_hwaccel("ffmpeg", "h264_nvenc", "yuv420p"))
            self.assertIn("color=c=black:s=256x256:d=0.1", run.call_args.args[0])

            run.reset_mock()
            self.assertEqual(
                _select_encoder("ffmpeg", "yuv420p", "auto", width=1920, height=1080),
                "h264_nvenc",
            )
            self.assertIn("color=c=black:s=1920x1080:d=0.1", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
