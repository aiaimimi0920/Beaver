"""Directional tests of the mouth upper rail and its lower five-way landing."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lower_relief import relief_routes, relief_shape
from surface_bands import surface_network
from wing_turn import wing_handles, wing_stations


class WingLanding(unittest.TestCase):
    def setUp(self):
        # Split the outgoing spoke below the chart. The two bottom sectors
        # must not turn a five-way pole into an arbitrary through line.
        u = np.arange(91).reshape(7, 13)
        cells = np.stack((u[:-1, :-1], u[:-1, 1:], u[1:, 1:], u[1:, :-1]), axis=2)
        cells[5, 5, -1] = 91
        self.cells = np.vstack((cells.reshape(-1, 4), [u[5, 5], 91, 92, u[6, 5]]))
        self.index = np.random.default_rng(128).permutation(93)
        q = u[1:6, 1:12]
        self.plan = {
            "grid": q.tolist(),
            "active": q.ravel().tolist(),
            "inside": q[1:4, 3:8].ravel().tolist(),
        }
        self.q = self.index[q]
        self.cells = self.index[self.cells]
        self.follow = relief_routes(surface_network(self.cells)[0])

    def stations(self, protected=()):
        return wing_stations(
            self.plan, self.index, self.cells, self.follow, set(protected)
        )

    def test_follow_the_cheek_without_crossing_the_lip_contact_or_the_lower_bank(self):
        free = self.stations()
        self.assertEqual(len(free), 40)
        self.assertIn(self.q[4, 4], free)
        fixed = np.r_[self.q[0, 0], self.q[0, 8:], self.q[3, 8:], self.q[4, 7:]]
        self.assertFalse(np.isin(free, fixed).any())
        with self.assertRaisesRegex(ValueError, "protected"):
            self.stations([self.q[4, 4]])
        self.cells = self.cells[:-1]
        with self.assertRaisesRegex(ValueError, "pole"):
            self.stations()

    def test_no_reuse_of_retired_positions_or_cross_bank_remapping(self):
        live = self.index.copy()
        self.index[self.plan["grid"][2][5]] = -1
        with self.assertRaisesRegex(ValueError, "grid"):
            self.stations()
        self.index = live
        r = self.plan["grid"][2]
        r[3], r[4] = r[4], r[3]
        with self.assertRaises(ValueError):
            self.stations()

    def test_rounding_preserves_the_relative_opening_on_both_sides(self):
        handles = wing_handles()
        n = len(self.stations())
        self.assertEqual(handles.shape, (n, 3))
        base = np.linspace(
            [0.012, -0.072, 1.56], [0.025, -0.068, 1.58], n, dtype=np.float32
        )
        speech = np.linspace(
            [0.00031, -0.00059, 0.00126],
            [0.00032, -0.00019, 0.000008],
            n,
            dtype=np.float32,
        )
        for side in (-1, 1):
            mirror = np.array([side, 1, 1], np.float32)
            x = base * mirror
            delta = speech * mirror
            coords = relief_shape(
                x.astype(float) * 1000, delta.astype(float) * 1000, handles * mirror
            )
            y = (coords / 1000).astype(np.float32)
            np.testing.assert_array_equal((x + delta) - x, (y + delta) - y)
            self.assertLess(np.linalg.norm((y - x) * 1000, axis=1).max(), 0.25)


if __name__ == "__main__":
    unittest.main()
