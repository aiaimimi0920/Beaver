"""Topology, two-sided atlas and fixed-rim regressions for the optional forehead."""

import sys
import unittest
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crown_chart import crown_grid, crown_project, crown_seed
from crown_geometry import check_winding, rim_hinges
from crown_normals import crown_quantize
from crown_pressure import crown_diagonals, crown_pressure
from disk_audit import boundary, oriented_disk_mask
from surface_bands import surface_network


def chart():
    ids = np.random.default_rng(26).permutation(250)
    return SimpleNamespace(
        rim=ids[:64],
        base=ids[:23],
        top=ids[54:31:-1],
        outer=ids[22:33],
        center=np.r_[ids[0], ids[63:53:-1]],
        body=ids[64:],
    )


class SparseCrown(unittest.TestCase):
    def test_only_terminal_rows_take_tips(self):
        plan = chart()
        rows, cells, tips = crown_grid(plan)
        self.assertEqual(
            (rows.shape, cells.shape, tips.shape), ((9, 15), (140, 4), (16, 3))
        )
        terminals = np.r_[plan.base, plan.top]
        self.assertTrue(np.isin(tips[:, 1], terminals).all())
        self.assertTrue((np.isin(tips, terminals).sum(1) == 2).all())
        line = set(map(frozenset, surface_network(cells.tolist(), set(plan.rim))[0]))
        for interior in (rows[1:-1], rows[:, 1:-1].T):
            for rail in interior:
                for triple in np.lib.stride_tricks.sliding_window_view(rail, 3):
                    self.assertIn(frozenset(triple), line)
        faces = np.vstack((cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3), tips))
        border = set(pairwise([*plan.rim, plan.rim[0]]))
        self.assertEqual(boundary(faces), border)
        # An exterior triangle with three rim IDs must not inherit the new normals.
        outside = plan.base[[1, 0, 3]]
        for sign in (-1, 1):
            all_faces = np.vstack((faces, outside))[:, ::sign]
            mask = oriented_disk_mask(all_faces, plan.rim, rows[:, 1:-1].ravel(), sign)
            self.assertTrue(mask[:-1].all() and not mask[-1])
            with self.assertRaises((AssertionError, KeyError)):
                oriented_disk_mask(all_faces[1:], plan.rim, rows[:, 1:-1].ravel(), sign)

    def test_four_rails_seed_a_rational_surface_sample(self):
        plan = chart()
        pos = np.zeros((250, 3))
        for edge, start, end in [
            (plan.base, (0, -80, 1665), (88, -80, 1665)),
            (plan.top, (0, -80, 1755), (88, -80, 1755)),
            (plan.center, (0, -80, 1665), (0, -80, 1755)),
            (plan.outer, (88, -80, 1665), (88, -80, 1755)),
        ]:
            pos[edge] = np.linspace(start, end, len(edge))
        q = crown_seed(pos, plan)
        np.testing.assert_allclose(
            q.reshape(9, 13, 3)[:, :, 0], np.tile(np.r_[1:18:2, 18:22] * 4, (9, 1))
        )
        tri = plan.rim[[[0, 22, 32], [32, 54, 0]]]
        center = np.array([0, 10, 1650])
        samples = center + 1.2 * (q - center)
        used, weights = crown_project(pos, tri, samples)
        np.testing.assert_allclose(
            np.einsum("ni,nij->nj", weights, pos[used]), q, atol=1e-10
        )
        with self.assertRaisesRegex(ValueError, "outside"):
            crown_project(pos, tri, q + [100, 0, 0])
        tri[0] = tri[0, ::-1]
        with self.assertRaisesRegex(ValueError, "Folded"):
            crown_project(pos, tri, q)

    def test_mirrored_atlas_is_not_a_flipped_face_projection(self):
        for side in (-1, 1):
            coords = np.zeros((2, 3, 3, 2))
            coords[:, 1, 0, 0] = side
            coords[:, 1, 1, 0] = -1
            coords[:, 2, :2, 1] = 1
            check_winding(coords, side)
            for layer in (0, 1):
                bad = coords.copy()
                bad[1, 1, layer, 0] *= -1
                with self.assertRaises(AssertionError):
                    check_winding(bad, side)
            with self.assertRaises(AssertionError):
                check_winding(coords * 0, side)

    def test_folds_choose_the_correct_third_corner_in_either_winding(self):
        points = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 1], [0, 1, 0]], float)
        plan = SimpleNamespace(center=[0, 1], outer=[], source=np.array([[0, 1, 3]]))
        for quad in ([0, 1, 2, 3], [3, 2, 1, 0], [1, 0, 3, 2]):
            prior = np.array([quad.index(0) % 2 == 1])
            cells = np.array([quad])
            alt = crown_diagonals(points, points, plan, cells, prior)
            self.assertNotEqual(alt[0], prior[0])
            flat = points.copy()
            flat[2, 2] = 0.003
            self.assertEqual(crown_diagonals(points, flat, plan, cells, prior), prior)
        with self.assertRaisesRegex(ValueError, "diagonal"):
            crown_diagonals(points, points, plan, np.array([[0, 2, 1, 3]]), prior)

    def test_brow_and_folds_measure_the_actual_neighbor_but_top_stays_open(self):
        plan = chart()
        a, b = plan.rim, np.roll(plan.rim, -1)
        high, low = plan.body[:64], plan.body[64:128]
        points = np.zeros((250, 3))
        points[a, 0] = np.arange(64)
        points[high, 0] = points[low, 0] = np.arange(64) + 0.5
        points[high, 2] = 1
        points[low, 2] = -1
        points[low[[4, 29, 63]], 1] = 1
        outside = np.stack((b, a, low), 1)
        t = np.vstack((np.stack((a, b, high), 1), outside[:32], outside[54:]))
        inside = np.arange(len(t)) < 64
        for sign in (1, -1):
            data = SimpleNamespace(
                faces=t[:, ::sign],
                points=points,
                tags=np.ones(len(t)),
                hard=set(plan.center) | set(plan.outer),
            )
            turns = rim_hinges(data, inside, plan.rim, sign)
            for name, pos in (("brow", 4), ("outer", 7), ("center", 9)):
                turn = turns[name + "_hinges_deg"]
                self.assertEqual(np.count_nonzero(turn), 1)
                self.assertAlmostEqual(turn[pos], 45)
            data.faces = np.vstack((data.faces, outside[33, ::sign]))
            with self.assertRaisesRegex(AssertionError, "open crown"):
                rim_hinges(data, inside, plan.rim, sign)

    def test_quantization_picks_a_single_decoded_normal_per_interior_fan(self):
        triangles = [[9, 3, 5], [2, 5, 3], [9, 2, 3]]
        ids = np.asarray(triangles).ravel()
        normals = [(0.0, 0.0, 1.0) if i == 3 else (0.0, 1.0, 0.0) for i in ids]
        original = normals.copy()

        def encode(values):
            trial = np.array(values)
            # A single bad corner must not be hidden by averaging the fan.
            if trial[1, 0] <= 0:
                trial[-1, 0] = 0.00055
            return trial

        result, record = crown_quantize(normals, triangles, [3], encode)
        self.assertEqual(normals, original)
        self.assertEqual(record["adjusted"], 1)
        self.assertLess(record["peak_deg"][1], record["peak_deg"][0])
        self.assertEqual(len(set(map(tuple, np.array(result)[ids == 3]))), 1)
        np.testing.assert_array_equal(
            np.array(result)[ids != 3], np.array(original)[ids != 3]
        )
        with self.assertRaisesRegex(ValueError, "Missing"):
            crown_quantize(normals, triangles, [3, 4], encode)
        normals[-1] = (1.0, 0.0, 0.0)
        with self.assertRaisesRegex(ValueError, "Split"):
            crown_quantize(normals, triangles, [3], encode)

    def test_lid_rim_can_improve_a_small_residual_without_splitting_the_fan(self):
        ids = np.array([4, 7, 2, 2, 7, 5])
        original = [(0.0, 0.0, 1.0)] * 6

        def decode(values):
            # A narrow encoding interval lies below the first ordinary trial.
            actual = np.asarray(values).copy()
            x = actual[ids == 7, 0]
            actual[ids == 7, 0] = np.where(
                (x > 0.00002) & (x < 0.00003), 0.00003, 0.00008
            )
            return actual

        plain, old = crown_quantize(original, ids, [7], decode)
        fine, new = crown_quantize(original, ids, [7], decode, fine=True)
        self.assertEqual(plain, original)
        self.assertLess(new["peak_deg"][1], old["peak_deg"][1])
        self.assertEqual(fine[1], fine[4])
        np.testing.assert_array_equal(
            np.array(fine)[ids != 7], np.array(original)[ids != 7]
        )

    def test_unrepresentable_normals_are_not_accepted(self):
        normals = [(0.0, 0.0, 1.0)] * 3
        for bad in ([1.0, 0.0, 0.0], [0.0, 0.0, 0.0], [float("nan"), 0.0, 0.0]):
            with self.assertRaisesRegex(ValueError, "Unstable|Invalid"):
                crown_quantize(
                    normals, [[2, 3, 4]], [3], lambda _, v=bad: np.tile(v, (3, 1))
                )

    def test_seam_pressure_has_consistent_derivatives(self):
        plan = chart()
        rails = crown_grid(plan)[0]
        a, b = plan.base[:-1], plan.base[1:]
        i, j = plan.body[:22], plan.body[22:44]
        panel = SimpleNamespace(
            ids=np.arange(250),
            pairs=np.stack((np.stack((a, b, i), 1), np.stack((b, a, j), 1)), 1),
            samples=np.random.default_rng(9).normal(size=(1, 250, 3)),
        )
        rules = crown_pressure(panel, rails, plan.base)
        v = np.linspace(0.09, 0.16, len(a))[None, :, None]
        h = 1e-7
        delta = rules.hinges(v + h)[0] - rules.hinges(v - h)[0]
        self.assertAlmostEqual(delta / (4 * h * rules.hinges(v)[1].sum()), 1, places=7)
        panel.pairs = panel.pairs[2:]
        with self.assertRaisesRegex(ValueError, "brow"):
            crown_pressure(panel, rails, plan.base)


if __name__ == "__main__":
    unittest.main()
