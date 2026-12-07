from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.captions import (
    declares_ruby,
    declares_vtt_region,
    has_complex_bidi,
    parse_caption_data,
    parse_webvtt,
)
from src.models import CaptionRun, Cue


class StyledCaptionTests(unittest.TestCase):
    def test_vtt_resolves_run_styles_without_dropping_black_text(self) -> None:
        content = """WEBVTT
Style:
::cue(c.color000000) { color: rgb(0,0,0); }
::cue(.colorEB221D) { color: rgb(235,34,29); }

lyric
00:00:01.000 --> 00:00:03.000 line:28%
<c.color000000><b>proble</b></c><c.colorEB221D><i><u>ma</u></i></c>
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "caption.vtt"
            path.write_text(content, encoding="utf-8")
            cue = parse_webvtt(path)[0]

        self.assertEqual(cue.text, "<b>proble</b><i><u>ma</u></i>")
        self.assertEqual(cue.settings, {"line": "28%"})
        self.assertEqual(len(cue.runs), 2)
        self.assertEqual(cue.runs[0].text, "proble")
        self.assertEqual(cue.runs[0].color, "rgb(0,0,0)")
        self.assertTrue(cue.runs[0].bold)
        self.assertEqual(cue.runs[0].classes, ("color000000",))
        self.assertEqual(cue.runs[1].text, "ma")
        self.assertEqual(cue.runs[1].color, "rgb(235,34,29)")
        self.assertTrue(cue.runs[1].italic)
        self.assertTrue(cue.runs[1].underline)

    def test_internal_timestamp_applies_to_following_runs(self) -> None:
        content = """WEBVTT

00:00:01.000 --> 00:00:03.000
antes<00:00:01.500><i>depois</i>
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "caption.vtt"
            path.write_text(content, encoding="utf-8")
            cue = parse_webvtt(path)[0]

        self.assertEqual([run.text for run in cue.runs], ["antes", "depois"])
        self.assertIsNone(cue.runs[0].timestamp)
        self.assertEqual(cue.runs[1].timestamp, 1.5)
        self.assertTrue(cue.runs[1].italic)
        self.assertEqual(cue.text, "antes<i>depois</i>")

    def test_json_always_provides_a_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "caption.json"
            path.write_text(json.dumps([{"start": 0, "end": 1, "text": ""}]),
                            encoding="utf-8")
            cue = parse_caption_data(path)[0]

        self.assertEqual(len(cue.runs), 1)
        self.assertEqual(cue.runs[0].text, "")

    def test_existing_cue_constructor_remains_compatible(self) -> None:
        cue = Cue(1.0, 2.0, "texto", "id", {"align": "start"})
        run = CaptionRun("texto", "#FFFFFF", True, False, True, ("class",), 1.5)

        self.assertEqual(cue.text, "texto")
        self.assertEqual(cue.settings, {"align": "start"})
        self.assertEqual(cue.runs, ())
        self.assertIsNone(cue.geometry)
        self.assertIsNone(run.font_style)
        self.assertIsNone(run.font_size)
        self.assertIsNone(run.opacity)
        self.assertIsNone(run.background_color)
        self.assertIsNone(run.background_opacity)
        self.assertIsNone(run.edge_type)
        self.assertIsNone(run.edge_color)

    def test_vtt_preserves_author_order_for_layering(self) -> None:
        content = """WEBVTT

long-layer
00:00:01.000 --> 00:00:03.000
primeira

short-layer
00:00:01.000 --> 00:00:02.000
segunda
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "layers.vtt"
            path.write_text(content, encoding="utf-8")
            cues = parse_webvtt(path)

        self.assertEqual([cue.identifier for cue in cues], ["long-layer", "short-layer"])

    def test_json3_enriches_vtt_runs_with_inherited_pen_styles(self) -> None:
        vtt = """WEBVTT

first
00:00:01.000 --> 00:00:02.000 line:28%
VTT <b>original</b>

second
00:00:02.000 --> 00:00:03.500 align:start
Outro texto
"""
        json3 = {
            "pens": [
                {
                    "fcForeColor": 0x123456,
                    "foForeAlpha": 128,
                    "bcBackColor": 0x010203,
                    "boBackAlpha": 0,
                    "etEdgeType": 3,
                    "ecEdgeColor": 0x040506,
                    "bAttr": True,
                    "fsFontStyle": 7,
                    "szPenSize": 110,
                },
                {"pParentId": 0, "fsFontStyle": 5, "iAttr": True},
                {"pParentId": 1, "uAttr": True},
            ],
            "events": [
                {
                    "tStartMs": 1001,
                    "dDurationMs": 999,
                    "segs": [
                        {"utf8": "A", "pPenId": 0},
                        {"utf8": "", "pPenId": 1},
                        {"pPenId": 1},
                        {"utf8": "B", "pPenId": 0},
                        {"utf8": "C", "pPenId": 1},
                    ],
                },
                {
                    "tStartMs": 2000,
                    "dDurationMs": 1500,
                    "pPenId": 0,
                    "segs": [
                        {"utf8": "D", "pPenId": 2},
                        {"utf8": "E"},
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            vtt_path = Path(directory) / "caption.vtt"
            style_path = Path(directory) / "caption.json3"
            vtt_path.write_text(vtt, encoding="utf-8")
            style_path.write_text(json.dumps(json3), encoding="utf-8")
            cues = parse_caption_data(vtt_path, style_path)

        self.assertEqual(cues[0].text, "VTT <b>original</b>")
        self.assertEqual(cues[0].identifier, "first")
        self.assertEqual(cues[0].settings, {"line": "28%"})
        self.assertEqual([run.text for run in cues[0].runs], ["AB", "C"])
        self.assertEqual(cues[0].runs[0].color, "#123456")
        self.assertTrue(cues[0].runs[0].bold)
        self.assertEqual(cues[0].runs[0].font_style, 7)
        self.assertEqual(cues[0].runs[0].font_size, 110)
        self.assertAlmostEqual(cues[0].runs[0].opacity or 0, 128 / 255)
        self.assertEqual(cues[0].runs[0].background_color, "#010203")
        self.assertEqual(cues[0].runs[0].background_opacity, 0)
        self.assertEqual(cues[0].runs[0].edge_type, 3)
        self.assertEqual(cues[0].runs[0].edge_color, "#040506")
        self.assertTrue(cues[0].runs[1].italic)
        self.assertEqual(cues[0].runs[1].font_style, 5)
        self.assertEqual(cues[0].runs[1].font_size, 110)
        self.assertEqual([run.text for run in cues[1].runs], ["D", "E"])
        self.assertTrue(cues[1].runs[0].underline)
        self.assertEqual(cues[1].runs[0].font_style, 5)
        self.assertEqual(cues[1].runs[1].font_style, 7)
        self.assertEqual(cues[1].runs[1].font_size, 110)
        self.assertAlmostEqual(cues[1].runs[1].opacity or 0, 128 / 255)

    def test_json3_preserves_geometry_without_rewriting_vtt_settings(self) -> None:
        vtt = """WEBVTT

