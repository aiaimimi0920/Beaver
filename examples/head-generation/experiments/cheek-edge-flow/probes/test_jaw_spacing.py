"""Directed cuts, skew projection and continuous shape error on the moving jaw."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jaw_spacing import spacing_flip, spacing_surface
from jaw_spacing_audit import check_cuts
from surface_overlay import drift_bound, edges, simple_ring
from temple_panel import temple_project


def square(side, depths):
    y, u = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]).T
    h = np.array(depths) * np.sqrt(0.5)
    return np.column_stack((h + side * u / 2, y, u / 2 - side * h))


def patch(points):
    return SimpleNamespace(points=points, moves=np.zeros((3, len(points), 3)))


class SpacingSplit(unittest.TestCase):
    def setUp(self):
        self.quad = np.array([31, 8, 5, 19])
        self.pair = self.quad[[[2, 0, 1], [0, 2, 3]]]

    def test_flip_keeps_each_directed_side_and_ignores_other_faces(self):
        for sign in (-1, 1):
            skin = np.vstack([self.pair[0, ::sign], [2, 13, 6], self.pair[1, ::sign]])
            mask, old, new = spacing_flip(skin, self.quad)
            np.testing.assert_array_equal(mask, [True, False, True])
            self.assertEqual(set(new[0]) & set(new[1]), {8, 19})
            a, b = SimpleNamespace(faces=old), SimpleNamespace(faces=new)
            check_cuts(a, b, [self.quad])
            b.faces = new[:, ::-1]
            with self.assertRaises(AssertionError):
                check_cuts(a, b, [self.quad])

    def test_wrong_split_mixed_winding_or_third_face_cannot_pass(self):
        with self.assertRaisesRegex(ValueError, "split"):
            spacing_flip(self.pair, np.roll(self.quad, 1))
        bad = self.pair.copy()
        bad[0] = bad[0, ::-1]
        with self.assertRaisesRegex(ValueError, "perimeter"):
            spacing_flip(bad, self.quad)
        with self.assertRaisesRegex(ValueError, "split"):
            spacing_flip(np.vstack([self.pair, self.pair[:1]]), self.quad)


class ChartTest(unittest.TestCase):
    def setUp(self):
        self.grid = [np.array([[0, 1, 2], [2, 3, 0]]), np.array([[1, 2, 3], [3, 0, 1]])]

    def test_depth_maximum_on_diagonal_crossing_not_at_any_vertex(self):
        for side in (-1, 1):
            mesh = patch(square(side, [0, 0, 2, 0]))
            mesh.moves[0] = [1.0, -0.2, 0.4]
            result = drift_bound(mesh, mesh, self.grid, side, steps=4)
            self.assertAlmostEqual(result["overlay_peak_mm"], 1.0)
            self.assertAlmostEqual(result["between_mm"], 0.0)

    def test_frontal_oblique_depth_is_in_world_millimetres_on_both_sides(self):
        for side in (-1, 1):
            u = np.array([side * 0.959, 0.284, 0])
            u /= np.linalg.norm(u)
            v = np.array([0.0, 0.0, 1.0])
            h = np.cross(u, v)
            d = patch(np.stack([np.zeros(3), u, u + v + 2 * h, v]))
            proof = drift_bound(d, d, self.grid, side, 2, frontal=True)
            self.assertAlmostEqual(proof["overlay_peak_mm"], 1.0)

    def test_planar_change_of_split_and_reparameterized_interior(self):
        flat = square(-1, [0, 1, 1, 0])
        d = patch(flat)
        self.assertLess(
            drift_bound(d, d, self.grid, -1, 4)["continuous_upper_mm"], 1e-6
        )
        a, b = [patch(np.vstack([flat.mean(0), flat])) for _ in range(2)]
        # The smallest vertex ID need not be on the fixed perimeter.
        b.points[0] += (flat[1] - flat[0]) * 0.22
        tri = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1]])
        self.assertLess(drift_bound(a, b, [tri, tri], -1, 4)["overlay_peak_mm"], 1e-9)
        b.moves[0, 2, 0] = 0.1
        with self.assertRaises(AssertionError):
            drift_bound(a, b, [tri, tri], -1, 4)

    def test_reject_disconnected_rim_and_projected_self_contact(self):
        with self.assertRaises(AssertionError):
            edges(np.vstack([self.grid[0], self.grid[0] + 4]))
        rim = edges(self.grid[0])[1]
        with self.assertRaises(AssertionError):
            simple_ring(np.array([[0, 0], [1, 0], [0, 1], [1, 1]]), rim)
        with self.assertRaises(AssertionError):
            simple_ring(np.array([[0, 0], [2, 0], [2, 1], [1, 0]]), rim)

    def test_material_interpolation_cannot_cross_a_fold_or_leave_the_surface(self):
        for side in (-1, 1):
            p = square(side, [0.8, 2, 1, 1])
            src = self.grid[0]
            sample = p[src[1]].mean(0, keepdims=True)
            tri, w, dist = spacing_surface(p, src, sample, side, temple_project)
            np.testing.assert_array_equal(tri, src[1:])
            np.testing.assert_allclose(w, 1 / 3)
            self.assertLess(dist.max(), 1e-8)
            folded = src.copy()
            folded[0] = folded[0, ::-1]
            with self.assertRaisesRegex(ValueError, "Folded"):
                spacing_surface(p, folded, sample, side, temple_project)
            with self.assertRaisesRegex(ValueError, "outside"):
                spacing_surface(p, src, sample + [0, 2, 0], side, temple_project)


if __name__ == "__main__":
    unittest.main()
