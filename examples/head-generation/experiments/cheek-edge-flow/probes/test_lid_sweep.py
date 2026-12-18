"""Lower blink regressions on permuted strips and independent moving skins."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lower_lid import sweep_blink_fit, sweep_stations
from surface_bands import _surface_links, surface_network
from verify_lid_sweep import skin_pairs


class LowerLid(unittest.TestCase):
    def setUp(self):
        self.order = x = np.random.default_rng(42).permutation(27 * 7).reshape(27, 7)
        self.grid = x[2:25, 2:5]
        self.hard = set(x[:, 0])
        self.cells = np.stack(
            (x[:-1, :-1], x[:-1, 1:], x[1:, 1:], x[1:, :-1]), -1
        ).reshape(-1, 4)
        self.paths = np.array(surface_network(self.cells.tolist(), self.hard)[0])

    def trace(self, paths):
        return sweep_stations(self.grid[:8], paths, self.hard)

    def test_follow_both_directions_without_stealing_contact_or_step(self):
        live, core = self.trace(self.paths[::-1, ::-1])
        np.testing.assert_array_equal(core, self.grid[2:6, :2])
        rows = (self.grid[:, 0], self.grid[:17, 1], self.grid[2:8, 2])
        self.assertEqual(len(live), 46)
        self.assertEqual(set(live), set(np.concatenate(rows)))
        self.assertFalse(np.isin(self.order[:, :2], live).any())
        self.assertEqual(set(live[:22]), set(live) & set(self.grid[:8].flat))
        self.assertEqual(set(live[-10:]), set(live) & set(self.grid[-8:].flat))

    def test_broken_ambiguous_or_detached_lines_are_not_shortcuts(self):
        i, j, _ = self.grid[14]
        with self.assertRaisesRegex(ValueError, "Broken"):
            self.trace(self.paths[self.paths[:, 1] != i])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.trace(np.vstack((self.paths, [i, j, self.grid[16, 2]])))
        keep = (self.paths[:, 1] != j) | ~np.isin(self.paths, i).any(1)
        with self.assertRaisesRegex(ValueError, "crossing"):
            self.trace(self.paths[keep])
        self.hard.remove(self.order[16, 0])
        with self.assertRaisesRegex(ValueError, "crossing"):
            self.trace(self.paths)

    def test_mapped_station_cannot_be_missing_protected_or_replaced(self):
        bad = self.grid[:8].copy()
        bad[5, 0] = -1
        with self.assertRaisesRegex(ValueError, "Missing"):
            sweep_stations(bad, self.paths, self.hard)
        bad[5, 0] = self.grid[9, 0]
        with self.assertRaisesRegex(ValueError, "displaced"):
            sweep_stations(bad, self.paths, self.hard)
        self.hard.add(self.grid[-2, 1])
        with self.assertRaisesRegex(ValueError, "Protected"):
            self.trace(self.paths)

    def test_no_gain_after_rounding_never_replaces_the_prior_key(self):
        live, core = self.trace(self.paths)
        faces = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        pairs = faces[_surface_links(faces, self.hard).T]
        p = np.zeros((self.order.size, 3))
        p[self.order, :2] = np.indices(self.order.shape).transpose(1, 2, 0)
        p *= 1000 / 256
        motion = np.zeros_like(p)
        motion[live, 2] = 1000 / 1024
        prior = motion.copy()
        passes = []

        def stopped(residual, size, descent):
            update = np.zeros(size)
            self.assertTrue(np.isfinite(residual(update)).all())
            passes.append(size)
            return update

        with self.assertRaisesRegex(ValueError, "Unstable"):
            sweep_blink_fit(
                p,
                motion,
                live,
                self.paths,
                self.cells,
                faces,
                pairs,
                core,
                stopped,
                None,
            )
        self.assertEqual(passes, [3 * len(live)] * 2)
        np.testing.assert_array_equal(prior, motion)


class BlinkClearance(unittest.TestCase):
    def setUp(self):
        tri = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
        self.d = SimpleNamespace(
            faces=np.arange(6).reshape(2, 3),
            tags=np.array([1, 2]),
            moves=np.zeros((3, 6, 3)),
            points=np.vstack((tri, tri + [0.8, 0.8, 0])),
        )

    def test_allowance_includes_mouth_and_opposite_lid(self):
        d = self.d
        d.moves[0, 3:, 0] = -0.01
        d.moves[2, 3:, 1] = -0.01
        result = skin_pairs(d, d.faces[:1], -1, 0.4)
        self.assertEqual(result["pairs"], 1)
        self.assertAlmostEqual(result["slack_mm"], 0.02)
        d.moves[0, 3:, 0] = -0.04
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            skin_pairs(d, d.faces[:1], -1, 0.4)

    def test_cannot_pass_through_nonadjacent_skin_between_frames(self):
        d = self.d
        d.points[3:] = d.points[:3] + [0, 0, -0.07]
        d.moves[2, 3:, 2] = 15
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            skin_pairs(d, d.faces[:1], 1, 0.001)


if __name__ == "__main__":
    unittest.main()
