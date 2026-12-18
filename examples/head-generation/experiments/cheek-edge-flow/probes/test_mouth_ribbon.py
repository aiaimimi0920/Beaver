"""Exercise lip tracing, chart transfer and paired motion without an asset fixture."""

import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from disk_audit import boundary
from mouth_audit import patch_distance

from commissure_fan import commissure_fan, commissure_rim
from mouth_pressure import mouth_pressure, mouth_strain
from mouth_ribbon import (
    mouth_chart,
    mouth_diagonals,
    mouth_grid,
    mouth_project,
    mouth_seed,
)
from sleeve_fit import fit_panel
from surface_bands import _surface_links, surface_network


def sheet():
    rng = np.random.default_rng(411)
    chart = rng.permutation(84).reshape(7, 12)
    hard = set(chart[0])
    a, b = chart[:-1], chart[1:]
    grid = np.stack((a[:, :-1], a[:, 1:], b[:, 1:], b[:, :-1]), -1).reshape(-1, 4)
    points = np.zeros((84, 3))
    y, x = np.indices(chart.shape)
    points[chart] = np.stack((x, 0.05 * y + 0.07 * x, y), axis=-1)
    motion = np.zeros_like(points)
    motion[chart, 2] = x - 8
    lookup = points.copy()
    lookup[chart[0, 8], 0] = 50
    ids, retired = commissure_rim(grid.tolist(), hard, lookup, motion, 1)
    fan, *_ = commissure_fan(points[ids], motion[ids], points[ids])
    nodes = ids + [84, 85, 86]
    cells = np.array(nodes)[fan].tolist()
    outer = np.delete(grid, [i for i, _ in retired], axis=0)
    rng.shuffle(outer)
    outer[::2] = outer[::2, ::-1]
    guide = {"nodes": nodes, "removed": retired, "cells": cells}
    return chart, points, hard, grid, outer.tolist() + cells, guide


def triangles(grid):
    return grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)


class MouthRibbon(unittest.TestCase):
    def test_follow_seal_through_reversed_and_shuffled_cells(self):
        chart, _, hard, old, cells, guide = sheet()
        found = mouth_chart(cells, hard, guide)
        np.testing.assert_array_equal(found, chart)
        rings, grid, inside, rim = mouth_grid(
            found, guide["nodes"][6:], np.arange(87, 94)
        )
        self.assertEqual(list(map(len, rings)), [12, 16, 14, 14, 14, 12, 12])
        self.assertEqual(len(grid), 76)
        self.assertEqual(boundary(triangles(grid)), boundary(triangles(old)))
        self.assertEqual(set(rim[:12]), hard)
        self.assertFalse(set(inside).intersection(rim))
        order = Counter(grid.flat)
        self.assertEqual(Counter(order[i] for i in inside), {3: 4, 4: 54, 5: 2})
        self.assertEqual(order[chart[0, 8]], 4)
        rails = surface_network(grid.tolist(), hard)[0]
        self.assertEqual(len(rails), 108)
        self.assertTrue(all(order[mid] == 4 for _, mid, _ in rails))

    def test_refuse_missing_fan_crossed_crease_and_alias_of_boundary(self):
        chart, _, hard, _, cells, guide = sheet()
        with self.assertRaisesRegex(ValueError, "Missing lip guide"):
            mouth_chart(cells[:-1], hard, guide)
        with self.assertRaisesRegex(ValueError, "lip seam"):
            mouth_chart(cells, hard | {chart[4, 5]}, guide)
        with self.assertRaisesRegex(ValueError, "dimensions"):
            mouth_grid(chart, guide["nodes"][6:], np.r_[87:93, chart[6, 1]])

    def test_sampling_matches_affine_uvs_on_both_sides_and_rejects_exterior(self):
        chart, points, _, old, _, guide = sheet()
        rings, *_ = mouth_grid(chart, guide["nodes"][6:], np.arange(87, 94))
        for side in (-1, 1):
            src = points * [side, 1, 1]
            samples = mouth_seed(src, triangles(old), chart, rings, side)
            tri, w, dist = mouth_project(src, triangles(old), samples, side)
            self.assertLess(dist.max(), 1.0e-10)
            self.assertTrue((w >= 0).all())
            # All three synthetic UV layers are independent affine functions of XYZ.
            linear = np.random.default_rng(205).normal(size=(3, 3, 2))
            uv = np.einsum("ni,ijk->njk", src, linear) + 2
            actual = np.einsum("nk,nkij->nij", w, uv[tri])
            expected = np.einsum("ni,ijk->njk", samples, linear) + 2
            np.testing.assert_allclose(actual, expected, atol=1e-10)
            self.assertGreater(
                mouth_project(src, triangles(old), samples + [0, 0, 20], side)[2].min(),
                10,
            )

    def test_two_sided_distance_checks_edges_and_interiors(self):
        tri = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
        self.assertAlmostEqual(patch_distance(tri + [0, 0, 0.2], tri)[1], 0.2)
        small = tri * 0.25
        self.assertEqual(patch_distance(small, tri)[1], 0)
        self.assertAlmostEqual(patch_distance(tri, small)[1], 0.75)

    def test_stretched_corner_does_not_hide_behind_balanced_center(self):
        a = np.array([[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]], float)
        base = SimpleNamespace(ids=np.arange(4), cells=np.arange(4)[None])
        b = a.copy()
        b[[0, 2], 2] += 0.73
        solve = mouth_strain(base)
        g = np.zeros((2, 4, 3))
        self.assertEqual(solve(np.stack([a, a]), g), 0)
        self.assertGreater(solve(np.stack([a, b]), g), 0)
        self.assertGreater(np.linalg.norm(g[0]), 0)
        self.assertGreater(np.linalg.norm(g[1]), 0)

    def test_motion_and_rest_gradients_pull_back_through_all_pose_samples(self):
        chart, points, hard, grid, _, _ = sheet()
        rng = np.random.default_rng(77)
        a = points + rng.normal(0, 0.09, points.shape)
        b = a * [4.1, 1, 0.34] + rng.normal(0, 0.04, a.shape)
        active = chart[1:-1, 1:-1].ravel()
        layout = grid.copy()
        flip = mouth_diagonals(np.array([a, b]), grid)
        layout[flip] = np.roll(layout[flip], -1, 1)
        self.assertEqual(boundary(triangles(layout)), boundary(triangles(grid)))
        paths = np.array(surface_network(grid.tolist(), hard)[0])

        def inspect(fn, shape, steps):
            self.assertEqual(shape, (2, len(active), 3))
            shift = rng.normal(0, 0.03, shape)
            value, g = fn(shift)
            for i in (0, 1):
                for _ in range(3):
                    v = np.zeros_like(shift)
                    v[i] = rng.normal(size=shift[i].shape)
                    h = 2.0e-6
                    slope = (fn(shift + h * v)[0] - fn(shift - h * v)[0]) / (2 * h)
                    np.testing.assert_allclose(
                        slope, np.sum(g * v), rtol=2.0e-5, atol=1.0e-5
                    )
            return shift, value, steps

        fit_panel(
            a,
            b - a,
            triangles(layout),
            grid,
            paths,
            active,
            hard,
            _surface_links,
            inspect,
            None,
            None,
            mouth_pressure,
            paired=True,
        )


if __name__ == "__main__":
    unittest.main()
