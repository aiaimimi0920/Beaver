"""Both terminal rolls must turn with the returning sheet, not just the front lip."""

import copy
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pinna_cage import pinna_split, pinna_weave
from pinna_caps import pinna_caps
from pinna_caps_audit import (
    LOBE_HEIGHTS,
    LOBE_YAWS,
    arch,
    entry_angle,
    lobe_span,
    pad_exit,
    pad_gradient,
    pad_reveal,
    pad_turns,
    return_area,
    return_neighborhood,
    tilted_dips,
    underside_folds,
)
from pinna_channels import pinna_detail
from pinna_depth import pinna_depth
from pinna_fair import pinna_fair, pinna_pressure
from pinna_form import pinna_form
from pinna_lobe import pinna_lobe_fit
from pinna_lobe_audit import ANGLES, contour, turns
from pinna_seat import pinna_seat, pinna_shell
from pinna_seat_audit import rear_heel_turn
from pinna_vault import pinna_vault
from quad_flow_audit import check_cells
from sleeve_fit import fit_panel
from surface_bands import _surface_descent, _surface_links, surface_network
from test_pinna_finish import attachment


class Lobe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = attachment()
        root[1:9] = pinna_seat(root)
        layout, pressure = pinna_shell(
            pinna_form, pinna_pressure, pinna_depth, vault=pinna_vault
        )
        cage = pinna_weave(root, layout)
        cheek = (root[1:] + root[:-1]) * 0.5 + [1, -8, 0]
        anchor = np.tile([0.8, 0.2, -0.56], (len(root), 1))
        tools = (
            surface_network,
            pinna_split,
            fit_panel,
            _surface_links,
            _surface_descent,
            pressure,
        )

        def settle(*args):
            cls.vault = copy.deepcopy(pinna_fair(*args))

        cls.lobe = pinna_lobe_fit(settle)(cage, cheek, anchor, tools)

    def test_weld_and_diagonals_remain_exact_while_the_heel_rounds_off(self):
        a, b = self.vault, self.lobe
        np.testing.assert_array_equal(a.pos[a.line], b.pos[b.line])
        np.testing.assert_array_equal(a.tri, b.tri)
        self.assertEqual(check_cells(b.tri, a.quads), 0)
        self.assertEqual((a.pos != b.pos).any(1).sum(), 22)
        hem = np.r_[b.rim[3:, 0], b.rear[1:4, 0]]
        self.assertTrue((np.diff(b.pos[hem, 2]) > 0).all())
        self.assertLess(rear_heel_turn(b.pos[hem], 1), rear_heel_turn(a.pos[hem], 1))
        uv = pinna_detail(b)
        self.assertTrue((np.linalg.det(uv[:, 1:] - uv[:, :1]) > 0).all())

    def test_same_settled_chart_scales_about_its_actual_weld(self):
        moved = copy.deepcopy(self.vault)
        scale, offset = 1.15, [3, -11, 25]
        moved.pos = moved.pos * scale + offset
        pinna_lobe_fit(lambda *args: None)(moved, None, None, None)
        np.testing.assert_allclose(
            moved.pos, self.lobe.pos * scale + offset, atol=1e-10, rtol=0
        )

    def test_bad_patch_cannot_move_the_attachment(self):
        cage = copy.deepcopy(self.vault)
        cage.rear[0, 1] = cage.line[1]
        with self.assertRaisesRegex(ValueError, "attachment"):
            pinna_lobe_fit(lambda *args: None)(cage, None, None, None)
        np.testing.assert_array_equal(cage.pos, self.vault.pos)

    def test_caps_change_only_the_ends_and_retain_all_diagonals(self):
        old = self.lobe
        c = copy.deepcopy(old)
        stations, upper, lower = pinna_caps(c)
        self.assertEqual((len(upper), len(lower)), (30, 33))
        moved = np.flatnonzero((old.pos != c.pos).any(1))
        np.testing.assert_array_equal(moved, np.sort(np.r_[upper, lower]))
        np.testing.assert_array_equal(stations, [0, 1, 2, 14, 15, 16, 17])
        np.testing.assert_array_equal(
            np.intersect1d(moved, c.line), np.sort(c.line[stations])
        )
        np.testing.assert_array_equal(c.tri, old.tri)
        self.assertEqual(check_cells(c.tri, old.quads), 0)
        self.assertTrue((np.diff(c.pos[c.line, 2]) > 0).all())
        hem = np.r_[c.rim[3:, 0], c.rear[1:4, 0]]
        self.assertTrue((np.diff(c.pos[hem, 2]) > 0).all())
        self.assertLess(rear_heel_turn(c.pos[hem], 1), rear_heel_turn(old.pos[hem], 1))
        np.testing.assert_array_equal(c.pos[c.rear[3:9, 0]], old.pos[old.rear[3:9, 0]])
        # Only the four uninterrupted rows may extend out to station five.
        np.testing.assert_array_equal(lower[-6:-2], c.rim[1:5, 5])
        np.testing.assert_array_equal(lower[-2:], c.rear[:2, 1])
        np.testing.assert_array_equal(
            c.pos[c.rear[:2, 2:5]], old.pos[old.rear[:2, 2:5]]
        )
        fixed = np.r_[c.rim[[0, 5], 5], c.rim[:, 6:17].ravel()]
        np.testing.assert_array_equal(c.pos[fixed], old.pos[fixed])
        self.assertLess(c.pos[:, 2].max(), old.pos[:, 2].max())
        self.assertGreater(c.pos[:, 2].max() - c.pos[c.line[-1], 2], 3.5)
        for rail in (c.rim[3:5, -3:], c.rim[3:5, :4]):
            old_area = return_area(old.pos, old.tri, rail, 1)[0]
            self.assertGreater(return_area(c.pos, c.tri, rail, 1)[0], old_area)
        front = c.rim[2:4, :4]
        self.assertLess(
            return_area(c.pos, c.tri, front, 1)[1],
            return_area(old.pos, old.tri, front, 1)[1],
        )

    def test_underside_opens_without_pushing_the_fold_into_the_next_course(self):
        old = self.lobe
        new = copy.deepcopy(old)
        pinna_caps(new)
        rail = old.rim[3, 1:5]
        for view in ((90, 0), (48, -9)):
            before, after = [
                pad_reveal(c.pos[None], c.tri, rail, 1, view) for c in (old, new)
            ]
            self.assertTrue((after > before).all(), (view, before, after))
        strip = old.rim[3:5, :6]
        before, after = return_neighborhood(
            np.stack((old.pos, new.pos)), old.tri, strip
        )
        self.assertLess(after, before)
        rear = underside_folds(new.pos[None], new.tri, new.rear[:2])
        self.assertLess(rear.max(), 3)

    def test_caps_share_one_original_scale_and_a_common_camera_origin(self):
        c, moved = copy.deepcopy(self.lobe), copy.deepcopy(self.lobe)
        scale, origin = 1.22, [2.3, 6, -503]
        moved.pos = moved.pos * scale + origin
        pinna_caps(c)
        pinna_caps(moved)
        np.testing.assert_allclose(
            moved.pos, c.pos * scale + origin, atol=1e-10, rtol=0
        )
        anchor = c.pos[c.line[-1]]
        a = arch(c.pos, c.tri, 1, anchor)
        mirror = [-1, 1, 1]
        b = arch(c.pos * mirror, c.tri[:, ::-1], -1, anchor * mirror)
        np.testing.assert_allclose(a, b)
        # The same geometry shifted vertically must NOT be silently recentered.
        up = arch(c.pos + [0, 0, 1.2], c.tri, 1, anchor)
        np.testing.assert_allclose(up - a, 1.2)

    def test_pad_turn_in_one_pose_survives_mirroring_and_uneven_spacing(self):
        curves = np.tile([[0, 0, 0], [1, 1, 0], [3, 3, 0]], (2, 3, 1, 1)).astype(float)
        curves[1, 2, 2, 2] = 2
        peaks = pad_turns(curves, 1)
        self.assertAlmostEqual(peaks[0], 45)
        self.assertTrue(0 < peaks[1] < peaks[0])
        np.testing.assert_allclose(pad_turns(curves * [-1, 1, 1], -1), peaks)
        # A nonzero 3D step can still collapse in the side view.
        curves[0, 1, 1, 1] = 0
        with self.assertRaisesRegex(ValueError, "Non-advancing"):
            pad_turns(curves, 1)

    def test_profile_gradient_includes_the_adjacent_cheek_fan(self):
        # The pad itself is planar. An orthogonal neighbour contributes
        # equal area at the shared edge, changing both endpoint normals.
        points = np.array([[0, 0, 0], [0, 1, 0], [0, 0, 1], [1, 0, 0]], float)
        faces = np.array([[0, 1, 2], [1, 0, 3]])
        poses = np.stack((points, 2 * points + [7, 5, -12]))
        expected = np.sqrt(2 - np.sqrt(2)) * np.array([1.0, 0.5])
        np.testing.assert_allclose(pad_gradient(poses, faces, faces[:1]), expected)
        mirror = pad_gradient(poses * [-1, 1, 1], faces[:, ::-1], faces[:1, ::-1])
        np.testing.assert_allclose(mirror, expected)
        np.testing.assert_allclose(pad_gradient(poses, faces[:1], faces[:1]), 0)

    def test_return_can_hide_a_pinched_front_row_in_an_unchanged_profile(self):
        # The outermost edge swaps sheets at the middle station. Keep the
        # reference planes fixed; the candidate's own minimum is not a datum.
        levels = 100 + 60 * LOBE_HEIGHTS
        z = [100, 103, 113]
        pos = np.array([[x, y, h] for x, y in ((4, 0), (3, 1)) for h in z], float)
        tri = np.array([[0, 3, 1], [1, 3, 4], [1, 4, 2], [2, 4, 5]])
        az = np.radians(LOBE_YAWS)
        target = np.maximum(4 * np.cos(az), 3 * np.cos(az) + np.sin(az))
        pos[1, 0] = 2
        for side in (-1, 1):
            span = lobe_span(pos * [side, 1, 1], tri[:, ::side], side, levels, target)
            self.assertAlmostEqual(span["front_5pct_signed_mm"], -1)
            self.assertAlmostEqual(span["by_yaw_mae_mm"][-1], 0)
            self.assertGreater(span["front_mae_mm"], span["mean_mm"])
            self.assertGreater(span["mean_mm"], 0)

    def test_return_height_is_measured_below_the_rail_not_along_the_spoke(self):
        # The reverse is offset by half a station; sample its sloped edge
        # at the front station itself. The second pose hides more of it.
        p = np.array([[0, 0, 2], [0, 2, 2], [1, -1, 0], [1, 3, 1]], float)
        poses = np.stack((p, p))
        poses[1, 2:, 2] += 0.5
        faces = np.array([[0, 1, 2], [1, 3, 2]])
        result = pad_reveal(poses, faces, np.arange(2))
        np.testing.assert_allclose(result, [1.25, 0.75])

    def test_return_height_tracks_the_oblique_camera_on_both_ears(self):
        # Different depths on the front and back: looking only at world y
        # would miss the half-station offset in the oblique projection.
        a, b = np.radians([48, -9])
        u = np.array([np.cos(a), np.sin(a) * np.cos(b), -np.sin(a) * np.sin(b)])
        v = np.array([0, np.sin(b), np.cos(b)])
        chart = np.array([[0, 2, 0], [2, 2, 0], [-1, 0, 2], [3, 1, 2]], float)
        p = chart @ np.stack([u, v, np.cross(u, v)]) + [62, 18, 1473]
        faces = np.array([[0, 1, 2], [1, 3, 2]])
        for side in (-1, 1):
            poses = p[None] * [side, 1, 1]
            result = pad_reveal(poses, faces[:, ::side], np.arange(2), side, (48, -9))
            np.testing.assert_allclose(result, [1.75, 1.25])

    def test_exit_keeps_the_last_turn_of_each_course_and_each_pose(self):
        curves = np.zeros((2, 4, 6, 3))
        curves[..., 0] = np.arange(6)
        curves[1, 2, -1, 2] = 1
        for side in (-1, 1):
            test = curves * [side, 1, 1]
            result = pad_exit(test, side)
            np.testing.assert_allclose(result["spatial_deg"], [0, 0, 45, 0])
            self.assertGreater(result["oblique_deg"][2], 45)
            test[0, 0, -1] = test[0, 0, -2]
            with self.assertRaisesRegex(ValueError, "Reversing"):
                pad_exit(test, side)

    def test_underside_uses_the_exported_split_in_each_pose(self):
        strip = np.arange(6).reshape(2, 3)
        flat = np.array([[x, y, 0] for y in range(2) for x in range(3)], float)
        poses = np.stack((flat, flat))
        poses[1, 5, 2] = 1 / np.sqrt(2)
        # Alternating diagonals, interleaved triangles. One moved corner
        # folds only the second cell, by 45 degrees about edge (2, 4).
        faces = np.array([[0, 1, 4], [1, 2, 4], [0, 4, 3], [2, 5, 4]])
        turns = underside_folds(poses, faces, strip)
        np.testing.assert_allclose(turns, [[0, 0], [0, 45]])
        mirrored = underside_folds(poses * [-1, 1, 1], faces[:, ::-1], strip)
        np.testing.assert_allclose(mirrored, turns)
        with self.assertRaisesRegex(ValueError, "triangle pair"):
            underside_folds(poses, faces[:-1], strip)

    def test_return_detects_a_crease_carried_across_the_last_diagonal(self):
        # Both quads stay planar. Only their shared edge bends in pose two.
        strip = np.arange(6).reshape(2, 3)
        flat = np.array([[x, y, 0] for y in range(2) for x in range(3)], float)
        poses = np.stack((flat, flat))
        poses[1, [2, 5], 2] = 1
        faces = np.array([[0, 1, 4], [1, 2, 4], [0, 4, 3], [2, 5, 4]])
        for side in (-1, 1):
            p, f = poses * [side, 1, 1], faces[:, ::side]
            np.testing.assert_allclose(underside_folds(p, f, strip), 0, atol=2e-6)
            np.testing.assert_allclose(return_neighborhood(p, f, strip), [0, 45])

    def test_edge_switch_on_a_hidden_row_survives_pose_and_side_changes(self):
        # The tracked rail stays straight. Only the return rises at both
        # ends in the second pose. Looking along x exposes a 1 mm notch.
        points = np.array([[x, y, 0] for x in range(2) for y in range(3)], float)
        poses = np.stack((points, points))
        poses[1, [3, 5], 2] = 1
        rail = np.arange(3)
        faces = np.array([[0, 1, 4], [0, 4, 3], [1, 2, 4], [2, 5, 4]])
        views = ((90, 0), (45, 0))
        for side in (-1, 1):
            for sign in (-1, 1):
                p = poses * [side, 1, sign]
                dips = tilted_dips(p, faces, rail, side, sign, views)
                self.assertAlmostEqual(dips[0], 1)
                self.assertLess(dips[1], dips[0])
                flat = tilted_dips(p[:1], faces, rail, side, sign, views)
                np.testing.assert_allclose(flat, 0)

    def test_lower_entry_checks_depth_not_just_the_side_view(self):
        edge = np.array([[0, 0, 0], [1, -1, 1]], float)
        self.assertAlmostEqual(entry_angle(edge * 2 + [5, -12, 8], edge), 0)
        # Identical profile, but it no longer projects out of the cheek.
        flat = edge * [0, 1, 1]
        self.assertGreater(entry_angle(flat, edge), 35)
        with self.assertRaisesRegex(ValueError, "Non-rising"):
            entry_angle(edge[::-1], edge)

    def test_caps_reject_a_wrong_weld_or_reversed_root_before_writing(self):
        for reason in ("middle", "swapped", "short", "bank", "alias", "brace", "rim"):
            c = copy.deepcopy(self.lobe)
            if reason == "middle":
                c.rim[2, 3] = c.line[10]
            elif reason == "swapped":
                c.line[[1, 2]] = c.line[[2, 1]]
            elif reason == "bank":
                c.rear[1, 0] = c.line[10]
            elif reason == "alias":
                c.rear[2, 0] = c.rim[4, 1]
            elif reason == "brace":
                c.rear[1, 1] = c.core[6, 2]
            elif reason == "rim":
                c.rear[1, 1] = c.rear[4, 3]
            else:
                c.pos[c.line[-1], 2] = c.pos[c.line[-2], 2] + 0.2
            before = c.pos.copy()
            with self.subTest(reason), self.assertRaises(ValueError):
                pinna_caps(c)
            np.testing.assert_array_equal(c.pos, before)

    def test_cheek_can_hide_a_kink_on_the_free_edge_on_either_side(self):
        # A triangular lip projects in front of its neighbours, but not
        # beyond the straight bank of skin at the same height.
        points = np.array(
            [[0, 0, -2], [0, 1, 3.125], [0, 0, 16], [0, 2, -2], [0, 2, 16], [0, -1, 2]],
            float,
        )
        tri = np.array([[0, 1, 2], [3, 4, 5]])
        view = ANGLES.index(135)
        for side in (-1, 1):
            v = points * [side, 1, 1] + [side * 66, 4, 1475]
            pivot = [side * 66, 4, 1475]
            exposed = contour(v, tri[:1], pivot, side)
            covered = contour(v, tri, pivot, side)
            self.assertTrue((turns(exposed)[:, view] > 10).all())
            np.testing.assert_allclose(turns(covered), 0, atol=1e-10)
            np.testing.assert_allclose(covered[:, view], np.sqrt(2))
