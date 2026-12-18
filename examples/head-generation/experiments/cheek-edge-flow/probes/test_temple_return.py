"""Synthetic disks for the compact crown / temple interface."""

import sys
import unittest
from pathlib import Path

import numpy as np
from temple_audit import max_residual

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jaw_flank import unclaimed_skin
from surface_bands import surface_network
from temple_return import return_layout, return_wedge


class TempleDisk(unittest.TestCase):
    def setUp(self):
        self.src = np.array(
            [
                [4, 5, 3],
                [2, 3, 5],
                [5, 9, 2],
                [1, 2, 9],
                [9, 8, 1],
                [0, 1, 8],
                [9, 6, 7],
                [8, 9, 7],
                [9, 5, 6],
            ]
        )
        self.ids = np.random.default_rng(16).permutation(28)
        self.panel = {"side": -1, "rails": [[v] for v in self.ids[:4]]}

    def trace(self, src, *, side=-1, closed=False, extra_hard=False):
        # Supply actual paired neighbours along the fold and lower edge.
        cells = [
            [(i + 1) % 9, i, 10 + k * 2, 11 + k * 2]
            for k, i in enumerate([0, 1, 2, 3, 7, 8] + ([5] if closed else []))
        ]
        grid = self.ids[cells]
        adjacent = grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        skin = np.vstack((self.ids[src], adjacent))[:, ::-side]
        pieces, links = unclaimed_skin(skin.tolist(), grid.tolist())
        return return_wedge(
            {**self.panel, "side": side},
            skin,
            pieces,
            links,
            set(self.ids[: 5 + int(extra_hard)]),
        )

    def test_trace_both_windings_without_vertex_or_face_order(self):
        for side in (-1, 1):
            ids, _ = self.trace(np.roll(self.src[::-1], 1, 1), side=side)
            np.testing.assert_array_equal(ids, self.ids[:10])
        with self.assertRaisesRegex(ValueError, "winding"):
            self.trace(self.src[:, ::-1])

    def test_same_rim_is_not_sufficient(self):
        flipped = self.src.copy()
        flipped[1:3] = [[2, 3, 9], [3, 5, 9]]
        with self.assertRaisesRegex(ValueError, "fan"):
            self.trace(flipped)
        for option in ({"closed": True}, {"extra_hard": True}):
            with self.assertRaisesRegex(ValueError, "seam"):
                self.trace(self.src, **option)

    def test_two_true_paths_only_no_crossing_at_the_pole(self):
        yz = np.array(
            [
                [-2, 17.5],
                [-5, 10],
                [-8.5, 3.5],
                [-13.5, -3.5],
                [-19, -9.5],
                [-4, -9],
                [10.5, -8.5],
                [20.5, -7],
                [14, 8],
                [7.5, -1],
            ]
        )
        for side in (-1, 1):
            p = np.column_stack((np.full(10, side), yz))
            _, _, pos, cells, faces = return_layout(p, side)
            self.assertTrue(np.all(pos[:, 0] == side))
            self.assertEqual(len(faces), 11)
            paths, _ = surface_network(cells.tolist(), set(range(5)))
            self.assertEqual(set(paths), {(1, 9, 6), (8, 9, 10)})
            edges = {(a, b) for row in faces for a, b in zip(row, np.roll(row, -1))}
            self.assertEqual(
                {(a, b) for a, b in edges if (b, a) not in edges},
                {(i, (i - side) % 9) for i in range(9)},
            )
            p[9] = p[7]
            with self.assertRaisesRegex(ValueError, "Unstable"):
                return_layout(p, side)

    def test_lateral_deviation_includes_diagonal_intersections(self):
        # The four vertices match exactly; only the two diagonal interiors disagree.
        p = np.array([[0, 0, 0], [1, 1, 0], [0, 1, 1], [1, 0, 1]], float)
        a = p[[[0, 1, 2], [2, 3, 0]]]
        b = p[[[1, 2, 3], [3, 0, 1]]]
        self.assertAlmostEqual(max_residual(a, a), 0)
        self.assertAlmostEqual(max_residual(a, b), 1)
        self.assertAlmostEqual(max_residual(b, a), 1)


if __name__ == "__main__":
    unittest.main()
