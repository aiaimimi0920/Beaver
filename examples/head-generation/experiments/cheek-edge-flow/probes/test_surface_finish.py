"""Permuted five-way skin, partial stencils and physical speech windows."""

import sys
import unittest
from itertools import pairwise
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from course_fit import course_measure
from ear_panel_normals import panel_gradient
from lower_relief import relief_routes
from profile_normals import finish_falloff, profile_gradient
from surface_bands import _surface_links, surface_network
from surface_finish import finish_stencil
from wing_fit import wing_chart


class MouthWing(unittest.TestCase):
    def setUp(self):
        # Glue five square sectors by their spokes. Rays 0,1,2 are the
        # right, bottom and left axes; rays 3 and 4 divide the upper cap.
        names = {}

        def vertex(k, a, b):
            if a == 0:
                k, a, b = (k + 1) % 5, b, 0
            if a == b == 0:
                k = 0
            return names.setdefault((k, a, b), len(names))

        faces = [
            [vertex(k, x + i, y + j) for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]
            for k in range(5)
            for x in range(7)
            for y in range(7)
        ]
        order = np.random.default_rng(410).permutation(len(names))
        self.cells = order[faces]
        self.block = order[
            [
                [vertex(0, x, y) if x >= 0 else vertex(1, y, -x) for x in range(-4, 7)]
                for y in range(4, -1, -1)
            ]
        ]
        self.mouth = {"rim": np.full(34, -1), "inside": np.full(60, -1)}
        self.mouth["rim"][13:17] = self.block[:4, 5]
        self.mouth["inside"][[25, 37, 49, 59]] = self.block[:4, 6]
        self.course = {"inside": self.block[[2, 3, 3], [9, 8, 9]]}

    def chart(self, protected=()):
        paths = surface_network(self.cells, protected)[0]
        plans = {"mouth_ribbons": self.mouth, "cheek_course": self.course}
        return wing_chart(plans.__getitem__, self.cells, relief_routes(paths))[:3]

    def test_follow_both_banks_without_turning_through_a_five_way_pole(self):
        active, inside, grid = self.chart()
        np.testing.assert_array_equal(grid, self.block)
        np.testing.assert_array_equal(inside, self.block[1:4, 3:8].ravel())
        self.assertEqual(len(set(active)), 96)
        valence = np.bincount(self.cells.ravel())
        self.assertEqual(set(active[valence[active] == 5]), {grid[4, 4]})
        self.assertNotIn(grid[0, 9], active)

    def test_no_jump_across_protected_crossing_or_unrelated_lip(self):
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.chart([self.block[1, 4]])
        self.course["inside"][1] = self.block[1, 7]
        with self.assertRaisesRegex(ValueError, "chart"):
            self.chart()

    def test_missing_spoke_must_not_be_fitted_as_an_ordinary_grid(self):
        pole = self.block[4, 4]
        self.cells = np.delete(
            self.cells, np.flatnonzero((self.cells == pole).any(1))[-1], 0
        )
        with self.assertRaises(ValueError):
            self.chart()


class FinishStencil(unittest.TestCase):
    def test_include_opposite_triangle_across_stationary_edge(self):
        # Only the first half of the left quad touches the moving vertex.
        cells = np.array([[0, 1, 4, 3], [1, 2, 5, 4]])
        faces = np.array([[0, 1, 3], [3, 1, 4], [1, 2, 4], [2, 5, 4]])
        points = np.array([[x, y, 0.0] for y in range(2) for x in range(3)])
        free = np.array([0])
        motion = np.zeros_like(points)
        motion[0, 2] = 0.5
        groups, _, sample = finish_stencil(
            points,
            motion,
            faces,
            cells,
            np.array([[0, 1, 2]]),
            free,
            _surface_links,
            course_measure,
        )
        self.assertEqual([len(g) for g in groups], [1, 1, 1, 1])
        self.assertEqual(set(groups[3].flat), {0, 1, 3, 4})
        _, measure, support, _ = sample
        values = measure(np.zeros((2, 1, 3)))
        turn, fold = values[:2]
        self.assertAlmostEqual(turn[-1, 0], np.degrees(np.sqrt(2 - 2 / np.sqrt(1.25))))
        self.assertAlmostEqual(fold[-1, 0], np.degrees(np.sqrt(2 - 2 / np.sqrt(1.5))))
        np.testing.assert_allclose(support[0, 0], [0, 0, 1])
        np.testing.assert_allclose(
            support[-1, 0], [0.5 / np.sqrt(1.5), 0.5 / np.sqrt(1.5), 1 / np.sqrt(1.5)]
        )
        self.assertAlmostEqual(values[10][-1, 0], -1.0)
        self.assertAlmostEqual(values[11][-1, 0], np.sqrt(1.125))


class ShadingReference(unittest.TestCase):
    def test_arc_light_stops_before_the_remote_chart(self):
        # An extra triangle is spatially nearby but topologically detached.
        grid = np.arange(22).reshape(11, 2)
        faces = np.array(
            [t for (a, b), (c, d) in pairwise(grid) for t in ((a, b, c), (b, d, c))]
            + [(22, 23, 24)]
        )
        weights = finish_falloff(faces, 25, grid[0])
        np.testing.assert_array_equal(weights[grid[:2]], 1)
        np.testing.assert_array_equal(weights[16:], 0)
        self.assertTrue((np.diff(weights[grid[1:9]], axis=0) < 0).all())
        np.testing.assert_array_equal(weights[grid[:, 0]], weights[grid[:, 1]])
        np.testing.assert_array_equal(weights, finish_falloff(faces[::-1], 25, grid[0]))

    def test_slide_does_not_change_cheek_membership_or_freeze_the_derivatives(self):
        x = np.array([19.1, 21, 21, 19.1])
        p = np.column_stack((x, np.full(4, -83.0), [1551.0, 1551.0, 1553.0, 1553.0]))
        f = np.array([[0, 1, 2], [0, 2, 3]])
        source = np.tile([0.0, -1.0, 0.0], (4, 1))
        source[1] = [0.0, -np.sqrt(0.96), 0.2]
        after = p.copy()
        after[0, 0] = 18.75
        out, _ = profile_gradient(
            after,
            f,
            np.ones(2, int),
            source[f],
            set(),
            panel_gradient,
            set(),
            reference=p,
        )
        self.assertEqual(set(out), {0, 1, 2, 3})
        free = set(out)
        reference = panel_gradient(p, f, source, free)
        same = panel_gradient(p, f, source, free, reference=p)
        fresh = panel_gradient(after, f, source, free, reference=p)
        np.testing.assert_array_equal(reference[0], same[0])
        self.assertGreater(np.linalg.norm(fresh[0] - same[0]), 1e-4)

    def test_retension_does_not_rescale_a_distant_island(self):
        p = np.array([[0.0, 0.0, 0.0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
        points = np.vstack([p, p + [4, 0, 0]])
        f = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]])
        normals = np.tile([0.0, 0.0, 1.0], (8, 1))
        normals[[1, 5]] = [0.0, 0.6, 0.8]
        free = set(range(8))
        ref = panel_gradient(points, f, normals, free)
        trial = points.copy()
        trial[:4] *= 1.8
        moving = panel_gradient(trial, f, normals, free)
        fixed = panel_gradient(trial, f, normals, free, reference=points)
        self.assertGreater(np.linalg.norm(moving[4] - ref[4]), 1e-4)
        np.testing.assert_allclose(fixed[4], ref[4], atol=1e-14)
