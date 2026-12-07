from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import Mock, patch

from src.media import (
    normalize_mp4_aac, probe_video, replace_file, require_ffmpeg,
    require_libx264, unlink_file,
)
from src.models import VideoInfo


def _probe_result(video: dict[str, object], audio: bool = True) -> object:
    streams: list[dict[str, object]] = [{"codec_type": "video", **video}]
    if audio:
        streams.append({"codec_type": "audio", "codec_name": "aac"})
    rate = Fraction(str(video.get("r_frame_rate") or video.get("avg_frame_rate") or "1/1"))
    duration = Fraction(str(video.get("duration") or "10.5"))
    frames = duration * rate
    estimated = (frames.numerator + frames.denominator - 1) // frames.denominator
    count = int(str(video.get("nb_frames") or estimated))
    packets = [{"pts_time": f"{float(Fraction(index, 1) / rate):.6f}"}
               for index in range(count)]
    return Mock(
        stdout=json.dumps({"streams": streams, "format": {"duration": "10.5"},
                           "packets": packets})
    )


def _packet_result(rate: Fraction, count: int) -> object:
    interval = Fraction(1, 1) / rate
    packets = [{"pts_time": f"{float(index * interval):.6f}"} for index in range(count)]
    return Mock(stdout=json.dumps({"packets": packets}))


