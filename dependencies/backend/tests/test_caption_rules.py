from __future__ import annotations

import unittest

from src.caption_rules import (
    CaptionTransition, compute_transition_windows, deduplicate_cues,
    evaluate_transition, evaluate_transition_window, parse_hex_color,
    place_box, pixel_value, resolve_blur_radius, resolve_color,
    resolve_overlaps, settings_with_geometry, snap_direction, width_limit,
    with_opacity,
)
from src.models import CaptionGeometry, CaptionRun, Cue


class CaptionRulesTests(unittest.TestCase):
    def test_default_box_is_centered_near_bottom(self) -> None:
        placement = place_box(1920, 816, 400, 40, 48, 12, {})
        self.assertEqual((placement.x, placement.y), (760, 764))
        self.assertEqual(placement.max_width, 1728)
        self.assertEqual(placement.text_align, "center")

    def test_percent_line_and_position_anchors(self) -> None:
        placement = place_box(
            1000, 500, 200, 50, 60, 10,
            {"position": "20%,line-left", "line": "28%,center", "size": "41%"},
        )
        self.assertEqual((placement.x, placement.y), (200, 115))
        self.assertEqual(placement.max_width, 410)

        for value, expected_x in (
            ("20%,line-left", 200),
            ("50%,center", 400),
            ("80%,line-right", 600),
        ):
            with self.subTest(position=value):
                placement = place_box(
                    1000, 500, 200, 50, 60, 10, {"position": value}
                )
                self.assertEqual(placement.x, expected_x)

    def test_auto_position_uses_left_and_right_text_alignment(self) -> None:
        for position in (None, "auto"):
            for align, expected_x in (("left", 0), ("right", 800)):
                settings = {"align": align}
                if position is not None:
                    settings["position"] = position
                with self.subTest(position=position, align=align):
                    placement = place_box(
                        1000, 500, 200, 50, 60, 10, settings,
                    )
                    self.assertEqual(placement.x, expected_x)

    def test_negative_line_counts_from_bottom(self) -> None:
        placement = place_box(1000, 500, 200, 40, 50, 10, {"line": "-2"})
        self.assertEqual(placement.y, 400)

    def test_width_is_clamped_to_canvas(self) -> None:
        self.assertEqual(width_limit(1000, {"size": "120%"}), 1000)

    def test_json3_bottom_center_anchor_places_authored_coordinates(self) -> None:
        settings = settings_with_geometry({}, CaptionGeometry(
            anchor_point=7,
            horizontal_position=51,
            vertical_position=100,
            justification=2,
        ))
        placement = place_box(1000, 500, 200, 50, 60, 10, settings)

        self.assertEqual((placement.x, placement.y), (410, 440))
        self.assertEqual(placement.text_align, "center")

    def test_snap_direction_classifies_auto_negative_and_percent_lines(self) -> None:
        self.assertTrue(snap_direction({}))
        self.assertTrue(snap_direction({"line": "auto"}))
        self.assertTrue(snap_direction({"line": "-1"}))
        self.assertFalse(snap_direction({"line": "3"}))
        self.assertIsNone(snap_direction({"line": "28%"}))

    def test_resolve_overlaps_leaves_distinct_positions_untouched(self) -> None:
        boxes = [(0, 100, 50, 20), (100, 100, 50, 20)]
        resolved = resolve_overlaps(boxes, [20, 20], [True, True], 1000)
        self.assertEqual(resolved, [100, 100])

    def test_resolve_overlaps_stacks_upward(self) -> None:
        boxes = [(0, 100, 50, 20), (0, 100, 50, 20)]
        resolved = resolve_overlaps(boxes, [20, 20], [True, True], 1000)
        self.assertEqual(resolved, [100, 80])

    def test_resolve_overlaps_stacks_downward(self) -> None:
        boxes = [(0, 100, 50, 20), (0, 100, 50, 20)]
        resolved = resolve_overlaps(boxes, [20, 20], [False, False], 1000)
        self.assertEqual(resolved, [100, 120])

    def test_resolve_overlaps_hides_the_cue_when_neither_direction_fits(self) -> None:
        boxes = [(0, 10, 50, 20), (0, 10, 50, 20)]
        resolved = resolve_overlaps(boxes, [20, 20], [True, True], 30)
        self.assertEqual(resolved, [10, None])

    def test_resolve_overlaps_leaves_percent_line_cues_untouched_but_blocking(self) -> None:
        boxes = [(0, 100, 50, 20), (0, 100, 50, 20)]
        resolved = resolve_overlaps(boxes, [20, 20], [None, True], 1000)
        self.assertEqual(resolved, [100, 80])

    def test_resolve_overlaps_steps_by_first_line_height_not_full_box_height(self) -> None:
        # Chromium steps by the height of the cue's *first* line, not the full
        # (possibly multi-line) box height carried in `boxes`. Two 55px boxes
        # with a 10px first line stop at y=40; stepping by the full 55px would
        # have stopped at y=45 instead.
        boxes = [(0, 100, 50, 55), (0, 100, 50, 55)]
        resolved = resolve_overlaps(boxes, [10, 10], [True, True], 1000)
        self.assertEqual(resolved, [100, 40])

    def test_resolve_overlaps_ignores_a_zero_step_box_entirely(self) -> None:
        # Chromium: "if step is zero... the cue is ignored" — an empty,
        # out-of-bounds box must be left exactly where it is, not hidden.
        boxes = [(0, -5, 10, 0)]
        resolved = resolve_overlaps(boxes, [0], [True], 100)
        self.assertEqual(resolved, [-5])

    def test_resolve_color_parses_hex_rgb_rgba_and_falls_back(self) -> None:
        self.assertEqual(resolve_color("#EB221D", (0, 0, 0, 0)), (235, 34, 29, 255))
        self.assertEqual(resolve_color("rgb(1,2,3)", (0, 0, 0, 0)), (1, 2, 3, 0))
        self.assertEqual(
            resolve_color("rgba(1,2,3,0.5)", (0, 0, 0, 0)), (1, 2, 3, 128)
        )
        self.assertEqual(resolve_color(None, (9, 9, 9, 9)), (9, 9, 9, 9))
        self.assertEqual(resolve_color("not-a-color", (9, 9, 9, 9)), (9, 9, 9, 9))

    def test_with_opacity_scales_only_alpha(self) -> None:
        self.assertEqual(with_opacity((10, 20, 30, 200), 0.5), (10, 20, 30, 100))

    def test_pixel_value_parses_px_and_falls_back(self) -> None:
        self.assertEqual(pixel_value("12.5px", 0), 12)
        self.assertEqual(pixel_value(None, 7), 7)
        self.assertEqual(pixel_value("abc", 7), 7)

    def test_resolve_blur_radius_is_zero_for_non_positive_input(self) -> None:
        self.assertEqual(resolve_blur_radius(0), 0)
        self.assertEqual(resolve_blur_radius(2.0), 2)
        self.assertEqual(resolve_blur_radius(0.3), 1)

    def test_parse_hex_color_normalizes_and_rejects_invalid(self) -> None:
        self.assertEqual(parse_hex_color("ffea00"), "#FFEA00")
        self.assertEqual(parse_hex_color(" #00e5ff "), "#00E5FF")
        for invalid in ("", "#FFF", "#12345G", "yellow", "#1234567"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    parse_hex_color(invalid)

    def test_deduplicate_cues_collapses_repeated_lines_and_blocks(self) -> None:
        repeated = Cue(
            0, 1, "\u200b Linha A \u200b\n\u200b Linha A \u200b",
            runs=(CaptionRun("\u200b Linha A \u200b\n\u200b Linha A \u200b"),),
        )
        block_repeated = Cue(
            1, 2, "Primeira\nSegunda\nPrimeira\nSegunda",
            runs=(CaptionRun("Primeira\nSegunda\nPrimeira\nSegunda"),),
        )
        blank_then_text = Cue(
            2, 3, "\nLinha unica",
            runs=(CaptionRun("\nLinha unica"),),
        )

        result = deduplicate_cues([repeated, block_repeated, blank_then_text])

        self.assertEqual(result[0].text, "\u200b Linha A \u200b")
        self.assertEqual([r.text for r in result[0].runs], ["\u200b Linha A \u200b"])
        self.assertEqual(result[1].text, "Primeira\nSegunda")
        self.assertEqual(result[2].text, "\nLinha unica")

    def test_deduplicate_cues_drops_identical_simultaneous_but_keeps_distinct_styles(self) -> None:
        base = Cue(0, 2, "Oi", runs=(CaptionRun("Oi", color="#FFFFFF", edge_type=4),))
        identical = Cue(0.2, 1.5, "Oi", runs=(CaptionRun("Oi", color="#FFFFFF", edge_type=4),))
        distinct_edge = Cue(0, 2, "Oi", runs=(CaptionRun("Oi", color="#FFFFFF", edge_type=3),))
        later_repeat = Cue(2.5, 4, "Oi", runs=(CaptionRun("Oi", color="#FFFFFF", edge_type=4),))

        result = deduplicate_cues([base, identical, distinct_edge, later_repeat])

        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], base)
        self.assertEqual(result[1], distinct_edge)
        self.assertEqual(result[2], later_repeat)

    def test_deduplicate_cues_merges_contiguous_and_overlapping_identical_cues(self) -> None:
        # Exact flattened .ytt stepped pattern (blank leading step + contiguous short steps + hold)
        stepped = [
            Cue(4.989, 5.222, "\nÀs vezes", runs=(CaptionRun("\nÀs vezes"),)),
            Cue(5.222, 5.289, "Às vezes", runs=(CaptionRun("Às vezes"),)),
            Cue(5.289, 5.356, "Às vezes", runs=(CaptionRun("Às vezes"),)),
            Cue(5.356, 6.991, "Às vezes", runs=(CaptionRun("Às vezes"),)),
            Cue(6.991, 7.057, "Às vezes", runs=(CaptionRun("Às vezes"),)),
        ]
        # Partially overlapping cues + word-timed runs followed by identical-style flush cue
        overlapping = [
            Cue(10.0, 12.0, "Olá mundo", runs=(CaptionRun("Olá "), CaptionRun("mundo"))),
            Cue(10.1, 12.2, "Olá mundo", runs=(CaptionRun("Olá mundo"),)),
        ]
        # Identical text separated by a real pause stays separate; distinct opacity stays separate
        separate_pause = [
            Cue(15.0, 16.0, "Repetida", runs=(CaptionRun("Repetida"),)),
            Cue(16.5, 17.5, "Repetida", runs=(CaptionRun("Repetida"),)),
        ]
        authored_fade = [
            Cue(20.0, 20.5, "Fade", runs=(CaptionRun("Fade", opacity=0.4),)),
            Cue(20.5, 21.0, "Fade", runs=(CaptionRun("Fade", opacity=1.0),)),
        ]

        merged = deduplicate_cues([*stepped, *overlapping, *separate_pause, *authored_fade])

        self.assertEqual(len(merged), 6)
        self.assertAlmostEqual(merged[0].start, 4.989)
        self.assertAlmostEqual(merged[0].end, 7.057)
        self.assertEqual(merged[0].text, "Às vezes")
        self.assertAlmostEqual(merged[1].start, 10.0)
        self.assertAlmostEqual(merged[1].end, 12.2)
        self.assertEqual([(c.start, c.end) for c in merged[2:4]], [(15.0, 16.0), (16.5, 17.5)])
        self.assertEqual([(c.start, c.end) for c in merged[4:6]], [(20.0, 20.5), (20.5, 21.0)])

    def test_caption_transition_validates_pixel_offsets_and_duration(self) -> None:
        self.assertFalse(CaptionTransition().enabled)
        self.assertFalse(
            CaptionTransition(fade=True, in_duration=0.0, out_duration=0.0).enabled
        )
        self.assertTrue(CaptionTransition(move_x=-40).enabled)
        self.assertTrue(CaptionTransition(move_y=25).enabled)
        self.assertTrue(
            CaptionTransition(fade=True, in_duration=0.3, out_duration=0.0).enabled
        )
        for bad_kwargs in (
            {"move_x": 2001},
            {"move_y": -2001},
            {"move_x": 1.5},
            {"move_y": True},
            {"duration": 0.01},
            {"duration": 3.0},
            {"in_duration": -0.1},
            {"out_duration": 2.5},
            {"in_duration": True},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    CaptionTransition(**bad_kwargs)

    def test_evaluate_transition_enter_middle_exit_and_short_cues(self) -> None:
        self.assertEqual(
            evaluate_transition(0.0, 2.0, 0.05, None),
            (1.0, 0, 0),
        )
        self.assertEqual(
            evaluate_transition(0.0, 2.0, 0.05, CaptionTransition()),
            (1.0, 0, 0),
        )

        trans = CaptionTransition(fade=True, move_x=40, move_y=-30, duration=0.4)
        # Enter: glides toward (0, 0) from (-40, +30)
        alpha_start, dx_start, dy_start = evaluate_transition(0.0, 2.0, 0.0, trans)
        self.assertEqual((alpha_start, dx_start, dy_start), (0.0, -40, 30))

        alpha_enter, dx_enter, dy_enter = evaluate_transition(0.0, 2.0, 0.1, trans)
        self.assertGreater(alpha_enter, 0.0)
        self.assertLess(alpha_enter, 1.0)
        self.assertLess(dx_enter, 0)
        self.assertGreater(dy_enter, 0)

        # Middle: steady
        self.assertEqual(
            evaluate_transition(0.0, 2.0, 1.0, trans),
            (1.0, 0, 0),
        )

        # Exit: moves right (+dx) and up (-dy) while fading out
        alpha_exit, dx_exit, dy_exit = evaluate_transition(0.0, 2.0, 1.85, trans)
        self.assertGreater(alpha_exit, 0.0)
        self.assertLess(alpha_exit, 1.0)
        self.assertGreater(dx_exit, 0)
        self.assertLess(dy_exit, 0)

        # Short cue (0.2s) clamps effective duration to half (0.1s), full opacity at midpoint.
        self.assertEqual(
            evaluate_transition(0.0, 0.2, 0.1, trans),
            (1.0, 0, 0),
        )

    def test_asymmetric_and_single_sided_in_out_durations(self) -> None:
        asym = CaptionTransition(
            fade=True, move_y=-40, in_duration=0.4, out_duration=0.1,
        )
        # Still fading in at 0.2s (< 0.4s)
        alpha_in, _, dy_in = evaluate_transition(0.0, 2.0, 0.2, asym)
        self.assertLess(alpha_in, 1.0)
        self.assertGreater(dy_in, 0)
        # Steady until 1.9s because out_duration is only 0.1s
        self.assertEqual(evaluate_transition(0.0, 2.0, 1.85, asym), (1.0, 0, 0))
        # Fading out at 1.95s
        alpha_out, _, dy_out = evaluate_transition(0.0, 2.0, 1.95, asym)
        self.assertLess(alpha_out, 1.0)
        self.assertLess(dy_out, 0)

        # Single-sided: fade in only, out_duration=0.0 cuts cleanly without exit animation
        in_only = CaptionTransition(fade=True, in_duration=0.3, out_duration=0.0)
        self.assertLess(evaluate_transition(0.0, 2.0, 0.1, in_only)[0], 1.0)
        self.assertEqual(evaluate_transition(0.0, 2.0, 1.99, in_only), (1.0, 0, 0))

        # Short cue (0.5s) with in=0.8, out=0.2 scales proportionally to in=0.4, out=0.1
        ratio = CaptionTransition(fade=True, in_duration=0.8, out_duration=0.2)
        self.assertLess(evaluate_transition(0.0, 0.5, 0.35, ratio)[0], 1.0)
        self.assertEqual(evaluate_transition(0.0, 0.5, 0.4, ratio), (1.0, 0, 0))
        self.assertLess(evaluate_transition(0.0, 0.5, 0.45, ratio)[0], 1.0)

    def test_overlap_modes_windows_for_contiguous_gapped_and_paused_cues(self) -> None:
        with self.assertRaises(ValueError):
            CaptionTransition(fade=True, overlap_mode="invalid")

        contiguous = [Cue(0.0, 2.0, "A"), Cue(2.0, 4.0, "B")]
        seq = compute_transition_windows(
            contiguous, CaptionTransition(fade=True, duration=0.4, overlap_mode="sequential"),
        )
        self.assertAlmostEqual(seq[0].exit_start, 1.6)
        self.assertAlmostEqual(seq[0].render_end, 2.0)
        self.assertFalse(seq[0].suppress_exit_stacking)

        sync_w = compute_transition_windows(
            contiguous, CaptionTransition(fade=True, duration=0.4, overlap_mode="sync"),
        )
        # Cue A stays full until B.start (2.0), then exits across [2.0, 2.4) at resting spot.
        self.assertAlmostEqual(sync_w[0].exit_start, 2.0)
        self.assertAlmostEqual(sync_w[0].render_end, 2.4)
        self.assertTrue(sync_w[0].suppress_exit_stacking)
        self.assertEqual(
            evaluate_transition_window(1.9, sync_w[0], CaptionTransition(fade=True, duration=0.4)),
            (1.0, 0, 0),
        )
        alpha_a, _, _ = evaluate_transition_window(
            2.1, sync_w[0], CaptionTransition(fade=True, duration=0.4, overlap_mode="sync"),
        )
        alpha_b, _, _ = evaluate_transition_window(
            2.1, sync_w[1], CaptionTransition(fade=True, duration=0.4, overlap_mode="sync"),
        )
        self.assertGreater(alpha_a, 0.0)
        self.assertLess(alpha_a, 1.0)
        self.assertGreater(alpha_b, 0.0)
        self.assertLess(alpha_b, 1.0)

        overlap_w = compute_transition_windows(
            contiguous, CaptionTransition(fade=True, duration=0.4, overlap_mode="overlap"),
        )
        self.assertAlmostEqual(overlap_w[0].exit_start, 2.0)
        self.assertAlmostEqual(overlap_w[0].render_end, 2.4)
        self.assertFalse(overlap_w[0].suppress_exit_stacking)

        # Cue A with small gap (2.0->2.1) still syncs exit at B.start=2.1; long pause (5.0) falls back to sequential.
        gapped = [Cue(0.0, 2.0, "A"), Cue(2.1, 4.0, "B"), Cue(7.0, 9.0, "C")]
        gapped_sync = compute_transition_windows(
            gapped, CaptionTransition(fade=True, duration=0.4, overlap_mode="sync"),
        )
        self.assertAlmostEqual(gapped_sync[0].exit_start, 2.1)
        self.assertAlmostEqual(gapped_sync[0].render_end, 2.5)
        self.assertTrue(gapped_sync[0].suppress_exit_stacking)
        self.assertAlmostEqual(gapped_sync[1].exit_start, 3.6)
        self.assertAlmostEqual(gapped_sync[1].render_end, 4.0)
        self.assertFalse(gapped_sync[1].suppress_exit_stacking)


if __name__ == "__main__":
    unittest.main()
