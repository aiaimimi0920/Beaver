"""Topological anchors, UV projection and oriented side fan replacement."""

import sys
import unittest
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chin_sleeve import sleeve_weights
from surface_bands import surface_network
from temple_panel import temple_domain, temple_grid, temple_project


def fan():
    """Unequal front and rear fans. No positions or exported vertex IDs."""
    tris = []
    for cuts in ((0, 4, 7, 9, 11, 13, 14), (37, 34, 32, 30, 28, 26, 21)):
        for k, (a, b) in enumerate(pairwise(cuts), 42):
            if k > 42:
                tris.append([k - 1, k, a])
            for j in range(min(a, b), max(a, b)):
                tris.append([j, j + 1, k])
    tris.extend([[0, 41, 42], [41, 42, 37], [14, 15, 17], [15, 16, 17], [14, 17, 47]])
    tris.extend([[j, j + 1, 41] for j in range(37, 40)])
    tris.extend([[j, j + 1, 47] for j in range(17, 21)])
    return np.array(tris)


class Temple(unittest.TestCase):
    def test_find_by_crease_and_open_edge_not_export_order(self):
        rng = np.random.default_rng(859)
        cells = fan()
        ids = rng.permutation(64)
        nodes = {"nodes": [None] * 15 + ids[8:17].tolist()}
        hard = set(ids[np.r_[0:17, 21:24]])
        mixed = ids[cells[rng.permutation(len(cells))]]
        mixed[::2] = mixed[::2, ::-1]
        rim, spine = temple_domain(mixed, hard, nodes)
        np.testing.assert_array_equal(rim, ids[:42])
        np.testing.assert_array_equal(spine, ids[42:48])
        for broken, locked in (
            (mixed, hard | {ids[43]}),
            (mixed[~np.isin(mixed, ids[[41, 42, 37]]).all(1)], hard),
            (np.vstack((mixed, ids[[2, 3, 49]])), hard | {ids[49]}),
        ):
            with self.assertRaisesRegex(ValueError, "temporal"):
                temple_domain(broken, locked, nodes)

    def test_staggered_grid_keeps_one_border_and_55_through_stations(self):
        ids = np.random.default_rng(310).permutation(102)
        rim, inside = ids[:42], ids[42:]
        grid = temple_grid(rim, inside[:6], inside[6:])
        self.assertEqual(grid.shape, (80, 4))
        edges = [(i, j) for row in grid for i, j in pairwise([*row, row[0]])]
        self.assertEqual(len(set(edges)), len(edges))
        self.assertEqual(
            set(edges) - {(b, a) for a, b in edges}, set(pairwise([*rim, rim[0]]))
        )
        valence = Counter(grid.ravel())
        self.assertEqual(Counter(valence[i] for i in inside), {3: 3, 4: 55, 5: 2})
        paths = surface_network(grid.tolist(), set(rim))[0]
        self.assertEqual(
            Counter(j for _, j, _ in paths), {i: 2 for i in inside if valence[i] == 4}
        )
        border, w = sleeve_weights(grid, inside, dimensions=(60, 42))
        self.assertEqual(set(border), set(rim))
        z = np.linspace(0, 2 * np.pi, len(rim), endpoint=False)
        pts = np.empty((len(ids), 2))
        pts[rim] = np.stack((np.sin(z), np.cos(z)), axis=1)
        pts[inside] = w @ pts[border]
        e = np.diff(pts[grid[:, [0, 1, 2, 3, 0]]], axis=1)
        det = np.linalg.det(np.stack((e, np.roll(e, -1, 1)), axis=-1))
        self.assertTrue(np.all(det < 0))
        with self.assertRaisesRegex(ValueError, "dimensions"):
            sleeve_weights(grid, inside)

    def test_lateral_uv_never_uses_other_side_or_clipped_barycentrics(self):
        p = np.array([[3, 0, 0], [4, 1, 0], [5, 1, 1], [4, 0, 1]], dtype=float)
        faces = np.array([[0, 1, 2], [2, 3, 0]])
        samples = np.array([[8, 0.7, 0.4], [-8, 0.1, 0.8]])
        for tris in (faces, faces[::-1, ::-1]):
            tri, w = temple_project(p, tris, samples)
            values = np.einsum("ij,ijk->ik", w, p[tri])
            np.testing.assert_allclose(values[:, 1:], samples[:, 1:])
            np.testing.assert_allclose(values[:, 0], [4.1, 3.9])
        with self.assertRaisesRegex(ValueError, "outside"):
            temple_project(p, faces, samples + [0, 0.31, 0])
        with self.assertRaisesRegex(ValueError, "Folded"):
            temple_project(p, np.vstack((faces[0], faces[1, ::-1])), samples)


if __name__ == "__main__":
    unittest.main()
