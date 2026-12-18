"""Randomly numbered mirror charts for the stationary malar junction."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossing_audit import crossing_layout
from jaw_flank import unclaimed_skin
from lower_relief import relief_routes
from malar_crossing import crossing_cell, crossing_stations
from surface_bands import surface_network
from verify_malar_crossing import compare_turns


def fixture(side):
    rng = np.random.default_rng(66 + side)
    v = rng.permutation(50) + 40
    cells = v[
        [
            [23, 17, 21, 8],
            [8, 21, 10, 3],
            [3, 10, 5, 1],
            [1, 5, 6, 2],
            [5, 27, 24, 6],
            [10, 28, 27, 5],
            [14, 7, 0, 13],
            [7, 3, 1, 0],
            [18, 26, 7, 14],
            [26, 8, 3, 7],
            [21, 25, 28, 10],
            [22, 23, 8, 26],
            [20, 16, 9, 29],
            [29, 9, 19, 30],
            [16, 15, 4, 9],
            [9, 4, 11, 19],
            [19, 11, 32, 31],
            [15, 12, 2, 4],
            [4, 2, 6, 11],
            [11, 6, 24, 32],
        ]
    ]
    fan = v[[[0, 12, 13], [12, 0, 2], [0, 1, 2]]]
    # The neighbour across the hard edge already belongs to the old chart.
    cells = np.vstack([cells, v[[13, 12, 33, 34]]])
    tri = np.vstack((cells[:, :3], cells[:, [0, 2, 3]], fan))
    faces = rng.permutation(tri)[:, ::side]
    cells = rng.permutation(cells)[:, ::side]
    rim = [v[13], *v[35:44], v[12]]
    panel = {"side": side, "rim": rim, "inside": [v[33]]}
    return v, cells, faces, panel, set(v[12:17])


class Crossing(unittest.TestCase):
    def test_claim_two_sectors_without_losing_the_crease_or_any_old_path(self):
        for side in (-1, 1):
            v, cells, faces, panel, hard = fixture(side)
            fragments = [faces[list(g)] for g in unclaimed_skin(faces, cells)[0]]
            cell = crossing_cell(panel, side, hard, fragments)
            np.testing.assert_array_equal(cell[::side], v[[12, 0, 1, 2]])
            grid = np.vstack([cells, cell])
            (remaining,), _ = unclaimed_skin(faces, grid)
            self.assertEqual(len(remaining), 1)
            self.assertEqual(set(faces[next(iter(remaining))]), set(v[[0, 12, 13]]))
            original, _ = surface_network(cells, hard)
            paths, _ = surface_network(grid, hard)
            self.assertTrue(set(original) < set(paths))
            self.assertEqual(len(paths) - len(original), 4)
            ids = crossing_stations(cell, side, grid, relief_routes(paths), hard)
            np.testing.assert_array_equal(ids, v[:12])
            row = {"side": side, "cell": cell.tolist(), "active": ids.tolist()}
            crown = {
                "hard": hard,
                "malar_step": {"panels": [panel, panel]},
                "malar_crossing": {"panels": [row, row]},
            }
            k = int(side == 1)
            actual, rows, posts = crossing_layout(crown, paths, faces, k)
            np.testing.assert_array_equal(actual, ids)
            np.testing.assert_array_equal(rows, v[[[0, 1, 5, 27], [12, 2, 6, 24]]])
            np.testing.assert_array_equal(posts, v[[[8, 3, 1, 2, 4, 9]]])
            row["active"][:2] = row["active"][1::-1]
            with self.assertRaises(AssertionError):
                crossing_layout(crown, paths, faces, k)

    def test_refuse_collisions_reversals_and_changes_to_the_crease(self):
        v, cells, faces, panel, hard = fixture(1)
        (fan,) = [faces[list(g)] for g in unclaimed_skin(faces, cells)[0]]
        for wrong in ([], [fan[:2]], [fan, fan], [fan[:, ::-1]]):
            with self.assertRaises(ValueError):
                crossing_cell(panel, 1, hard, wrong)
        for mask in (hard - {v[12]}, hard - {v[13]}, hard | {v[1]}):
            with self.assertRaisesRegex(ValueError, "crease"):
                crossing_cell(panel, 1, mask, [fan])
        cell = crossing_cell(panel, 1, hard, [fan])
        grid = np.vstack([cells, cell])
        paths = surface_network(grid, hard)[0]
        with self.assertRaisesRegex(ValueError, "continuation"):
            missing = [t for t in paths if t[1] != v[1]]
            crossing_stations(cell, 1, grid, relief_routes(missing), hard)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            crossing_stations(cell, 1, grid, relief_routes(paths), hard | {v[9]})

    def test_reject_a_hidden_spike_when_both_peak_and_rms_improve(self):
        turns = np.array([[10, 2, 1], [7, 1, 3]])
        with self.assertRaises(AssertionError):
            compare_turns(turns, 0.85)


if __name__ == "__main__":
    unittest.main()
