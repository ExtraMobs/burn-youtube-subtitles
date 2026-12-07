from __future__ import annotations

import io
from pathlib import Path
import unittest
from unittest.mock import patch

import pygame

from src.caption_rules import (
    CaptionAppearance, CaptionTransition, cue_runs, deduplicate_cues,
    edge_shadows, fractional_offset,
)
from src.models import CaptionRun, Cue
from src.pygame_renderer import PygameCaptionRenderer, _translate_alpha


class PygameRendererTests(unittest.TestCase):
    def test_caption_scale_grows_corner_cues_toward_the_center(self) -> None:
        corners = [
            Cue(0, 1, "Texto", settings={
                "position": f"{x}%,{horizontal}", "line": f"{y}%,{vertical}",
            })
            for x, horizontal in ((10, "line-left"), (90, "line-right"))
            for y, vertical in ((10, "start"), (90, "end"))
        ]
        normal = PygameCaptionRenderer(corners, 640, 360)
        enlarged = PygameCaptionRenderer(corners, 640, 360, caption_scale=2.0)

        for index, cue in enumerate(corners):
            small = normal._prepare_cue(index).bounds
            large = enlarged._prepare_cue(index).bounds
            with self.subTest(settings=cue.settings):
                anchored_left = "line-left" in cue.settings["position"]
                anchored_top = "start" in cue.settings["line"]
                self.assertEqual(large.left if anchored_left else large.right,
                                 small.left if anchored_left else small.right)
                self.assertEqual(large.top if anchored_top else large.bottom,
                                 small.top if anchored_top else small.bottom)
                self.assertGreater(large.width, small.width)
                self.assertGreater(large.height, small.height)

        default = Cue(0, 1, "Texto")
        self.assertEqual(
            PygameCaptionRenderer([default], 640, 360)._prepare_cue(0).bounds.bottom,
            PygameCaptionRenderer(
                [default], 640, 360, caption_scale=2.0
            )._prepare_cue(0).bounds.bottom,
        )

    def test_caption_scale_keeps_numeric_line_anchor(self) -> None:
        for line, anchor in (("2", "top"), ("-2", "bottom")):
            cue = Cue(0, 1, "Texto", settings={"line": line})
            normal = PygameCaptionRenderer([cue], 640, 360)._prepare_cue(0).bounds
            enlarged = PygameCaptionRenderer(
                [cue], 640, 360, caption_scale=2.0
            )._prepare_cue(0).bounds
            with self.subTest(line=line):
                self.assertEqual(getattr(enlarged, anchor), getattr(normal, anchor))

    def test_scaled_outline_does_not_accumulate_alpha(self) -> None:
        cue = Cue(0, 1, "M", runs=(CaptionRun(
            "M", color="#FFFFFF", opacity=0.05, edge_type=3,
        ),))

        maximum_alpha = []
        for scale in (1.0, 2.0):
            renderer = PygameCaptionRenderer(
                [cue], 320, 180, style={"window": {"fontSize": "20px"}},
                caption_scale=scale,
            )
            image = renderer._prepare_cue(0).lines[0][0].image
            maximum_alpha.append(max(
                image.get_at((x, y)).a
                for y in range(image.get_height())
                for x in range(image.get_width())
            ))
        self.assertAlmostEqual(maximum_alpha[0], maximum_alpha[1], delta=10)

    def test_all_json3_edge_types_render_their_css_shadows(self) -> None:
        dark = (34, 34, 34, 255)
        light = (204, 204, 204, 255)
        profiles = {
            edge_type: edge_shadows(edge_type, 64, dark, light)
            for edge_type in range(1, 5)
        }

        self.assertTrue(all(shadow[2] == 0 for shadow in profiles[1]))
        self.assertEqual([shadow[3] for shadow in profiles[2]], [light, dark])
        self.assertEqual(profiles[3][0][4], 5)
        self.assertTrue(all(shadow[2] > 0 for shadow in profiles[3]))
        self.assertTrue(all(shadow[2] > 0 for shadow in profiles[4]))
        self.assertEqual(edge_shadows(4, 40, dark, light)[0][0], 2.5)

        rasters: set[tuple[tuple[int, int], bytes]] = set()
        for edge_type in range(1, 5):
            run = CaptionRun(
                "M", color="rgba(255,255,255,0)", edge_type=edge_type,
                edge_color="#00FF00",
            )
            renderer = PygameCaptionRenderer(
                [Cue(0, 1, "M", runs=(run,))], 640, 360,
                style={"window": {"fontSize": "40px"}},
                background_transparency=1.0,
            )
            rendered = renderer._prepare_cue(0).lines[0][0]
            rasters.add((
                rendered.image.get_size(),
                pygame.image.tobytes(rendered.image, "RGBA"),
            ))
            pixels = [
                pixel
                for y in range(rendered.image.get_height())
                for x in range(rendered.image.get_width())
                if (pixel := rendered.image.get_at((x, y))).a
            ]
            with self.subTest(edge_type=edge_type):
                self.assertEqual(rendered.width, renderer._measure((run,)))
                self.assertLess(rendered.offset, 0)
                self.assertTrue(pixels)
                self.assertTrue(all(pixel[:3] == (0, 255, 0) for pixel in pixels))
                if edge_type in (3, 4):
                    self.assertTrue(any(0 < pixel.a < 255 for pixel in pixels))
        self.assertEqual(len(rasters), 4)

    def test_fractional_shadow_offset_is_preserved(self) -> None:
        def centroid(edge_type: int | None) -> float:
            run = (
                CaptionRun("M", color="#00FF00")
                if edge_type is None else CaptionRun(
                    "M", color="rgba(255,255,255,0)", edge_type=edge_type,
                    edge_color="#00FF00",
                )
            )
            renderer = PygameCaptionRenderer(
                [Cue(0, 1, "M", runs=(run,))], 640, 360,
                style={"window": {"fontSize": "40px"}},
                background_transparency=1.0,
            )
            rendered = renderer._prepare_cue(0).lines[0][0]
            pixels = [
                (x, y, rendered.image.get_at((x, y)).a)
                for y in range(rendered.image.get_height())
                for x in range(rendered.image.get_width())
                if rendered.image.get_at((x, y)).a
            ]
            alpha = sum(pixel[2] for pixel in pixels)
            return sum((x + rendered.offset) * value
                       for x, _, value in pixels) / alpha

        glyph = centroid(None)
        drop_shadow = centroid(4)  # 40px / 16 = 2.5px CSS offset.
        self.assertAlmostEqual(drop_shadow - glyph, 2.5, delta=0.1)

        point = pygame.Surface((1, 1), pygame.SRCALPHA, 32)
        point.fill((255, 255, 255, 255))
        for expected in (-1.25, 1.25):
            whole, fraction = fractional_offset(expected)
            shifted = _translate_alpha(point, fraction, 0.0)
            alpha = [shifted.get_at((x, 0)).a
                     for x in range(shifted.get_width())]
            actual = whole + sum(x * value for x, value in enumerate(alpha)) / sum(alpha)
            self.assertAlmostEqual(actual, expected, delta=0.01)

    def test_reference_ratios_scale_for_different_aspect_ratios(self) -> None:
        sixteen_nine = CaptionAppearance.measured(1920, 1080)
        ultrawide = CaptionAppearance.measured(2560, 1080)
        vertical = CaptionAppearance.measured(1080, 1920)
        very_wide = CaptionAppearance.measured(3840, 720)

        self.assertEqual((sixteen_nine.font_size, sixteen_nine.horizontal_padding,
                          sixteen_nine.vertical_padding, sixteen_nine.bottom_margin),
                         (48, 14, 5, 21))
        self.assertEqual((ultrawide.font_size, ultrawide.horizontal_padding,
                          ultrawide.vertical_padding, ultrawide.bottom_margin),
                         (48, 14, 5, 21))
        self.assertEqual((vertical.font_size, vertical.horizontal_padding,
                          vertical.vertical_padding, vertical.bottom_margin),
                         (36, 10, 3, 38))
        self.assertEqual(very_wide.font_size, 32)

    def test_bold_run_uses_a_distinct_strong_style(self) -> None:
        renderer = PygameCaptionRenderer([], 1920, 816)
        regular = renderer._measure((CaptionRun("Legenda"),))
        bold = renderer._measure((CaptionRun("Legenda", bold=True),))
        self.assertGreater(bold, regular)

    def test_default_uses_bundled_youtube_caption_families(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)
        paths = {Path(font.path).name for font in renderer.fonts.values()}
        bold_font, bold_style, size = renderer._font_style(
            CaptionRun("texto", bold=True)
        )

        self.assertEqual(paths, {
            "Roboto-Regular.ttf", "Roboto-Bold.ttf",
            "Roboto-Italic.ttf", "Roboto-BoldItalic.ttf",
            "CutiveMono-Regular.ttf", "NotoSerif.ttf", "NotoSerif-Italic.ttf",
            "DroidSansMono.ttf", "ComingSoon-Regular.ttf", "DancingScript.ttf",
            "CarroisGothicSC-Regular.ttf",
        })
        self.assertEqual(Path(bold_font.path).name, "Roboto-Bold.ttf")
        self.assertFalse(bold_style & pygame.freetype.STYLE_STRONG)
        self.assertEqual(size, renderer.appearance.font_size)

    def test_json3_font_style_codes_select_distinct_families(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)
        expected = {
            1: "CutiveMono-Regular.ttf",
            2: "NotoSerif.ttf",
            3: "DroidSansMono.ttf",
            4: "Roboto-Bold.ttf",
            5: "ComingSoon-Regular.ttf",
            6: "DancingScript.ttf",
            7: "CarroisGothicSC-Regular.ttf",
        }

        selected = {
            code: Path(renderer._font_style(
                CaptionRun("Mal", bold=True, font_style=code)
            )[0].path).name
            for code in expected
        }

        self.assertEqual(selected, expected)

    def test_glyphs_missing_from_the_primary_font_fall_back_to_noto_sans(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)
        run = CaptionRun("AɒB", bold=True)

        pieces = renderer._split_by_glyph_coverage(run)

        self.assertEqual([piece.text for piece, _, _, _ in pieces], ["A", "ɒ", "B"])
        fonts = [Path(font.path).name for _, font, _, _ in pieces]
        self.assertEqual(fonts, [
            "Roboto-Bold.ttf", "NotoSans-Regular.ttf", "Roboto-Bold.ttf",
        ])
        _, fallback_style, _ = pieces[1][1], pieces[1][2], pieces[1][3]
        self.assertTrue(fallback_style & pygame.freetype.STYLE_STRONG)

    def test_a_glyph_missing_from_both_primary_and_fallback_still_renders(self) -> None:
        cue = Cue(0, 1, "\U0001F600", runs=(CaptionRun("\U0001F600"),))
        renderer = PygameCaptionRenderer([cue], 320, 180)

        pygame.image.load(io.BytesIO(renderer.frame(0.5)))

    def test_family_switch_keeps_glyph_height(self) -> None:
        renderer = PygameCaptionRenderer([], 1920, 1080)

        heights = {}
        for code in (None, 1, 2, 3, 5, 6, 7):
            run = CaptionRun("H", font_style=code)
            _, font, _, size = renderer._split_by_glyph_coverage(run)[0]
            heights[code] = font.get_metrics("H", size=size)[0][3]

        reference = heights[None]
        for code, height in heights.items():
            with self.subTest(font_style=code):
                self.assertAlmostEqual(height, reference, delta=1)

    def test_symbols_fall_back_to_symbol_fonts(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)

        pieces = renderer._split_by_glyph_coverage(CaptionRun("♪A♥"))

        self.assertEqual([piece.text for piece, _, _, _ in pieces], ["♪", "A", "♥"])
        self.assertEqual(
            [Path(font.path).name for _, font, _, _ in pieces],
            ["NotoSansSymbols-Regular.ttf", "Roboto-Regular.ttf",
             "NotoSansSymbols2-Regular.ttf"],
        )

    def test_canadian_syllabics_fall_back_to_canadian_aboriginal(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)

        pieces = renderer._split_by_glyph_coverage(CaptionRun("ǝpsǝᗡ"))

        by_font = {Path(font.path).name for _, font, _, _ in pieces}
        self.assertIn("NotoSansCanadianAboriginal-Regular.ttf", by_font)
        self.assertNotIn(None, by_font)
        syllabics = [font for piece, font, _, _ in pieces if "ᗡ" in piece.text]
        self.assertTrue(all(
            font.get_metrics("ᗡ")[0] is not None for font in syllabics
        ))

    def test_variation_selector_and_joiner_never_render_tofu(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)

        pieces = renderer._split_by_glyph_coverage(CaptionRun("♪\ufe0f"))
        self.assertEqual([piece.text for piece, _, _, _ in pieces], ["♪"])

        joined = renderer._split_by_glyph_coverage(CaptionRun("A\u200dB"))
        self.assertEqual("".join(piece.text for piece, _, _, _ in joined), "A\u200dB")
        for piece, font, _, _ in joined:
            if "\u200d" in piece.text:
                self.assertIsNotNone(font.get_metrics("\u200d")[0])

    def test_json3_pen_size_follows_the_players_quarter_step_rule(self) -> None:
        # captions.js: fontSizeIncrement = sz/100 - 1, aplicado como
        # 1 + 0.25*increment — sz=200 rende 1.25x, sz=50 rende 0.875x.
        renderer = PygameCaptionRenderer([], 1920, 816)

        def width(font_size: int | None) -> int:
            return renderer._measure((CaptionRun("Juntei", font_size=font_size),))

        base = width(None)
        self.assertEqual(width(100), base)
        self.assertAlmostEqual(width(200) / base, 1.25, delta=0.02)
        self.assertAlmostEqual(width(50) / base, 0.875, delta=0.02)
        self.assertLess(width(93), width(100))
        self.assertLess(width(100), width(107))

    def test_json3_foreground_alpha_is_applied_per_run(self) -> None:
        cue = Cue(0, 1, "X", runs=(
            CaptionRun("X", "rgb(235,34,29)", True, opacity=0.25),
        ))
        surface = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([cue], 320, 180, style={
                "segment": {"backgroundColor": "rgba(0,0,0,0)"},
            }, background_transparency=1.0).frame(0.5)
        ))
        alpha = max(surface.get_at((x, y)).a for y in range(180) for x in range(320))

        self.assertGreater(alpha, 0)
        self.assertLessEqual(alpha, 64)

    def test_authored_alpha_is_applied_at_cue_start(self) -> None:
        cue = Cue(0, 1, "X", runs=(CaptionRun("X", opacity=0.5),))
        renderer = PygameCaptionRenderer([cue], 320, 180, style={
            "segment": {"backgroundColor": "rgba(0,0,0,0)"},
        }, background_transparency=1.0)

        surface = pygame.image.load(io.BytesIO(renderer.frame(0)))
        alpha = max(surface.get_at((x, y)).a for y in range(180) for x in range(320))
        opaque = pygame.image.load(io.BytesIO(PygameCaptionRenderer([
            Cue(0, 1, "X", runs=(CaptionRun("X", opacity=1.0),))
        ], 320, 180, style={
            "segment": {"backgroundColor": "rgba(0,0,0,0)"},
        }, background_transparency=1.0).frame(0)))
        opaque_alpha = max(
            opaque.get_at((x, y)).a for y in range(180) for x in range(320)
        )
        self.assertAlmostEqual(alpha / opaque_alpha, 0.5, delta=0.02)

    def test_json3_zero_width_markers_do_not_render_missing_glyph_boxes(self) -> None:
        marked = Cue(0, 1, "Mal", runs=(
            CaptionRun("\u200b \u200bMal\u200b \u200b", "#EB221D", True,
                       font_style=1, font_size=189),
        ))
        clean = Cue(1, 2, "Mal", runs=(
            CaptionRun(" Mal ", "#EB221D", True, font_style=1, font_size=189),
        ))
        renderer = PygameCaptionRenderer([marked, clean], 640, 360)

        marked_pixels = pygame.image.tobytes(
            pygame.image.load(io.BytesIO(renderer.frame(0.5))), "RGBA"
        )
        clean_pixels = pygame.image.tobytes(
            pygame.image.load(io.BytesIO(renderer.frame(1.5))), "RGBA"
        )

        self.assertEqual(marked_pixels, clean_pixels)

    def test_joiners_are_preserved_for_text_shaping(self) -> None:
        cue = Cue(0, 1, "A\u200cB\u200dC", runs=(CaptionRun("A\u200cB\u200dC"),))

        self.assertEqual(cue_runs(cue)[0].text, "A\u200cB\u200dC")

    def test_hangul_filler_renders_as_space_instead_of_tofu(self) -> None:
        cue = Cue(0, 1, "x", runs=(CaptionRun("Certo\u3164ou\u3164errado"),))

        self.assertEqual(cue_runs(cue)[0].text, "Certo ou errado")

    def test_diagnostic_line_height_is_applied(self) -> None:
        renderer = PygameCaptionRenderer([Cue(0, 1, "X")], 640, 360, style={
            "window": {"fontFamily": "Arial", "lineHeight": "31px"}
        })

        self.assertEqual(renderer.line_height, 31)
        self.assertEqual(
            renderer._prepare_cue(0).line_box_heights[0],
            31 + 2 * renderer.appearance.vertical_padding,
        )
        enlarged = PygameCaptionRenderer([Cue(0, 1, "X")], 640, 360, style={
            "window": {"lineHeight": "31px"}
        }, caption_scale=2.0)
        self.assertEqual(enlarged.line_height, 62)
        normal = PygameCaptionRenderer([Cue(0, 1, "X")], 640, 360,
                                       caption_scale=2.0)
        normal_keyword = PygameCaptionRenderer(
            [Cue(0, 1, "X")], 640, 360,
            style={"window": {"lineHeight": "normal"}}, caption_scale=2.0,
        )
        self.assertEqual(normal_keyword.line_height, normal.line_height)

    def test_diagnostic_opacity_multiplies_text_and_background_alpha(self) -> None:
        appearance = CaptionAppearance.measured(640, 360, {
            "window": {"color": "rgba(255, 255, 255, 0.8)", "opacity": "50%"},
            "segment": {"backgroundColor": "rgba(8, 8, 8, 0.6)"},
        })

        self.assertEqual(appearance.text_color[3], 204)
        self.assertEqual(appearance.background_color[3], 153)
        self.assertEqual(appearance.opacity, 0.5)

        cue = Cue(0, 1, "X")
        surface = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([cue], 640, 360, style={
                "window": {"opacity": "50%"},
                "segment": {"backgroundColor": "rgba(8, 8, 8, 0.6)"},
            }, background_transparency=0.4).frame(0.5)
        ))
        self.assertIn(77, {surface.get_at((x, y)).a
                           for y in range(360) for x in range(640)})

    def test_cue_timing_is_start_inclusive_and_end_exclusive(self) -> None:
        renderer = PygameCaptionRenderer([Cue(1, 2, "texto")], 320, 180)

        self.assertEqual(renderer.active(0.999), ())
        self.assertEqual(renderer.active(1.0), (0,))
        self.assertEqual(renderer.active(1.999), (0,))
        self.assertEqual(renderer.active(2.0), ())

    def test_overlay_has_video_dimensions_and_transparent_corners(self) -> None:
        cue = Cue(0, 1, "teste", runs=(CaptionRun("teste", "rgb(235,34,29)", True),))
        renderer = PygameCaptionRenderer([cue], 320, 180)
        png = renderer.frame(0.5)
        surface = pygame.image.load(io.BytesIO(png))

        self.assertEqual(surface.get_size(), (320, 180))
        self.assertEqual(surface.get_at((0, 0)).a, 0)
        self.assertGreater(max(surface.get_at((x, y)).a
                               for x in range(320) for y in range(180)), 0)

    def test_black_prefix_keeps_red_suffix_at_the_right(self) -> None:
        cue = Cue(0, 1, "problema", runs=(
            CaptionRun("proble", "rgb(0,0,0)", True),
            CaptionRun("ma", "rgb(235,34,29)", True),
        ))
        renderer = PygameCaptionRenderer([cue], 640, 360)
        surface = pygame.image.load(io.BytesIO(renderer.frame(0.5)))
        red_x = [x for x in range(640) for y in range(360)
                 if (pixel := surface.get_at((x, y))).r > 150 and pixel.g < 80]

        self.assertTrue(red_x)
        self.assertGreater(min(red_x), 320)

    def test_active_cues_are_cached_across_identical_frames(self) -> None:
        renderer = PygameCaptionRenderer([Cue(0, 1, "texto"), Cue(1, 2, "outro")], 160, 90)
        calls = 0
        prepare = renderer._prepare_cue

        def counted(index: int):
            nonlocal calls
            calls += 1
            return prepare(index)

        renderer._prepare_cue = counted  # type: ignore[method-assign]
        first = renderer.frame(0.6)
        second = renderer.frame(0.9)
        third = renderer.frame(1.5)

        self.assertEqual(calls, 2)
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)

    def test_plain_vtt_cue_is_visible_at_its_start(self) -> None:
        surface = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([Cue(0, 1, "texto")], 320, 180).frame(0)
        ))

        self.assertGreater(max(surface.get_at((x, y)).a
                               for y in range(180) for x in range(320)), 0)

    def test_active_cues_are_selected_without_state_or_reordering(self) -> None:
        renderer = PygameCaptionRenderer([
            Cue(1, 4, "primeiro"),
            Cue(0, 2, "segundo"),
            Cue(3, 5, "terceiro"),
        ], 160, 90)

        self.assertEqual(renderer.active(0.5), (1,))
        self.assertEqual(renderer.active(1.5), (0, 1))
        self.assertEqual(renderer.active(3.5), (0, 2))
        self.assertEqual(renderer.active(0.5), (1,))

    def test_color_boundary_does_not_change_box_width(self) -> None:
        first = Cue(0, 1, "problema", runs=(
            CaptionRun("pro", "rgb(0,0,0)", True),
            CaptionRun("blema", "rgb(235,34,29)", True),
        ))
        second = Cue(1, 2, "problema", runs=(
            CaptionRun("proble", "rgb(0,0,0)", True),
            CaptionRun("ma", "rgb(235,34,29)", True),
        ))
        renderer = PygameCaptionRenderer([first, second], 640, 360)

        def alpha_width(at: float) -> int:
            surface = pygame.image.load(io.BytesIO(renderer.frame(at)))
            points = [(x, y) for y in range(360) for x in range(640)
                      if surface.get_at((x, y)).a]
            return max(x for x, _ in points) - min(x for x, _ in points) + 1

        self.assertEqual(alpha_width(0.5), alpha_width(1.5))

    def test_color_boundary_does_not_change_raster_when_colors_match(self) -> None:
        first = Cue(0, 1, "problema", runs=(
            CaptionRun("pro", "rgb(235,34,29)", True),
            CaptionRun("blema", "rgb(235,34,29)", True),
        ))
        second = Cue(1, 2, "problema", runs=(
            CaptionRun("proble", "rgb(235,34,29)", True),
            CaptionRun("ma", "rgb(235,34,29)", True),
        ))
        renderer = PygameCaptionRenderer([first, second], 640, 360)
        first_pixels = pygame.image.tobytes(
            pygame.image.load(io.BytesIO(renderer.frame(0.5))), "RGBA"
        )
        second_pixels = pygame.image.tobytes(
            pygame.image.load(io.BytesIO(renderer.frame(1.5))), "RGBA"
        )

        self.assertEqual(first_pixels, second_pixels)

    def test_internal_timestamp_keeps_future_text_visible_without_css(self) -> None:
        cue = Cue(0, 2, "antesdepois", runs=(
            CaptionRun("antes", "rgb(235,34,29)"),
            CaptionRun("depois", "rgb(0,0,255)", timestamp=1.0),
        ))
        renderer = PygameCaptionRenderer([cue], 640, 360)

        early = renderer.frame(0.75)
        late = renderer.frame(1.25)
        self.assertEqual(early, late)
        early_surface = pygame.image.load(io.BytesIO(early))
        self.assertTrue(any(early_surface.get_at((x, y)).b > 150
                            for x in range(640) for y in range(360)))

    def test_wrap_drops_boundary_spaces(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)
        run = CaptionRun("one two")
        maximum = max(
            renderer._measure((CaptionRun("one"),)),
            renderer._measure((CaptionRun("two"),)),
        )
        lines = renderer._wrap((run,), maximum)

        self.assertEqual(["".join(item.text for item in line) for line in lines],
                         ["one", "two"])

    def test_wrap_splits_token_larger_than_width(self) -> None:
        renderer = PygameCaptionRenderer([], 640, 360)
        run = CaptionRun("abcdefghij", "rgb(235,34,29)", True)
        maximum = renderer._measure((CaptionRun("abc", bold=True),))
        lines = renderer._wrap((run,), maximum)

        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(item.text for line in lines for item in line), run.text)
        self.assertTrue(all(renderer._measure(line) <= maximum for line in lines))
        self.assertTrue(all(item.color == run.color and item.bold
                            for line in lines for item in line))

    def test_simultaneous_cues_compose_source_over_in_author_order(self) -> None:
        # A percentage `line` keeps the WebVTT snap-to-lines flag false, so both
        # cues stay pinned to the exact same box (collision avoidance is skipped
        # for that case, matching Chromium) — needed to exercise composition of
        # two layers that truly occupy the same spot.
        red = Cue(0, 1, "texto", settings={"line": "50%"},
                  runs=(CaptionRun("texto", "rgb(235,34,29)", True),))
        blue = Cue(0, 1, "texto", settings={"line": "50%"},
                   runs=(CaptionRun("texto", "rgb(0,0,255)", True),))

        red_only = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([red], 640, 360).frame(0.5)
        ))
        blue_only = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([blue], 640, 360).frame(0.5)
        ))

        def compose(*layers: pygame.Surface) -> bytes:
            surface = pygame.Surface((640, 360), pygame.SRCALPHA, 32)
            surface.fill((0, 0, 0, 0))
            for layer in layers:
                surface.blit(layer, (0, 0))
            return pygame.image.tobytes(surface, "RGBA")

        red_then_blue = pygame.image.tobytes(pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([red, blue], 640, 360).frame(0.5)
        )), "RGBA")
        blue_then_red = pygame.image.tobytes(pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([blue, red], 640, 360).frame(0.5)
        )), "RGBA")

        expected_red_then_blue = compose(red_only, blue_only)
        expected_blue_then_red = compose(blue_only, red_only)
        self.assertLessEqual(max(abs(actual - expected) for actual, expected in zip(
            red_then_blue, expected_red_then_blue, strict=True
        )), 1)
        self.assertLessEqual(max(abs(actual - expected) for actual, expected in zip(
            blue_then_red, expected_blue_then_red, strict=True
        )), 1)
        self.assertNotEqual(red_then_blue, blue_then_red)

    def test_window_opacity_is_applied_per_layer(self) -> None:
        # Percentage `line` keeps both cues pinned to the same box (see the
        # composition test above) so this measures per-layer opacity stacking,
        # not collision avoidance.
        lower = Cue(0, 1, "", settings={"line": "50%"})
        upper = Cue(0, 1, "", settings={"line": "50%"})
        style = {
            "window": {"opacity": "50%"},
            "segment": {"backgroundColor": "rgba(8,8,8,0.5)"},
        }

        lower_only = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([lower], 320, 180, style=style).frame(0.5)
        ))
        upper_only = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([upper], 320, 180, style=style).frame(0.5)
        ))
        expected = lower_only.copy()
        expected.blit(upper_only, (0, 0))
        renderer = PygameCaptionRenderer([lower, upper], 320, 180, style=style)
        actual = pygame.image.load(io.BytesIO(renderer.frame(0.5)))
        point = renderer._prepare_cue(0).placement

        self.assertEqual(
            pygame.image.tobytes(actual, "RGBA"),
            pygame.image.tobytes(expected, "RGBA"),
        )
        self.assertGreater(actual.get_at((point.x, point.y)).a,
                           lower_only.get_at((point.x, point.y)).a)

    def test_background_transparency_does_not_change_text_alpha(self) -> None:
        cue = Cue(0, 1, "X", runs=(CaptionRun("X", opacity=0.5),))
        renderers = [
            PygameCaptionRenderer([cue], 320, 180, background_transparency=value)
            for value in (0.0, 0.25, 1.0)
        ]

        self.assertEqual(
            [renderer.appearance.background_color[3] for renderer in renderers],
            [255, 191, 0],
        )
        glyphs = [pygame.image.tobytes(
            renderer._prepare_cue(0).lines[0][0].image, "RGBA"
        ) for renderer in renderers]
        self.assertEqual(glyphs[0], glyphs[1])
        self.assertEqual(glyphs[1], glyphs[2])

        opaque = pygame.image.load(io.BytesIO(renderers[0].frame(0.5)))
        transparent = pygame.image.load(io.BytesIO(renderers[2].frame(0.5)))
        point = renderers[0]._prepare_cue(0).placement
        self.assertEqual(opaque.get_at((point.x, point.y)).a, 255)
        self.assertEqual(transparent.get_at((point.x, point.y)).a, 0)
        self.assertGreater(max(transparent.get_at((x, y)).a
                               for y in range(180) for x in range(320)), 0)

    def test_zero_authored_background_alpha_falls_back_to_cli_per_run(self) -> None:
        authored = Cue(0, 1, "AB", runs=(
            CaptionRun("A", background_opacity=0.0),
            CaptionRun("B", background_color="#00FF00", background_opacity=0.5),
        ))
        renderer = PygameCaptionRenderer(
            [authored], 320, 180, background_transparency=0.25
        )
        prepared = renderer._prepare_cue(0)

        self.assertEqual(
            [color for run in prepared.lines[0]
             for _, _, color in run.backgrounds],
            [(8, 8, 8, 191), (0, 255, 0, 128)],
        )

    def test_line_metrics_follow_each_lines_effective_font_size(self) -> None:
        cue = Cue(0, 1, "small\nBIG", runs=(
            CaptionRun("small\n", font_size=100),
            CaptionRun("BIG", font_size=200),
        ))
        renderer = PygameCaptionRenderer([cue], 640, 360)
        prepared = renderer._prepare_cue(0)

        self.assertGreater(prepared.line_box_heights[1], prepared.line_box_heights[0])
        self.assertGreater(prepared.baselines[1], prepared.baselines[0])
        self.assertEqual(
            prepared.box_height,
            sum(prepared.line_box_heights) + renderer.appearance.line_gap,
        )

    def test_background_and_edge_boundaries_preserve_typographic_width(self) -> None:
        plain = Cue(0, 1, "To", runs=(CaptionRun("To"),))
        styled = Cue(0, 1, "To", runs=(
            CaptionRun("T", background_opacity=0.0),
            CaptionRun("o", background_color="#00FF00", edge_type=3),
        ))
        renderer = PygameCaptionRenderer([plain, styled], 320, 180)

        plain_cue = renderer._prepare_cue(0)
        styled_cue = renderer._prepare_cue(1)
        self.assertEqual(styled_cue.widths, plain_cue.widths)
        self.assertEqual(len(styled_cue.lines[0]), 1)

    def test_json3_uniform_edge_remains_when_foreground_is_transparent(self) -> None:
        cue = Cue(0, 1, "X", runs=(CaptionRun(
            "X", "#FFFFFF", opacity=0.0,
            background_opacity=0.0, edge_type=3, edge_color="#00FF00",
        ),))
        surface = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer(
                [cue], 320, 180, background_transparency=0.0
            ).frame(0.5)
        ))

        self.assertTrue(any(
            (pixel := surface.get_at((x, y))).g > 200 and pixel.r < 30 and pixel.a > 0
            for y in range(180) for x in range(320)
        ))

    def test_default_position_cues_stack_instead_of_overlapping(self) -> None:
        red = Cue(0, 1, "texto", runs=(CaptionRun("texto", "rgb(235,34,29)", True),))
        blue = Cue(0, 1, "texto", runs=(CaptionRun("texto", "rgb(0,0,255)", True),))
        renderer = PygameCaptionRenderer([red, blue], 640, 360)

        # Sanity check: without collision handling both land on the same y.
        self.assertEqual(
            renderer._prepare_cue(0).placement.y, renderer._prepare_cue(1).placement.y
        )

        surface = pygame.image.load(io.BytesIO(renderer.frame(0.5)))
        red_ys = {y for x in range(640) for y in range(360)
                  if (pixel := surface.get_at((x, y))).r > 150 and pixel.b < 80 and pixel.a > 0}
        blue_ys = {y for x in range(640) for y in range(360)
                   if (pixel := surface.get_at((x, y))).b > 150 and pixel.r < 80 and pixel.a > 0}

        self.assertTrue(red_ys and blue_ys)
        self.assertFalse(red_ys & blue_ys)
        self.assertLess(max(blue_ys), min(red_ys))

    def test_simultaneous_cues_keep_distinct_positions(self) -> None:
        left = Cue(0, 1, "Mas-", settings={"position": "20%"},
                   runs=(CaptionRun("Mas-", "rgb(235,34,29)", True),))
        right = Cue(0, 1, "Mas-", settings={"position": "80%"},
                    runs=(CaptionRun("Mas-", "rgb(235,34,29)", True),))
        surface = pygame.image.load(io.BytesIO(
            PygameCaptionRenderer([left, right], 640, 360).frame(0.5)
        ))
        red_x = [x for x in range(640) for y in range(360)
                 if (pixel := surface.get_at((x, y))).r > 150 and pixel.g < 80]

        self.assertLess(min(red_x), 320)
        self.assertGreater(max(red_x), 320)

    def test_simultaneous_layers_are_not_discarded(self) -> None:
        positions = ("23%", "20%", "20%", "20%", "77%", "73%", "73%", "77%")
        colors = (
            "rgb(247,171,169)", "rgb(75,10,9)", "rgb(255,34,31)", "rgb(235,34,29)",
            "rgb(247,171,169)", "rgb(75,10,9)", "rgb(255,34,31)", "rgb(0,0,255)",
        )
        layers = [
            Cue(0, 1, "Mas-", settings={"position": position},
                runs=(CaptionRun("Mas-", color, True),))
            for position, color in zip(positions, colors, strict=True)
        ]
        renderer = PygameCaptionRenderer(layers, 640, 360)
        actual = renderer.frame(0.5)
        last_only = PygameCaptionRenderer([layers[3], layers[7]], 640, 360).frame(0.5)
        self.assertNotEqual(
            pygame.image.tobytes(pygame.image.load(io.BytesIO(actual)), "RGBA"),
            pygame.image.tobytes(pygame.image.load(io.BytesIO(last_only)), "RGBA"),
        )

    def test_text_color_overrides_default_without_overwriting_authored_run_color(self) -> None:
        cue = Cue(
            0, 1, "AB",
            runs=(CaptionRun("A"), CaptionRun(" B", color="#00FF00")),
        )
        renderer = PygameCaptionRenderer(
            [cue], 640, 360, background_transparency=1.0, text_color="#FFFF00",
        )
        surface = pygame.image.load(io.BytesIO(renderer.frame(0.5)))

        yellow_pixels = sum(
            1 for x in range(640) for y in range(360)
            if (p := surface.get_at((x, y))).a > 100 and p.r > 200 and p.g > 200 and p.b < 60
        )
        green_pixels = sum(
            1 for x in range(640) for y in range(360)
            if (p := surface.get_at((x, y))).a > 100 and p.g > 200 and p.r < 60 and p.b < 60
        )
        self.assertGreater(yellow_pixels, 0)
        self.assertGreater(green_pixels, 0)

    def test_invalid_text_color_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            PygameCaptionRenderer([], 640, 360, text_color="not-hex")

    def test_frame_rgba_matches_png_pixels_byte_for_byte(self) -> None:
        cue = Cue(0, 1, "Borda", runs=(CaptionRun("Borda", color="#FFFF00", edge_type=3),))
        renderer = PygameCaptionRenderer([cue], 320, 180, background_transparency=1.0)

        for at in (0.5, 2.0):
            with self.subTest(at=at):
                png_pixels = pygame.image.tobytes(
                    pygame.image.load(io.BytesIO(renderer.frame(at))), "RGBA"
                )
                self.assertEqual(renderer.frame_rgba(at), png_pixels)

    def test_frame_rgba_reuses_cache_when_active_cues_do_not_change(self) -> None:
        cue = Cue(0, 1, "Cache", runs=(CaptionRun("Cache", edge_type=3),))
        renderer = PygameCaptionRenderer([cue], 320, 180, background_transparency=1.0)

        with patch.object(
            renderer, "_prepare_cue", wraps=renderer._prepare_cue
        ) as prepare:
            first = renderer.frame_rgba(0.1)
            second = renderer.frame_rgba(0.5)
            empty_a = renderer.frame_rgba(1.5)
            empty_b = renderer.frame_rgba(2.5)

        self.assertEqual(prepare.call_count, 1)
        self.assertIs(first, second)
        self.assertIs(empty_a, empty_b)

    def test_bold_flag_uses_native_roboto_bold_and_thickens_glyphs(self) -> None:
        cue = Cue(0, 1, "Texto em negrito")
        regular = PygameCaptionRenderer([cue], 320, 180, background_transparency=1.0)
        bold = PygameCaptionRenderer(
            [cue], 320, 180, background_transparency=1.0, bold=True,
        )

        font, style, _ = bold._font_style(CaptionRun("Texto em negrito"))
        self.assertEqual(Path(str(font.path)).name, "Roboto-Bold.ttf")
        self.assertEqual(style, 0)

        regular_surface = pygame.image.load(io.BytesIO(regular.frame(0.5)))
        bold_surface = pygame.image.load(io.BytesIO(bold.frame(0.5)))
        regular_pixels = sum(
            1 for x in range(320) for y in range(180)
            if regular_surface.get_at((x, y)).a > 128
        )
        bold_pixels = sum(
            1 for x in range(320) for y in range(180)
            if bold_surface.get_at((x, y)).a > 128
        )
        self.assertGreater(bold_pixels, regular_pixels)

    def test_disabled_transition_matches_default_rendering_byte_for_byte(self) -> None:
        cue = Cue(0, 2, "Sem efeito")
        plain = PygameCaptionRenderer([cue], 320, 180)
        disabled = PygameCaptionRenderer(
            [cue], 320, 180, transition=CaptionTransition(fade=False, move_x=0, move_y=0),
        )
        self.assertEqual(plain.frame_rgba(0.05), disabled.frame_rgba(0.05))
        self.assertEqual(plain.frame_rgba(1.95), disabled.frame_rgba(1.95))

    def test_transition_fade_and_diagonal_movement_animate_enter_and_exit(self) -> None:
        cue = Cue(0, 2, "Transição")
        trans = CaptionTransition(fade=True, move_x=40, move_y=-30, duration=0.4)
        renderer = PygameCaptionRenderer(
            [cue], 640, 360, background_transparency=1.0, transition=trans,
        )

        enter_surface = pygame.image.load(io.BytesIO(renderer.frame(0.05)))
        middle_surface = pygame.image.load(io.BytesIO(renderer.frame(1.0)))
        exit_surface = pygame.image.load(io.BytesIO(renderer.frame(1.92)))

        def stats(surf: pygame.Surface) -> tuple[int, float, float]:
            xs: list[int] = []
            ys: list[int] = []
            max_alpha = 0
            for y in range(360):
                for x in range(640):
                    a = surf.get_at((x, y)).a
                    if a > 0:
                        max_alpha = max(max_alpha, a)
                        xs.append(x)
                        ys.append(y)
            return max_alpha, sum(xs) / len(xs), sum(ys) / len(ys)

        a_enter, x_enter, y_enter = stats(enter_surface)
        a_mid, x_mid, y_mid = stats(middle_surface)
        a_exit, x_exit, y_exit = stats(exit_surface)

        self.assertLess(a_enter, a_mid)
        self.assertLess(a_exit, a_mid)
        # Enter up+right starts below-left of resting center and arrives at middle.
        self.assertLess(x_enter, x_mid)
        self.assertGreater(y_enter, y_mid)
        # Exit up+right leaves above-right of resting center.
        self.assertGreater(x_exit, x_mid)
        self.assertLess(y_exit, y_mid)

    def test_deduplicated_contiguous_fragments_have_no_interior_double_transition(self) -> None:
        fragments = [
            Cue(0.0, 0.25, "Contínua"),
            Cue(0.25, 1.50, "Contínua"),
            Cue(1.50, 1.75, "Contínua"),
        ]
        trans = CaptionTransition(fade=True, move_y=-30, duration=0.25)
        renderer = PygameCaptionRenderer(
            deduplicate_cues(fragments),
            320,
            180,
            background_transparency=1.0,
            transition=trans,
        )

        self.assertEqual(renderer.frame_rgba(0.25), renderer.frame_rgba(0.90))
        self.assertEqual(renderer.frame_rgba(1.50), renderer.frame_rgba(0.90))

    def test_overlap_modes_sequential_sync_and_overlap_render_distinctly(self) -> None:
        cues = [
            Cue(0.0, 2.0, "Primeira"),
            Cue(2.0, 4.0, "Segunda"),
        ]

        seq = PygameCaptionRenderer(
            cues, 320, 180, background_transparency=1.0,
            transition=CaptionTransition(
                fade=True, in_duration=0.4, out_duration=0.4, overlap_mode="sequential",
            ),
        )
        sync = PygameCaptionRenderer(
            cues, 320, 180, background_transparency=1.0,
            transition=CaptionTransition(
                fade=True, in_duration=0.4, out_duration=0.4, overlap_mode="sync",
            ),
        )
        overlap = PygameCaptionRenderer(
            cues, 320, 180, background_transparency=1.0,
            transition=CaptionTransition(
                fade=True, in_duration=0.4, out_duration=0.4, overlap_mode="overlap",
            ),
        )

        # At t=2.1: sequential only has cue 1 active; sync & overlap have both active.
        self.assertEqual(seq.active(2.1), (1,))
        self.assertEqual(sync.active(2.1), (0, 1))
        self.assertEqual(overlap.active(2.1), (0, 1))

        def min_y(renderer: PygameCaptionRenderer, at: float) -> int:
            surf = pygame.image.load(io.BytesIO(renderer.frame(at)))
            return min(y for y in range(180) for x in range(320) if surf.get_at((x, y)).a > 0)

        # Sync overlays cue 0 and cue 1 at the same resting bottom band (no line jump),
        # whereas overlap stacks cue 1 cleanly above cue 0 (much smaller min_y).
        steady_min_y = min_y(sync, 1.0)
        sync_min_y = min_y(sync, 2.1)
        overlap_min_y = min_y(overlap, 2.1)
        self.assertAlmostEqual(sync_min_y, steady_min_y, delta=2)
        self.assertLess(overlap_min_y, sync_min_y - 10)


if __name__ == "__main__":
    unittest.main()
