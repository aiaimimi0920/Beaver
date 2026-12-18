"""Upper blink field must follow real quads and fail closed at protected stations."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from surface_bands import _surface_links, surface_network
from upper_lid import lid_frames, upper_lid_offsets, upper_lid_rows


class UpperLid(unittest.TestCase):
    def setUp(self):
        order = np.random.default_rng(16).permutation(29 * 6).reshape(29, 6)
        self.grid = order[1:-1, 1:4]
        self.hard = set(order[:, [0, -1]].flat)
        self.cells = np.stack(
            (order[:-1, :-1], order[:-1, 1:], order[1:, 1:], order[1:, :-1]), -1
        ).reshape(-1, 4)
        self.paths = np.array(surface_network(self.cells.tolist(), self.hard)[0])
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        self.pairs = triangles[_surface_links(triangles, self.hard).T]
        self.orbit = {
            "strip": order[2:0:-1, 1:5].tolist(),
            "locked": self.grid[:2, 0].tolist(),
            "canthus": {"active": self.grid[:2, 1:].ravel().tolist()},
            "blink": {},
        }
        self.p = np.zeros((order.size, 3))
        self.p[order, :2] = 10 + np.indices(order.shape).transpose(1, 2, 0) * 2
        self.p[:, 2] = 1620
        self.p = (self.p / 1000).astype(np.float32).astype(float) * 1000
        self.mouth = np.zeros_like(self.p)
        self.blink = np.zeros(len(self.p))
        self.blink[self.grid[4:23, 1]] = -1.5
        self.blink[self.grid[6:21, 2]] = -0.5

    def trace(self, paths):
        return upper_lid_rows(self.orbit, paths, self.hard)

    def test_follow_three_rails_regardless_of_ids_or_orientation(self):
        np.testing.assert_array_equal(self.trace(self.paths[::-1, ::-1]), self.grid)
        self.hard.add(self.grid[18, 2])
        with self.assertRaisesRegex(ValueError, "protected"):
            self.trace(self.paths)

    def test_missing_longitudinal_or_crossing_edge_cannot_be_interpolated(self):
        i, j, _ = self.grid[17]
        with self.assertRaisesRegex(ValueError, "Broken"):
            self.trace(self.paths[self.paths[:, 1] != i])
        keep = (self.paths[:, 1] != j) | ~np.isin(self.paths, i).any(1)
        with self.assertRaisesRegex(ValueError, "crossing"):
            self.trace(self.paths[keep])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.trace(np.vstack((self.paths, [i, j, self.grid[15, 2]])))

    def solve(self):
        def no_step(residual, size, descent):
            self.assertTrue(np.isfinite(residual(np.zeros(size))).all())
            return np.zeros(size)

        return upper_lid_offsets(
            self.p,
            self.blink.__getitem__,
            self.mouth,
            self.orbit,
            self.paths,
            self.cells,
            self.pairs,
            self.hard,
            no_step,
            None,
        )

    def test_static_lower_or_locked_station_is_not_available_as_slack(self):
        i = self.grid[7, 2]
        for lifted in (0, 0.1):
            self.blink[i] = lifted
            with self.assertRaisesRegex(ValueError, "protected"):
                self.solve()
        self.blink[i] = -0.5
        self.orbit["locked"].append(i)
        with self.assertRaisesRegex(ValueError, "protected"):
            self.solve()
        self.assertNotIn("upper", self.orbit["blink"])

    def test_no_write_on_failed_solve_or_overlap_with_mouth(self):
        original = self.p.copy()
        self.mouth[self.grid[7, 2], 2] = 4e-17
        with self.assertRaisesRegex(ValueError, "Unstable"):
            self.solve()
        self.mouth[self.grid[7, 2], 2] = 0.01
        with self.assertRaisesRegex(ValueError, "mouth"):
            self.solve()
        self.assertNotIn("upper", self.orbit["blink"])
        np.testing.assert_array_equal(original, self.p)

    def test_corner_pinch_not_hidden_by_center_or_rigid_rotation(self):
        q = np.array([[0, 0, 0], [4, 0, 0], [4, 3, 0], [0, 3, 0]], float)
        moved = q.copy()
        moved[1, 0] = 1
        rotation = np.linalg.qr(np.random.default_rng(6).normal(size=(3, 3)))[0]
        base, warped = lid_frames(np.stack((q, moved @ rotation + 6)))
        sizes = np.linalg.svd(
            warped @ np.linalg.inv(np.linalg.qr(base)[1]), compute_uv=False
        )
        self.assertLess(sizes[1:, 1].min(), 0.2)
        self.assertGreater(sizes[0, 1], 0.5)


if __name__ == "__main__":
    unittest.main()