00:00:01.000 --> 00:00:02.000 line:28% position:20% align:start
texto
"""
        json3 = {
            "wpWinPositions": [
                {},
                {"apPoint": 7, "ahHorPos": 50, "avVerPos": 98},
                {"wpParentId": 1, "ahHorPos": 51},
            ],
            "wsWinStyles": [
                {},
                {"juJustifCode": 0, "pdPrintDir": 0, "sdScrollDir": 0},
                {"wsParentId": 1, "juJustifCode": 2},
            ],
            "events": [{
                "tStartMs": 1000,
                "dDurationMs": 1000,
                "wpWinPosId": 2,
                "wsWinStyleId": 2,
                "segs": [{"utf8": "texto"}],
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            vtt_path = Path(directory) / "caption.vtt"
            style_path = Path(directory) / "caption.json3"
            vtt_path.write_text(vtt, encoding="utf-8")
            style_path.write_text(json.dumps(json3), encoding="utf-8")
            cue = parse_caption_data(vtt_path, style_path)[0]

        self.assertEqual(cue.settings, {
            "line": "28%", "position": "20%", "align": "start"
        })
        self.assertIsNotNone(cue.geometry)
        assert cue.geometry is not None
        self.assertEqual(cue.geometry.window_position_id, 2)
        self.assertEqual(cue.geometry.window_style_id, 2)
        self.assertEqual(cue.geometry.anchor_point, 7)
        self.assertEqual(cue.geometry.horizontal_position, 51)
        self.assertEqual(cue.geometry.vertical_position, 98)
        self.assertEqual(cue.geometry.justification, 2)
        self.assertEqual(cue.geometry.print_direction, 0)
        self.assertEqual(cue.geometry.scroll_direction, 0)

    def test_json3_timing_mismatch_is_rejected(self) -> None:
        vtt = """WEBVTT

00:00:01.000 --> 00:00:02.000
texto
"""
        json3 = {
            "events": [{
                "tStartMs": 1002,
                "dDurationMs": 1000,
                "segs": [{"utf8": "texto"}],
            }]
        }
        with tempfile.TemporaryDirectory() as directory:
            vtt_path = Path(directory) / "caption.vtt"
            style_path = Path(directory) / "caption.json3"
            vtt_path.write_text(vtt, encoding="utf-8")
            style_path.write_text(json.dumps(json3), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"índice 0.*tolerância 1ms"):
                parse_caption_data(vtt_path, style_path)


class UnimplementedFeatureDetectionTests(unittest.TestCase):
    def test_declares_vtt_region_finds_a_region_block(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "region.vtt"
            path.write_text(
                "WEBVTT\n\nREGION\nid:top\n\n00:00:01.000 --> 00:00:02.000\ntexto\n",
                encoding="utf-8",
            )
            self.assertTrue(declares_vtt_region(path))

    def test_declares_vtt_region_is_false_without_one(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plain.vtt"
            path.write_text(
                "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\ntexto\n", encoding="utf-8"
            )
            self.assertFalse(declares_vtt_region(path))

    def test_declares_ruby_finds_ruby_markup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ruby.vtt"
            path.write_text(
                "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n"
                "<ruby>base<rt>anotação</rt></ruby>\n",
                encoding="utf-8",
            )
            self.assertTrue(declares_ruby(path))

    def test_declares_ruby_is_false_for_plain_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plain.vtt"
            path.write_text(
                "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<b>texto</b>\n",
                encoding="utf-8",
            )
            self.assertFalse(declares_ruby(path))

    def test_has_complex_bidi_true_only_when_directions_mix(self) -> None:
        latin_only = [Cue(0, 1, "hello", runs=(CaptionRun("hello"),))]
        rtl_only = [Cue(0, 1, "שלום", runs=(CaptionRun("שלום"),))]
        mixed = [Cue(0, 1, "hello שלום", runs=(CaptionRun("hello שלום"),))]

        self.assertFalse(has_complex_bidi(latin_only))
        self.assertFalse(has_complex_bidi(rtl_only))
        self.assertTrue(has_complex_bidi(mixed))


if __name__ == "__main__":
    unittest.main()