class MediaTests(unittest.TestCase):
    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_preserves_exact_fractional_rate(self, run: object, _: object) -> None:
        run.return_value = _probe_result({
            "width": 1920,
            "height": 816,
            "avg_frame_rate": "24000/1001",
            "r_frame_rate": "24000/1001",
            "nb_frames": "252",
        })

        info = probe_video(Path("input.mp4"))

        self.assertEqual((info.width, info.height), (1920, 816))
        self.assertEqual(info.fps, Fraction(24000, 1001))
        self.assertIsInstance(info.fps, Fraction)
        self.assertEqual(info.duration, 10.5)
        self.assertEqual(info.audio_codec, "aac")
        self.assertEqual(info.frame_count, 252)
        self.assertIn("json", run.call_args.args[0])

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_uses_effective_dimensions_after_rotation(self, run: object, _: object) -> None:
        run.return_value = _probe_result({
            "width": 1920,
            "height": 1080,
            "avg_frame_rate": "30/1",
            "r_frame_rate": "30/1",
            "side_data_list": [{"rotation": -90}],
        })

        info = probe_video(Path("portrait.mp4"))

        self.assertEqual((info.width, info.height), (1080, 1920))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_display_matrix_rotation_beats_legacy_tag(self, run: object, _: object) -> None:
        run.return_value = _probe_result({
            "width": 1920,
            "height": 1080,
            "avg_frame_rate": "30/1",
            "r_frame_rate": "30/1",
            "nb_frames": "315",
            "side_data_list": [{"rotation": 0}],
            "tags": {"rotate": "90"},
        })

        info = probe_video(Path("conflicting-rotation.mp4"))

        self.assertEqual((info.width, info.height), (1920, 1080))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_rejects_probable_variable_frame_rate(self, run: object, _: object) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "24/1",
                "r_frame_rate": "30/1",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000000"},
                {"pts_time": "0.033333"},
                {"pts_time": "0.083333"},
            ]})),
        ]

        with self.assertRaisesRegex(ValueError, "VFR detectado"):
            probe_video(Path("variable.mp4"))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_equal_reported_rates_do_not_hide_variable_timestamps(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "nb_frames": "3",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000000"},
                {"pts_time": "0.033333"},
                {"pts_time": "0.083333"},
            ]})),
        ]

        with self.assertRaisesRegex(ValueError, "VFR detectado"):
            probe_video(Path("misleading-metadata.mp4"))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_near_grid_variable_timestamps_are_rejected(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "nb_frames": "3",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000000"},
                {"pts_time": "0.032000"},
                {"pts_time": "0.066667"},
            ]})),
        ]

        with self.assertRaisesRegex(ValueError, "VFR detectado"):
            probe_video(Path("subtle-variable.mp4"))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_accepts_small_rate_rounding_difference(self, run: object, _: object) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "106512/1775",
                "r_frame_rate": "60/1",
            }),
            _packet_result(Fraction(60, 1), 10),
        ]

        info = probe_video(Path("capture.mp4"))

        self.assertEqual(info.fps, Fraction(60, 1))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_packet_grid_selects_average_when_nominal_rate_is_doubled(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "60/1",
            }),
            _packet_result(Fraction(30, 1), 315),
        ]

        info = probe_video(Path("doubled-nominal-rate.mp4"))

        self.assertEqual(info.fps, Fraction(30, 1))
        self.assertEqual(info.frame_count, 315)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_uses_nominal_rate_when_frame_count_is_consistent(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 816,
                "avg_frame_rate": "1764000/73573",
                "r_frame_rate": "24000/1001",
                "duration": "147.146",
                "nb_frames": "3528",
            }),
            _packet_result(Fraction(24000, 1001), 3528),
        ]

        info = probe_video(Path("source.mp4"))

        self.assertEqual(info.fps, Fraction(24000, 1001))
        self.assertEqual(info.frame_count, 3528)
        self.assertIn("packet=pts_time", run.call_args_list[1].args[0])

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_uses_packet_count_when_container_omits_it(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
            }),
            _packet_result(Fraction(30, 1), 315),
        ]

        info = probe_video(Path("without-count.mp4"))

        self.assertEqual(info.frame_count, 315)
        self.assertIn("packet=pts_time", run.call_args_list[1].args[0])

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_rejects_declared_frame_count_mismatch(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "nb_frames": "3",
            }),
            _packet_result(Fraction(30, 1), 2),
        ]

        with self.assertRaisesRegex(ValueError, "Contagem de frames inconsistente"):
            probe_video(Path("truncated.mp4"))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_single_frame_video_is_valid(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 320,
                "height": 240,
                "duration": "1",
                "avg_frame_rate": "1/1",
                "r_frame_rate": "1/1",
            }),
            Mock(stdout=json.dumps({"packets": [{"pts_time": "0.000000"}]})),
        ]

        info = probe_video(Path("single-frame.mp4"))

        self.assertEqual(info.frame_count, 1)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_skips_attached_picture_and_uses_first_audio(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            Mock(stdout=json.dumps({
                "streams": [
                    {"codec_type": "video", "width": 600, "height": 600,
                     "avg_frame_rate": "0/0", "r_frame_rate": "0/0",
                     "disposition": {"attached_pic": 1}},
                    {"codec_type": "video", "width": 1280, "height": 720,
                     "avg_frame_rate": "30/1", "r_frame_rate": "30/1", "nb_frames": "315",
                     "disposition": {"attached_pic": 0}},
                    {"codec_type": "audio", "codec_name": "aac"},
                    {"codec_type": "audio", "codec_name": "opus"},
                ],
                "format": {"duration": "10.5"},
            })),
            _packet_result(Fraction(30, 1), 315),
        ]

        info = probe_video(Path("with-cover.mp4"))

        self.assertEqual((info.width, info.height), (1280, 720))
        self.assertEqual(info.audio_codec, "aac")

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_zero_stream_duration_falls_back_to_container(self, run: object, _: object) -> None:
        run.return_value = _probe_result({
            "width": 1280,
            "height": 720,
            "duration": "0",
            "avg_frame_rate": "30/1",
            "r_frame_rate": "30/1",
            "nb_frames": "315",
        })

        self.assertEqual(probe_video(Path("duration.mp4")).duration, 10.5)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_captures_sample_aspect_ratio_and_color_transfer(
        self, run: object, _: object
    ) -> None:
        run.return_value = _probe_result({
            "width": 1280, "height": 720, "avg_frame_rate": "30/1", "r_frame_rate": "30/1",
            "nb_frames": "1", "sample_aspect_ratio": "4:3", "color_transfer": "smpte2084",
        })

        info = probe_video(Path("anamorphic-hdr.mp4"))

        self.assertEqual(info.sample_aspect_ratio, "4:3")
        self.assertEqual(info.color_transfer, "smpte2084")

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_leaves_sar_and_color_transfer_unset_when_absent(
        self, run: object, _: object
    ) -> None:
        run.return_value = _probe_result({
            "width": 1280, "height": 720, "avg_frame_rate": "30/1", "r_frame_rate": "30/1",
            "nb_frames": "1",
        })

        info = probe_video(Path("plain.mp4"))

        self.assertIsNone(info.sample_aspect_ratio)
        self.assertIsNone(info.color_transfer)

    def test_normalize_rejects_source_as_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "same.mp4"
            source.write_bytes(b"original")

            with self.assertRaisesRegex(ValueError, "origem.*saída"):
                normalize_mp4_aac(source, source)

            self.assertEqual(source.read_bytes(), b"original")

    def test_failed_normalize_preserves_existing_output(self) -> None:
        info = VideoInfo(2, 2, 1.0, Fraction(1, 1), "aac", 1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "source.mkv", root / "output.mp4"
            source.write_bytes(b"source")
            output.write_bytes(b"previous output")
            failed = Mock(returncode=1, stderr="falha simulada")
            with patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe")), \
                    patch("src.media.probe_video", return_value=info), \
                    patch("src.media.subprocess.run", return_value=failed) as run:
                with self.assertRaisesRegex(RuntimeError, "falha simulada"):
                    normalize_mp4_aac(source, output)

            temporary = Path(run.call_args.args[0][-1])
            self.assertNotEqual(temporary, output)
            self.assertEqual(output.read_bytes(), b"previous output")
            self.assertFalse(temporary.exists())

    def test_libx264_and_pixel_format_are_checked(self) -> None:
        supported = Mock(stdout="Encoder libx264 [H.264]\nSupported pixel formats: yuv420p", stderr="")
        missing = Mock(stdout="", stderr="Codec 'libx264' is not recognized")
        with patch("src.media.subprocess.run", return_value=supported):
            require_libx264("ffmpeg", "yuv420p")
            with self.assertRaisesRegex(RuntimeError, "não aceita"):
                require_libx264("ffmpeg", "yuv444p")
        with patch("src.media.subprocess.run", return_value=missing):
            with self.assertRaisesRegex(RuntimeError, "não possui"):
                require_libx264("ffmpeg", "yuv420p")

    def test_require_ffmpeg_checks_both_programs(self) -> None:
        with patch("src.media.shutil.which", side_effect=["ffmpeg", None]):
            with self.assertRaisesRegex(RuntimeError, "ffmpeg e ffprobe"):
                require_ffmpeg()

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_accepts_millisecond_quantized_30fps_stream(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "time_base": "1/1000",
                "nb_frames": "4",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000"},
                {"pts_time": "0.034"},
                {"pts_time": "0.066"},
                {"pts_time": "0.099"},
            ]})),
        ]

        info = probe_video(Path("hls-vp9.mkv"))

        self.assertEqual(info.fps, Fraction(30, 1))
        self.assertEqual(info.frame_count, 4)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_accepts_millisecond_quantized_high_fps_stream(
        self, run: object, _: object
    ) -> None:
        interval = Fraction(1001, 60000)
        packets = [
            {"pts_time": f"{round(index * interval * 1000) / 1000:.3f}"}
            for index in range(120)
        ]
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "60000/1001",
                "r_frame_rate": "60000/1001",
                "time_base": "1/1000",
                "nb_frames": "120",
            }),
            Mock(stdout=json.dumps({"packets": packets})),
        ]

        info = probe_video(Path("high-fps.mkv"))

        self.assertEqual(info.fps, Fraction(60000, 1001))
        self.assertEqual(info.frame_count, 120)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_accepts_remuxed_mp4_with_millisecond_quantized_timestamps(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "time_base": "1/16000",
                "nb_frames": "4",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000"},
                {"pts_time": "0.034"},
                {"pts_time": "0.066"},
                {"pts_time": "0.099"},
            ]})),
        ]

        info = probe_video(Path("remuxed.mp4"))

        self.assertEqual(info.fps, Fraction(30, 1))
        self.assertEqual(info.frame_count, 4)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_still_rejects_real_vfr_in_millisecond_container(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "time_base": "1/1000",
                "nb_frames": "3",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000"},
                {"pts_time": "0.033"},
                {"pts_time": "0.070"},
            ]})),
        ]

        with self.assertRaisesRegex(ValueError, "VFR detectado"):
            probe_video(Path("real-vfr.mkv"))

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_does_not_loosen_tolerance_when_interval_is_multiple_of_time_base(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "25/1",
                "r_frame_rate": "25/1",
                "time_base": "1/1000",
                "nb_frames": "3",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000"},
                {"pts_time": "0.042"},
                {"pts_time": "0.080"},
            ]})),
        ]

        with self.assertRaisesRegex(ValueError, "VFR detectado"):
            probe_video(Path("exact-ms-25fps-drift.mkv"))

    def test_normalize_mkv_to_mp4_preserves_cfr_detection_end_to_end(self) -> None:
        ffmpeg, _ = require_ffmpeg()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_mkv = root / "source.mkv"
            normalized_mp4 = root / "normalized.mp4"
            subprocess.run([
                ffmpeg, "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:r=30000/1001:d=2",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-c:v", "libx264", "-c:a", "libopus", str(source_mkv),
            ], check=True)

            mkv_info = probe_video(source_mkv)
            normalize_mp4_aac(source_mkv, normalized_mp4)
            mp4_info = probe_video(normalized_mp4)

            self.assertEqual(mkv_info.fps, Fraction(30000, 1001))
            self.assertEqual(mp4_info.fps, Fraction(30000, 1001))
            self.assertEqual(mp4_info.frame_count, mkv_info.frame_count)
            self.assertEqual(mp4_info.audio_codec, "aac")

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_recovers_clean_integer_rate_from_perturbed_mkv_header(
        self, run: object, _: object
    ) -> None:
        interval = Fraction(1, 30)
        packets = [
            {"pts_time": f"{round(index * interval * 1000) / 1000:.3f}"}
            for index in range(2000)
        ]
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "22171/739",
                "r_frame_rate": "22171/739",
                "time_base": "1/1000",
                "nb_frames": "2000",
            }),
            Mock(stdout=json.dumps({"packets": packets})),
        ]

        info = probe_video(Path("perturbed-30fps.mkv"))

        self.assertEqual(info.fps, Fraction(30, 1))
        self.assertEqual(info.frame_count, 2000)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_prefers_ntsc_derived_rate_when_closer_to_packet_span(
        self, run: object, _: object
    ) -> None:
        interval = Fraction(1001, 30000)
        packets = [
            {"pts_time": f"{round(index * interval * 1000) / 1000:.3f}"}
            for index in range(1000)
        ]
        run.side_effect = [
            _probe_result({
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "29975/1000",
                "r_frame_rate": "29975/1000",
                "time_base": "1/1000",
                "nb_frames": "1000",
            }),
            Mock(stdout=json.dumps({"packets": packets})),
        ]

        info = probe_video(Path("perturbed-ntsc.mkv"))

        self.assertEqual(info.fps, Fraction(30000, 1001))
        self.assertEqual(info.frame_count, 1000)

    @patch("src.media.require_ffmpeg", return_value=("ffmpeg", "ffprobe"))
    @patch("src.media.subprocess.run")
    def test_probe_does_not_derive_rate_far_from_declared_header(
        self, run: object, _: object
    ) -> None:
        run.side_effect = [
            _probe_result({
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30/1",
                "r_frame_rate": "30/1",
                "time_base": "1/1000",
                "nb_frames": "3",
            }),
            Mock(stdout=json.dumps({"packets": [
                {"pts_time": "0.000"},
                {"pts_time": "0.050"},
                {"pts_time": "0.100"},
            ]})),
        ]

        with self.assertRaisesRegex(ValueError, "VFR detectado"):
            probe_video(Path("wrong-rate-20fps.mkv"))

    def test_replace_file_retries_transient_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "temp.mp4"
            destination = root / "final.mp4"
            source.write_bytes(b"payload")
            original_replace = Path.replace
            attempts = 0

            def flaky_replace(self_path: Path, target: Path) -> Path:
                nonlocal attempts
                attempts += 1
                if attempts < 3:
                    raise PermissionError("locked by explorer")
                return original_replace(self_path, target)

            with patch.object(Path, "replace", flaky_replace), \
                    patch("src.media.time.sleep") as sleep:
                replace_file(source, destination, attempts=4, delay=0.05)

            self.assertEqual(attempts, 3)
            self.assertEqual(sleep.call_count, 2)
            self.assertFalse(source.exists())
            self.assertEqual(destination.read_bytes(), b"payload")

    def test_unlink_file_retries_and_logs_on_persistent_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory) / "stuck.tmp.mp4"
            temp.write_bytes(b"temp")
            original_unlink = Path.unlink
            attempts = 0

            def flaky_unlink(self_path: Path, missing_ok: bool = False) -> None:
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise PermissionError("locked")
                original_unlink(self_path, missing_ok=missing_ok)

            with patch.object(Path, "unlink", flaky_unlink), \
                    patch("src.media.time.sleep"):
                unlink_file(temp, attempts=3, delay=0.05)
            self.assertFalse(temp.exists())

            persistent = Path(directory) / "locked.tmp.mp4"
            persistent.write_bytes(b"locked")
            with patch.object(Path, "unlink", side_effect=PermissionError("still locked")), \
                    patch("src.media.time.sleep"), \
                    self.assertLogs("src.media", "WARNING") as logs:
                unlink_file(persistent, attempts=2, delay=0.05)
            self.assertIn("locked.tmp.mp4", "\n".join(logs.output))
            persistent.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
