"""Permuted synthetic ear/cheek disks. No Blender, exported IDs or reference data."""

import sys
import unittest
from pathlib import Path

import numpy as np
from disk_audit import boundary

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jaw_bridge import bridge_chart, bridge_split
from surface_bands import surface_network


class JawBridge(unittest.TestCase):
    def setUp(self):
        # Nine quads with a short diagonal between two three-way poles.
        self.grid = np.array(
            [
                [6, 14, 4, 5],
                [10, 11, 0, 12],
                [12, 0, 1, 13],
                [7, 15, 14, 6],
                [13, 14, 2, 1],
                [14, 4, 3, 2],
                [8, 9, 10, 12],
                [8, 12, 15, 7],
                [12, 13, 14, 15],
            ]
        )
        self.ids = np.random.default_rng(38).permutation(35)
        self.faces = np.array(
            [
                [14, 5, 6],
                [11, 12, 10],
                [14, 2, 3],
                [3, 4, 14],
                [0, 13, 12],
                [8, 12, 7],
                [15, 6, 7],
                [9, 10, 12],
                [13, 14, 15],
                [12, 15, 7],
                [14, 4, 5],
                [11, 0, 12],
                [13, 1, 2],
                [2, 14, 13],
                [0, 1, 13],
                [8, 9, 12],
                [15, 14, 6],
                [12, 13, 15],
            ]
        )

    def chart(self, side=-1, protected=range(5, 9)):
        cells = self.ids[self.grid]
        return bridge_chart(
            {"cells": cells.tolist()},
            {"rim": self.ids[[0, 1, 13, 14]].tolist(), "side": side},
            np.roll(self.ids[self.faces[::-1, ::-side]], 1, 1),
            cells,
            set(self.ids[list(protected)]),
        )

    def test_trace_both_sides_and_cross_both_axes(self):
        for side in (-1, 1):
            core, rim, source, hits = self.chart(side)
            np.testing.assert_array_equal(core, self.ids[12:16])
            np.testing.assert_array_equal(rim, self.ids[:12])
            self.assertLessEqual(set(map(frozenset, hits)), set(map(frozenset, source)))
            # Remove the central cell; join the remaining rows through one vertex.
            grid = self.ids[self.grid[:-1]]
            grid[grid == core[3]] = core[1]
            paths, _ = surface_network(grid)
            self.assertEqual(len(paths), 6)
            for i, j, k in zip(rim[6:9], core[2::-1], rim[2::-1]):
                self.assertIn((min(i, k), j, max(i, k)), paths)
            self.assertIn(
                (min(core[0], core[2]), core[1], max(core[0], core[2])), paths
            )

    def test_changed_crease_valence_or_donor_fails(self):
        with self.assertRaisesRegex(ValueError, "crease"):
            self.chart(protected=range(4, 9))
        saved = self.grid.copy()
        self.grid[1, 3] = 15
        with self.assertRaisesRegex(ValueError, "poles"):
            self.chart()
        self.grid = saved
        # Same polygon and boundary, opposite split in the upper donor.
        self.faces[[12, 13]] = [[13, 1, 14], [1, 2, 14]]
        with self.assertRaisesRegex(ValueError, "donors"):
            self.chart()

    def test_cut_has_identical_border_and_no_hidden_border_edit(self):
        q = self.ids[16:20]
        a, b, c, d = q
        flank = {"nodes": [0, 1, 2, a, d, self.ids[20]]}
        for cell in (q, np.roll(q[::-1], 2)):
            wanted, before, after = bridge_split(
                flank, np.array([[a, b, c], [c, d, a]]), cell[None], set()
            )
            np.testing.assert_array_equal(wanted, q)
            self.assertEqual(boundary(before), boundary(after))
            self.assertEqual(set(after[0]) & set(after[1]), {b, d})
            with self.assertRaisesRegex(ValueError, "diagonal"):
                bridge_split(flank, after, cell[None], set())
            with self.assertRaisesRegex(ValueError, "diagonal"):
                bridge_split(flank, before, cell[None], {c})


if __name__ == "__main__":
    unittest.main()
