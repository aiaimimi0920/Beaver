"""Synthetic pinna regression tests; no character file or reference required."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pinna_audit import end_profile, extent, helix_courses, weld_floor
from quad_flow_audit import check_cells
from verify_pinna_light import check_sweep, interior, seam_colors

from pinna_cage import pinna_root, pinna_split, pinna_weave
from pinna_channels import pinna_detail, pinna_light
from pinna_depth import pinna_depth
from pinna_fair import pinna_fair, pinna_pressure
from pinna_form import pinna_form
from pinna_seat import pinna_attachment, pinna_seat, pinna_shell
from pinna_vault import pinna_vault
from sleeve_fit import fit_panel
from surface_bands import _surface_descent, _surface_links, surface_network


def attachment():
    z = np.r_[
        0,
        np.linspace(6, 16, 6),
        np.linspace(19, 25, 3),
        np.linspace(30, 50, 5),
        54,
        58,
        63,
    ]
    t = z / z[-1]
    return np.column_stack(
        (
            64 + 27 * (1 - (1 - t) ** 1.55),
            6 + 1.4 * np.sin(t * np.pi) - 1.4 * t,
            z + 1500,
        )
    )


class Pinna(unittest.TestCase):
    def setUp(self):
        self.root = attachment()
        self.c = pinna_weave(self.root, pinna_form)
        self.c.tri = pinna_split(self.c.pos, self.c.quads)
        chain = self.c.line
        self.cheek = np.column_stack(
            (chain[:-1], chain[1:], len(self.c.pos) + np.arange(17))
        )

    def test_scale_and_mirror_preserve_the_entire_oriented_attachment(self):
        c = self.c
        moved = pinna_weave(self.root * 1.23 + [4, -6, 9], pinna_form)
        np.testing.assert_allclose(moved.pos, c.pos * 1.23 + [4, -6, 9], atol=1e-10)
        np.testing.assert_array_equal(moved.line, c.line)
        for side, tag in ((1, 48), (-1, 47)):
            rng = np.random.default_rng(tag)
            idx = rng.permutation(len(c.pos) + 17)
            faces = idx[np.vstack((c.tri, self.cheek))][:, ::side]
            tags = np.r_[tag + np.repeat(c.zones, 2), np.ones(17, int)]
            order = rng.permutation(len(tags))
            root, pool, slots = pinna_root(faces[order], tags[order], tag)
            np.testing.assert_array_equal(root, idx[c.line])
            np.testing.assert_array_equal(pool, np.setdiff1d(idx[: len(c.pos)], root))
            self.assertEqual(
                check_cells(faces[order[slots]], idx[c.quads][:, ::side]), 0
            )
            broken = faces.copy()
            k = np.flatnonzero(
                (faces[: len(c.tri)] == root[0]).any(1)
                & (faces[: len(c.tri)] == root[1]).any(1)
            )[0]
            broken[k] = broken[k, ::-1]
            with self.assertRaises(ValueError):
                pinna_root(broken, tags, tag)

    def test_reject_a_folded_root_and_a_collapsed_sector(self):
        self.root[2, 2] = self.root[1, 2]
        with self.assertRaisesRegex(ValueError, "Non-monotone"):
            pinna_form(self.root)
        c = self.c
        a, b = c.quads[0, :2]
        c.pos[a] = c.pos[b]
        with self.assertRaisesRegex(ValueError, "Collapsed"):
            pinna_split(c.pos, c.quads)

    def test_return_is_shared_and_the_back_is_vaulted_behind_the_bowl(self):
        front, rails, rear = pinna_form(self.root)
        for panel, edge in ((front, rails[0]), (rear, rails[-1])):
            arc = np.r_[panel[0], panel[1:, -1], panel[-1, -2::-1]]
            np.testing.assert_allclose(arc, edge, atol=1e-10, rtol=0)
        # A constant offset can match the side view but produces a flat,
        # blade-like return when viewed over the shoulder.
        outward = np.array([1, -1, 0]) / np.sqrt(2)
        self.assertGreater(((front - rear) @ outward).min(), 1)
        section = rear[5:10] @ outward
        chord = section[:, [0, -1]].mean(axis=1)
        self.assertTrue((chord - section[:, 2:4].mean(axis=1) > 1).all())

    def test_lower_seat_preserves_the_shoulder_and_scales_about_the_weld(self):
        fixed = self.root.copy()
        samples = pinna_seat(self.root)
        np.testing.assert_array_equal(self.root, fixed)
        np.testing.assert_allclose(
            pinna_seat(self.root * 1.15 + [3, -1, 25]), samples * 1.15 + [3, -1, 25]
        )
        self.assertEqual(samples.shape, (8, 3))
        self.assertTrue((samples[:, 1] < fixed[1:9, 1]).all())
        self.root[1:9] = samples
        layout, _ = pinna_shell(pinna_form, pinna_pressure, pinna_depth)
        cage = pinna_weave(self.root, layout)
        np.testing.assert_array_equal(cage.pos[cage.line], self.root)
        np.testing.assert_array_equal(cage.quads, self.c.quads)
        self.assertTrue((np.diff(self.root[:, 2]) > 0).all())
        with self.assertRaisesRegex(ValueError, "attachment"):
            pinna_seat(self.root[:-1])

    def test_weld_registry_predicts_eight_new_targets_and_rejects_stale_inputs(self):
        shift = [0, 0, 0.021]
        reports = []
        for side in (1, -1):
            author = self.root * [side, 1, 1] / 1000 + shift
            reports.append(
                {
                    "name": f"Ear hollow pinna {side}",
                    "root_vertices": 16,
                    "root_positions": author[1:-1].tolist(),
                    "lower_bridge_root_position": author[0].tolist(),
                }
            )
        for side in (-1, 1):
            roots = self.root * [side, 1, 1] / 1000
            goal, entry, updated = pinna_attachment(roots, side, reports, pinna_seat)
            self.assertEqual(goal.dtype, np.float32)
            np.testing.assert_array_equal(updated[:8], goal + shift)
            self.assertEqual(updated[8:], entry["root_positions"][8:])
            self.assertTrue(np.all(np.linalg.norm(goal - roots[1:9], axis=1) > 0))
            for bad in (roots[::-1], roots + [0, 0, 0.000003]):
                with self.assertRaisesRegex(ValueError, "registration"):
                    pinna_attachment(bad, side, reports, pinna_seat)
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                pinna_attachment(roots, side, [entry, entry], pinna_seat)

    def test_depth_fit_uses_the_same_rails_without_folding_the_return(self):
        layout, pressure = pinna_shell(pinna_form, pinna_pressure, pinna_depth)
        self.root[1:9] = pinna_seat(self.root)
        self.check_fit(pinna_weave(self.root, layout), pressure)

    def test_fairing_keeps_the_cage_and_texture_banks_separate(self):
        self.check_fit(self.c, pinna_pressure)

    def test_signed_back_fit_with_reselected_diagonals_and_fixed_welds(self):
        layout, pressure = pinna_shell(
            pinna_form, pinna_pressure, pinna_depth, vault=pinna_vault
        )
        self.root[1:9] = pinna_seat(self.root)
        self.check_fit(pinna_weave(self.root, layout), pressure)

    def check_fit(self, c, pressure):
        def checked(objective, shape, iterations):
            rng = np.random.default_rng(411)
            x = rng.normal(size=shape) * 0.015
            direction = rng.normal(size=shape)
            step = 1e-6 * direction
            actual = (objective(x + step)[0] - objective(x - step)[0]) / 2e-6
            expected = np.sum(objective(x)[1] * direction)
            np.testing.assert_allclose(actual, expected, rtol=3e-5, atol=3e-5)
            return _surface_descent(objective, shape, iterations)

        cheek = (self.root[1:] + self.root[:-1]) * 0.5 + [1, -8, 0]
        pinna_fair(
            c,
            cheek,
            np.tile([0.8, 0.2, -0.56], (len(self.root), 1)),
            (
                surface_network,
                pinna_split,
                fit_panel,
                _surface_links,
                checked,
                pressure,
            ),
        )
        np.testing.assert_array_equal(c.pos[c.line], self.root)
        self.assertEqual(check_cells(c.tri, c.quads), 0)
        # The return of the lobe leaves the weld along a triangle diagonal,
        # not a new quad course through the middle of a cell.
        pair = [c.rim[3, 0], c.rim[4, 1]]
        self.assertEqual((np.isin(c.tri, pair).sum(1) == 2).sum(), 2)
        (cell,) = c.quads[np.isin(c.quads, pair).sum(1) == 2]
        self.assertEqual(abs(np.diff(np.flatnonzero(np.isin(cell, pair)))[0]), 2)
        uv = pinna_detail(c)
        self.assertGreater(uv[: 2 * c.front, :, 1].min(), uv[2 * c.front :, :, 1].max())
        self.assertTrue((np.linalg.det(uv[:, 1:] - uv[:, :1]) > 0).all())
        for part in [slice(None, 2 * c.front), slice(2 * c.front, None)]:
            lookup = np.zeros((len(c.pos), 2))
            lookup[c.tri[part]] = uv[part]
            np.testing.assert_array_equal(lookup[c.tri[part]], uv[part])
        c.tri[0] = c.tri[0, ::-1]
        with self.assertRaisesRegex(ValueError, "Folded"):
            pinna_detail(c)

    def test_only_the_terminal_crease_splits_from_the_cheek(self):
        c = self.c
        target = np.arange(len(self.cheek), len(self.cheek) + len(c.tri))
        plan = SimpleNamespace(target=target, tri=c.tri, root=c.line, joint=())
        old = np.tile([1.0, 0.0, 0.0], (self.cheek.size, 1))
        order = np.vstack((self.cheek, c.tri))
        vertex = np.vstack((c.pos, self.root[:-1] + [0, -5, 0]))
        normals, labels, _ = pinna_light(
            self.cheek, np.ones(len(self.cheek)), old, old, vertex, order, [plan]
        )
        field = np.asarray(normals).reshape(-1, 3, 3)
        np.testing.assert_array_equal(field[: len(self.cheek)].reshape(-1, 3), old)
        np.testing.assert_allclose(np.linalg.norm(field, axis=2), 1)
        for i in np.unique(c.tri):
            count = 2 if i == c.line[-1] else 1
            self.assertEqual(len(np.unique(field[order == i], axis=0)), count)
            if i in c.line:
                self.assertEqual(len(np.unique(labels[order == i])), count)

    def test_fair_weld_smooths_one_fan_without_relighting_the_fixed_bank(self):
        c = self.c
        joint = c.line[1:9]
        order = np.vstack((self.cheek, c.tri))
        target = np.arange(len(self.cheek), len(order))
        plan = SimpleNamespace(target=target, tri=c.tri, root=c.line, joint=joint)
        vertex = np.vstack((c.pos, self.root[:-1] + [0, -5, 0]))
        old = np.tile([1.0, 0.0, 0.0], (self.cheek.size, 1))
        old[np.isin(self.cheek.ravel(), joint[::2])] = [0.96, 0.28, 0.0]
        args = (self.cheek, np.ones(len(self.cheek)), old, old, vertex, order, [plan])
        prior, _, _ = pinna_light(*args)
        changed, labels, _ = pinna_light(*args, fair_weld=True)
        before, after = np.asarray(prior), np.asarray(changed)
        outside = ~np.isin(order.ravel(), joint)
        np.testing.assert_array_equal(before[outside], after[outside])
        np.testing.assert_allclose(np.linalg.norm(after, axis=1), 1)
        for i in joint:
            self.assertEqual(len(np.unique(labels[order == i])), 1)
            self.assertEqual(len(np.unique(after[order.ravel() == i], axis=0)), 1)
        chain = [np.flatnonzero(order.ravel() == i)[0] for i in c.line[:11]]
        old_jump = np.linalg.norm(np.diff(before[chain], n=2, axis=0))
        self.assertLess(np.linalg.norm(np.diff(after[chain], n=2, axis=0)), old_jump)

    def test_helix_tracks_opposite_edges_and_the_actual_moving_endpoint(self):
        c = self.c
        points = c.pos.copy()
        points[c.rim[1:-1]] = np.arange(22)[:, None] * [1.0, 0, 0]
        moves = np.zeros((3, *points.shape))
        moves[0, c.rim[2, 0], 1] = 1.0
        poses = [(0, 0, 0), (1, 0, 0)]
        result = helix_courses(points, moves, c.quads, c.rim, poses)
        self.assertEqual(result["neutral_peak_deg"], 0)
        np.testing.assert_allclose(result["peak_by_course_deg"], [0, 45, 0, 0])
        self.assertAlmostEqual(result["adjacent_step_ratio"], np.sqrt(2))
        # A jump to the neighbouring course at equal coordinates looks
        # perfectly straight but is not a continuation of this strip.
        bad = c.rim.copy()
        bad[[1, 2], 8:] = bad[[2, 1], 8:]
        with self.assertRaisesRegex(ValueError, "continuation"):
            helix_courses(points, moves, c.quads, bad, poses)

    def test_visible_end_can_kink_even_with_an_unbroken_convex_rail(self):
        x = np.arange(5)
        rail = np.column_stack((x, x * 0, (x - 2) ** 2 * 0.1))
        points = np.vstack((rail, rail + [0, 0, 1]))
        triangles = (np.arange(4)[:, None, None] + [[0, 1, 5], [1, 6, 5]]).reshape(
            -1, 3
        )

        def measure(side, sign):
            mirrored = points * [side, 1, -sign] + [10, 0, -1800]
            return end_profile(mirrored, triangles, x, side, sign, 0, 0)

        for side in (-1, 1):
            for sign in (-1, 1):
                turn, dip = measure(side, sign)
                self.assertGreater(turn, 0)
                self.assertAlmostEqual(dip, 0)
        points[6, 2] -= 2
        turn, dip = measure(-1, -1)
        self.assertGreater(turn, 0)
        self.assertGreater(dip, 0.35)
        points[0, 2] -= 1
        self.assertLess(measure(1, 1)[0], 0)
        points[0, 0] = 2
        with self.assertRaisesRegex(ValueError, "Reversing"):
            measure(-1, 1)

    def test_envelope_uses_equal_height_not_a_nearest_vertex(self):
        v = np.array([[0, 0, 0], [6, 0, 0], [0, 9, 3]], float)
        tri = np.array([[0, 1, 2]])
        y = extent(v, tri, 1, np.array([1.0, 2.0]), [0, 90])
        np.testing.assert_allclose(y, [[4, 3], [2, 6]])
        np.testing.assert_allclose(
            y, extent(v * [-1, 1, 1], tri, -1, np.array([1.0, 2.0]), [0, 90])
        )
        # A rear-oblique ray selects the return edge, not the front
        # silhouette with a sign flip. Mirroring must preserve this choice.
        for side in (-1, 1):
            rear = extent(v * [side, 1, 1], tri, side, np.array([1.0, 2.0]), [135])
            np.testing.assert_allclose(rear[:, 0], np.array([3, 6]) / np.sqrt(2))
        with self.assertRaisesRegex(ValueError, "Missing height"):
            extent(v, tri, 1, np.array([4.0]), [0])

    def test_fixed_weld_limits_only_the_outward_side_of_the_envelope(self):
        root = np.array([[4, 1, 0], [8, 3, 5], [9, 3, 6]], float)
        for side in (-1, 1):
            weld = root * [side, 1, 1]
            # At 2.5 the weld is (6, 2), not either of its endpoints.
            self.assertAlmostEqual(weld_floor(weld, side, 2.5, 135, -5), 5 - np.sqrt(8))
            self.assertEqual(weld_floor(weld, side, 2.5, 135, -1), 0)
            self.assertIsNone(weld_floor(weld, side, 7, 135, -9))
            with self.assertRaisesRegex(ValueError, "Non-monotone"):
                weld_floor(weld[::-1], side, 2.5, 135, -5)

    def test_texture_seam_samples_between_welds_in_the_incident_faces(self):
        image = np.full((16, 16, 3), 230, np.uint8)
        faces = np.array([[0, 1, 2], [1, 0, 3], [4, 0, 5]])
        uv = np.array(
            [
                [[3, 5], [11, 5], [11, 6]],
                [[11, 9], [3, 9], [3, 7]],
                [[2, 1], [6, 1], [9, 2]],
            ]
        )
        uv = (uv + 0.5) / 16
        image[14, 6] = 0  # Different island sharing a vertex, not the edge.
        self.assertEqual(seam_colors(image, faces, uv, [0, 1]).max(), 0)
        image[10, 7, 1] = 175
        diff = seam_colors(image, faces, uv, [0, 1])
        self.assertEqual(diff[:, :, [0, -1]].max(), 0)
        self.assertEqual(diff[1, 0, 32], 55)
        with self.assertRaisesRegex(ValueError, "second face"):
            seam_colors(image, faces, uv, [0, 3])

    def test_profile_needs_two_lit_panes_and_the_correct_control(self):
        readings = np.zeros((72, 2, 3))
        readings[:, :, 2] = np.linspace(219, 227, 72)[:, None]
        check_sweep(90, readings, True)
        with self.assertRaises(AssertionError):
            check_sweep(90, readings, False)
        readings[4, 1, 0] = 1
        with self.assertRaises(AssertionError):
            check_sweep(90, readings, True)
        readings[:, :, 0] = [23, 0]
        check_sweep(90, readings, False)
        with self.assertRaises(AssertionError):
            check_sweep(90, readings, True)
        readings[:, 1, 2] = 220
        with self.assertRaises(AssertionError):
            check_sweep(90, readings, False)

    def test_profile_separates_internal_ink_from_the_outer_outline(self):
        img = np.full((40, 40, 3), 75, np.uint8)
        img[4:36, 5:35] = [240, 200, 202]
        img[4:7, 5:35] = 60
        # Include the top edge of the subject just outside the inspected
        # rectangle. Its outline still has to be rejected at the crop line.
        rect = (4, 6, 36, 34)
        self.assertEqual(interior(img, rect)[:2], (0, 240))
        img[7:14, 21] = [61, 43, 45]
        self.assertEqual(interior(img, rect)[:2], (7, 61))
        for blank in (np.zeros_like(img), np.full_like(img, 254)):
            with self.assertRaisesRegex(ValueError, "silhouette"):
                interior(blank, rect)
