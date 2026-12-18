"""Directional arch, float32 blink transfer and the paired outline negative control."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orbital_motion import temporal_change
from verify_jaw_outline import lower_span

from finished_sections import FACE_PASSES, face_sections
from lateral_blink import lateral_handles, lateral_stations
from lid_junction import fit_lid_junction
from lower_relief import relief_routes, relief_shape
from medial_fan import medial_handles, medial_stations
from nasal_blink import nasal_handles
from orbital_balance import orbital_chart
from orbital_finish import orbital_controls
from surface_bands import surface_network
from temple_arch import arch_stations, preserve_blink
from upper_glide import glide_handles, glide_stations


class Arch(unittest.TestCase):
    def setUp(self):
        self.table = g = np.random.default_rng(515).permutation(140).reshape(14, 10)
        self.paths = []
        for line in [*g, *g.T]:
            self.paths.extend(zip(line, line[1:], line[2:]))
        self.prev = g[4:11, 2:6].ravel()
        self.seam = set(g[:7, 6])

    def stations(self, protected=()):
        return arch_stations(
            self.table[:, :7],
            self.prev,
            relief_routes(self.paths[::-1]),
            self.seam,
            protected,
        )

    def test_brow_keeps_old_orientation_and_excludes_the_canthus_pivot(self):
        g = self.table
        actual = self.stations([g[0, 2]])
        np.testing.assert_array_equal(actual[:28], self.prev)
        np.testing.assert_array_equal(actual[28:40], g[7:11, 6:9].ravel())
        np.testing.assert_array_equal(actual[40:52], g[3:0:-1, 2:6].ravel())
        np.testing.assert_array_equal(actual[52:], g[0, 3:6])
        with self.assertRaisesRegex(ValueError, "protected"):
            self.stations([g[7, 8]])
        self.prev = self.prev[::-1]
        with self.assertRaisesRegex(ValueError, "crossing"):
            self.stations()

    def test_no_jump_across_a_broken_brow(self):
        self.paths = [p for p in self.paths if p[1] != self.table[8, 7]]
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.stations()

    def test_upper_glide_leaves_a_complete_rail_between_support_and_contact(self):
        arch = self.stations()
        motion = np.zeros((55, 3))
        post = motion[:28].reshape(7, 4, 3)
        for i, count in enumerate([0, 0, 1, 1, 2, 3, 4]):
            post[i, :count, 2] = -1.5
        ids = glide_stations(arch, motion, self.seam, self.table[:, 1])
        self.assertEqual(len(set(arch[ids])), 21)
        self.assertFalse(np.isin(arch[ids], self.table[:, :2]).any())
        xyz = np.tile([47.0, -72.0, 1652.0], (55, 1))

        def lift(p):
            return 0.1 * (p[:, 2] - 1.65)

        rest, offsets, delta = orbital_controls(
            xyz, motion, ids, glide_handles(), [1, 1, 1], lift, upper=True
        )
        offsets[:, 2] += lift(rest)
        np.testing.assert_array_equal(offsets[11:], 0)
        np.testing.assert_array_equal(delta[11:], 0)
        closed = (rest + offsets).astype(np.float32).astype(float)
        self.assertTrue((closed[:11, 2] < rest[:11, 2]).all())
        self.assertLess(
            np.linalg.norm(closed * 1000 - xyz[ids] - motion[ids], axis=1).max(), 0.14
        )
        with self.assertRaisesRegex(ValueError, "protected"):
            glide_stations(arch, motion, self.seam, [arch[ids[-1]]])
        motion[[0, 8]] = motion[[8, 0]]
        with self.assertRaisesRegex(ValueError, "mask"):
            glide_stations(arch, motion, self.seam, [])

    def test_cancel_spatial_lift_without_animating_the_brow(self):
        old = np.array(
            [[0.043, -0.07, 1.65], [0.048, -0.061, 1.67]], np.float32
        ).astype(float)
        motion = np.array([[0.00017, -0.00005, -0.0039], [0, 0, 0]])
        expected = (old + motion).astype(np.float32).astype(float) - old

        def lift(p):
            return 0.006 * np.cos(p[:, 0] * 28) + 0.15 * (p[:, 2] - 1.65)

        offsets = motion.copy()
        offsets[:, 2] -= lift(old)
        new, residual, actual = preserve_blink(
            old,
            offsets,
            np.array([[0.13, -0.02, -0.1], [0.05, 0.06, -0.04]]),
            lift,
            relief_shape,
        )
        self.assertTrue((abs(lift(old) - lift(new)) > 1e-6).all())
        residual[:, 2] += lift(new)
        np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(
            (new + residual).astype(np.float32) - new, expected
        )

    def test_prefix_replay_never_adds_a_future_stage(self):
        self.assertEqual(face_sections(None, False), ((), ""))
        expected = (
            "jaw_envelope.py",
            "jaw_diagonal.py",
            "jaw_polish.py",
            "temple_arch.py",
            "lid_junction.py",
            "upper_glide.py",
            "chin_shoulder.py",
            "brow_flow.py",
            "medial_fan.py",
            "wing_turn.py",
            "upper_relay.py",
            "malar_weave.py",
            "chin_roll.py",
            "malar_crossing.py",
            "lateral_blink.py",
            "nasal_blink.py",
            "ribbon_finish.py",
            "mental_finish.py",
            "pinna_finish.py",
        )
        for i, stage in enumerate(FACE_PASSES, 1):
            files, calls = face_sections(stage, True)
            extra = ("brow_chart.py",) if i >= 8 else ()
            if i >= 12:
                extra += ("malar_chart.py",)
            if i >= 17:
                extra += (
                    "ribbon_charts.py",
                    "ribbon_grid.py",
                    "ribbon_profile.py",
                    "ribbon_fair.py",
                    "ribbon_surface.py",
                    "ribbon_cuts.py",
                    "ribbon_channels.py",
                )
            if i >= 18:
                extra += (
                    "mental_grid.py",
                    "mental_pressure.py",
                    "mental_surface.py",
                    "mental_light.py",
                )
            if i >= 19:
                extra += (
                    "pinna_form.py",
                    "pinna_cage.py",
                    "pinna_fair.py",
                    "pinna_channels.py",
                )
            if i >= 20:
                extra += ("pinna_seat.py", "pinna_depth.py")
            if i >= 21:
                extra += ("pinna_vault.py",)
            if i >= 22:
                extra += ("pinna_lobe.py",)
            if i >= 23:
                extra += ("pinna_caps.py",)
            if stage == "taper":
                extra += ("pinna_taper.py",)
            if stage in ("contour", "full"):
                extra += ("pinna_contour.py", "pinna_sweep.py", "pinna_bridge.py")
            if stage == "full":
                extra += ("oral_aperture.py",)
                self.assertLess(
                    calls.index("finish_pinna("), calls.index("finish_aperture(")
                )
            self.assertEqual(calls.count("finish_aperture("), int(stage == "full"))
            self.assertEqual(files, expected[:i] + extra)
            self.assertEqual(
                len(calls.splitlines()), min(i, len(expected)) + int(stage == "full")
            )
            self.assertEqual(calls.count("finish_lower_blink("), min(2, max(0, i - 14)))
            self.assertEqual("nasal=True" in calls, i >= 16)
            self.assertEqual("finish_ribbons(" in calls, i >= 17)
            self.assertEqual("finish_mentum(" in calls, i >= 18)
            self.assertEqual(calls.count("finish_pinna("), int(i >= 19))
            self.assertEqual(
                "volume=(pinna_seat, pinna_shell, pinna_depth, pinna_attachment)"
                in calls,
                i >= 20,
            )
            self.assertEqual(
                'attachments=report["ear_root_fit"]' in calls,
                i >= 20,
            )
            self.assertEqual("vault=pinna_vault" in calls, i >= 21)
            self.assertEqual("pinna_lobe_fit(pinna_fair)" in calls, i >= 22)
            self.assertEqual("caps=pinna_caps" in calls, i >= 23)
            self.assertEqual("taper=pinna_taper" in calls, stage == "taper")
            self.assertEqual(
                "contour=(pinna_contour, pinna_sweep, pinna_bridge, pinna_bridge_uv)"
                in calls,
                stage in ("contour", "full"),
            )
            if i >= 19:
                self.assertLess(
                    calls.index("finish_mentum("), calls.index("finish_pinna(")
                )
            self.assertEqual("finish_malar_crossing(" in calls, i >= 14)
            self.assertEqual("finish_chin_roll(" in calls, i >= 13)
            self.assertEqual("finish_malar_weave(" in calls, i >= 12)
        for stage, fan in (("bad", True), ("full", False)):
            with self.assertRaises(ValueError):
                face_sections(stage, fan)


class LidJunction(unittest.TestCase):
    def setUp(self):
        x = np.random.default_rng(998).permutation(28 * 7).reshape(28, 7)
        grid = x[2:27, 2:5]
        self.ids = np.r_[grid[:9], grid[11:23]].ravel()
        self.extension = x[13:25, 5]
        self.prior = np.r_[grid[:23, 0], grid[:17, 1], grid[2:8, 2]]
        self.cells = np.stack(
            (x[:-1, :-1], x[:-1, 1:], x[1:, 1:], x[1:, :-1]), -1
        ).reshape(-1, 4)
        hard = set(x[:, 0]) | set(x[1, 2:4])
        self.paths = np.array(surface_network(self.cells.tolist(), hard)[0])
        self.banks = orbital_chart(
            grid[:8], relief_routes(self.paths), hard, x[:, :2], grid[9:11], self.prior
        )
        # A single diagonal at the outer landing gives the last control
        # two incident triangles, not one. It never becomes a flow line.
        cuts = self.cells.copy()
        cuts[1 * 6 + 4] = np.roll(cuts[1 * 6 + 4], 1)
        self.skin = np.vstack((cuts[:, :3], cuts[:, [0, 2, 3]]))
        self.points = np.zeros((x.size, 3))
        self.points[x, 0] = np.arange(len(x))[:, None] * 2 - 70
        self.points[x, 2] = 1630 - np.arange(7) * 3
        self.motion = np.zeros_like(self.points)
        self.motion[grid[:23, 0], 2] = 1.4
        self.motion[grid[:17, 1], 2] = 0.9
        self.motion[grid[:14, 2], 2] = 0.35

    def solve(self):
        return fit_lid_junction(
            self.points,
            self.motion,
            self.skin,
            self.cells,
            self.paths,
            self.banks,
            self.prior,
        )

    def test_taper_keeps_live_and_stationary_endpoints_on_their_own_posts(self):
        change = self.solve()
        live = self.motion[self.ids, 2] > 0
        self.assertEqual(live.sum(), 48)
        np.testing.assert_array_equal(change[1].any(1), live)
        for side in (-1, 1):
            mirror = np.array([-side, 1, 1])
            base = self.points * mirror
            base[:, 0] += 0.005  # slight original asymmetry
            rest, shift, delta = orbital_controls(
                base, self.motion, self.ids, change, mirror, lambda p: 0.0
            )
            np.testing.assert_array_equal(delta.any(1), live)
            self.assertTrue((shift[live, 2] > 0).all())
            np.testing.assert_allclose(
                rest * 1000 - base[self.ids], change[0] * mirror, rtol=0, atol=0.00006
            )
            self.assertLess(np.linalg.norm(delta, axis=1).max(), 0.15)

    def test_refuse_reversed_bank_lost_contact_and_relocated_moving_post(self):
        self.points[:, 0] *= -1
        with self.assertRaisesRegex(ValueError, "orientation"):
            self.solve()
        self.points[:, 0] *= -1
        skin = self.skin
        self.skin = skin[~np.isin(skin, self.ids[-1]).any(1)]
        with self.assertRaisesRegex(ValueError, "contacts"):
            self.solve()
        self.skin = skin
        self.motion[self.ids[[0, -1]]] = self.motion[self.ids[[-1, 0]]]
        with self.assertRaisesRegex(ValueError, "mask"):
            self.solve()

    def test_smaller_peaks_cannot_hide_a_jump_between_stations(self):
        a = np.column_stack((np.linspace(3, 5, 65), np.full(65, 3.0)))
        b = a * 0.9
        result = temporal_change(a, b, 2)
        np.testing.assert_allclose(result["peak_rate"], [2, 1.8])
        b[32] = b[32, ::-1]  # same per-frame peak and norm; different lane
        with self.assertRaises(AssertionError):
            temporal_change(a, b, 2)

    def test_medial_posts_recover_only_the_last_eight_on_the_fourth_rail(self):
        follow = relief_routes(self.paths[::-1])
        ids = medial_stations(self.ids, follow, set(), self.extension[:4])
        np.testing.assert_array_equal(ids, np.r_[self.ids[27:], self.extension[4:]])
        for hard, locked in (({ids[-1]}, ()), (set(), [ids[-1]])):
            with self.assertRaisesRegex(ValueError, "Protected"):
                medial_stations(self.ids, follow, hard, locked)
        paths = self.paths[self.paths[:, 1] != self.extension[7]]
        with self.assertRaisesRegex(ValueError, "continuation"):
            medial_stations(self.ids, relief_routes(paths), set(), ())
        swapped = self.ids.copy()
        swapped[30:36] = np.roll(swapped[30:36], 3)
        with self.assertRaises(ValueError):
            medial_stations(swapped, follow, set(), ())

    def test_lateral_landing_requires_both_lines_and_the_original_shared_posts(self):
        grid = self.ids[:27].reshape(9, 3)
        weave = grid[1:7, 1:].ravel()
        follow = relief_routes(self.paths[::-1])
        actual = lateral_stations(self.ids, weave, follow, set(), self.extension)
        np.testing.assert_array_equal(actual, grid.ravel())
        with self.assertRaisesRegex(ValueError, "landing"):
            lateral_stations(self.ids, grid[2:8, 1:].ravel(), follow, set(), ())
        with self.assertRaisesRegex(ValueError, "Protected"):
            lateral_stations(self.ids, weave, follow, {grid[1, 1]}, ())
        for line in (grid[3], grid.T[2]):
            paths = [p for p in self.paths if set(p) != set(line[:3])]
            with self.assertRaisesRegex(ValueError, "continuation"):
                lateral_stations(self.ids, weave, relief_routes(paths), set(), ())

    def test_lateral_endpoints_preserve_asymmetry_and_three_levels_of_lift(self):
        ids = self.ids[:27]
        self.motion[ids, 2] = np.tile([4.2, 1.1, 0.22], 9)

        def lift(p):
            return 0.015 * p[:, 0] + 0.1 * (p[:, 2] - 1.63)

        for side in (-1, 1):
            xyz = self.points * [-side, 1, 1]
            xyz[ids, 1] += 0.002 * side
            blink = self.motion.copy()
            blink[ids, 2] += side * 0.005
            change = lateral_handles(xyz[ids], blink[ids], side)
            rest, offsets, delta = orbital_controls(
                xyz, blink, ids, change, [side, 1, 1], lift
            )
            offsets[:, 2] += lift(rest)
            end = (rest + offsets).astype(np.float32)
            actual = (end - rest) * 1000
            np.testing.assert_allclose(actual, blink[ids] + delta, rtol=0, atol=1e-10)
            np.testing.assert_allclose(
                delta, change[1] * [side, 1, 1], rtol=0, atol=0.000061
            )
            self.assertTrue((np.diff(actual[:, 2].reshape(9, 3), axis=1) < 0).all())
            with self.assertRaisesRegex(ValueError, "orientation"):
                lateral_handles(xyz[ids], blink[ids], -side)
            blink[ids[8], 2] = 0
            with self.assertRaisesRegex(ValueError, "falloff"):
                lateral_handles(xyz[ids], blink[ids], side)

    def test_nasal_bank_does_not_promote_the_float32_tail_or_reorder_posts(self):
        ids = self.ids[27:]
        step = 1000 * float(np.spacing(np.float32(1.63)))
        self.motion[ids[19], 2] = 2 * step
        live = np.linalg.norm(self.motion[ids], axis=1) > 0.001
        self.assertEqual(live.sum(), 21)
        for side in (-1, 1):
            xyz = self.points * [-side, 1, 1]
            blink = self.motion.copy()
            change = nasal_handles(xyz[ids], blink[ids], side)
            rest, shift, delta = orbital_controls(
                xyz, blink, ids, change, [side, 1, 1], lambda p: 0.0
            )
            np.testing.assert_array_equal(delta.any(1), live)
            np.testing.assert_array_equal(shift[~live] * 1000, blink[ids[~live]])
            np.testing.assert_allclose(
                rest * 1000 - xyz[ids], change[0] * [side, 1, 1], rtol=0, atol=0.000061
            )
            with self.assertRaisesRegex(ValueError, "orientation"):
                nasal_handles(xyz[ids[::-1]], blink[ids], side)
            blink[ids[19], 2] = 0.1
            with self.assertRaisesRegex(ValueError, "mask"):
                nasal_handles(xyz[ids], blink[ids], side)

    def test_medial_micro_motion_is_preserved_instead_of_introducing_new_keys(self):
        ids = medial_stations(self.ids, relief_routes(self.paths), set(), ())
        step = 1000 * float(np.spacing(np.float32(1.63)))
        self.motion[ids[26], 2] = 2 * step
        change = medial_handles(self.points[ids], self.motion[ids])
        for side in (-1, 1):
            mirror = np.array([-side, 1, 1])
            rest, shift, delta = orbital_controls(
                self.points * mirror, self.motion, ids, change, mirror, lambda p: 0.0
            )
            self.assertEqual(np.count_nonzero(delta.any(1)), 21)
            self.assertEqual(shift[26, 2] * 1000, 2 * step)
            np.testing.assert_array_equal(shift[36:], 0)
            speech = np.zeros_like(rest)
            speech[-6:, 2] = step / 1000
            initial = (self.points[ids] * mirror / 1000).astype(np.float32)
            for base in (initial, rest):
                np.testing.assert_array_equal(
                    (base + speech).astype(np.float32) - base, speech
                )
        with self.assertRaisesRegex(ValueError, "orientation"):
            medial_handles(self.points[ids[::-1]], self.motion[ids])
        self.motion[ids[-1], 2] = step
        with self.assertRaisesRegex(ValueError, "mask"):
            medial_handles(self.points[ids], self.motion[ids])


class Outline(unittest.TestCase):
    def setUp(self):
        self.off = np.zeros((80, 120, 3), np.uint8)
        self.off[6:62] = [231, 205, 200]
        self.off[28:36, 24:80] = 50
        self.on = self.off.copy()

    def test_count_only_actual_ink_inside_the_exterior_lower_edge(self):
        self.on[37, 45] = 0  # below a dark mouth: not a silhouette
        self.on[60:62, 45] = 0
        self.on[57, 48] = 0
        self.on[57, 49] = 250  # a highlight, not ink
        self.on[56, 20] = 0  # to the left of the continuous scan
        self.assertEqual(
            lower_span(self.on, self.off, 25, 85),
            {"pixels": 1, "depth": 5.0, "outer": 2},
        )

    def test_reject_clipped_or_missing_weight_bearing_columns(self):
        self.off[-1, 30] = 255
        with self.assertRaisesRegex(ValueError, "clipped"):
            lower_span(self.on, self.off, 25, 85)
        self.off[:, 30] = 0
        with self.assertRaisesRegex(ValueError, "Missing"):
            lower_span(self.on, self.off, 25, 85)


if __name__ == "__main__":
    unittest.main()
