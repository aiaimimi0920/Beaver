"""Unequal arc sizes, crossed supports and a small synthetic pole chart."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arc_windows import arc_windows
from course_fit import course_directions
from lower_arc import arc_chart
from lower_relief import relief_routes
from physical_turn import arc_turns


class PhysicalWindows(unittest.TestCase):
    def setUp(self):
        points = np.array(
            [
                [0, 0, 0],
                [4, 0, 0.7],
                [7, 1, 1],
                [9, 4, 0],
                [11, 8, 2],
                [12, 12, 2],
                [13, 16, 2],
                [1, 6, 0],
                [7, 7, 0.2],
                [18, 10, 2],
            ],
            float,
        )
        self.lines = (
            np.array([[0, 1, 2, 3, 4, 5, 6], [6, 5, 4, 3, 2, 1, 0]]),
            np.array([[7, 8, 3, 9]]),
        )
        self.free = np.array([4, 1, 8, 3, 9])
        self.weights = np.array([0, 0.31, 1.0])[:, None, None]
        self.points = points
        self.key = np.random.default_rng(42).normal(size=points.shape) * 0.21
        self.rows, self.measure = arc_windows(
            points, self.key, self.weights, self.free, self.lines
        )

    def test_three_endpoints_and_padded_final_event_match_direct_interpolation(self):
        motion = self.weights * self.key[self.free] * 0.6
        actual = self.measure(motion)
        for t in range(3):
            p = self.points + self.weights[t] * self.key
            p[self.free] += motion[t]
            expected = np.vstack(
                [arc_turns(p, g, (2, 4, 6), 2, knots=True) for g in self.lines]
            )
            chord = np.degrees(2 * np.sin(np.radians(expected) / 2))
            np.testing.assert_allclose(actual[t].T, chord, atol=1e-10)
            np.testing.assert_allclose(actual[t, :, 0], actual[t, :, 1], atol=1e-10)

    def test_wide_window_uses_true_end_of_every_shorter_curve(self):
        spans = (2, 4, 6, 8)
        _, measure = arc_windows(
            self.points, self.key, self.weights, self.free, self.lines, spans=spans
        )
        motion = self.weights * self.key[self.free] * 0.3
        for i, result in enumerate(measure(motion)):
            p = self.points + self.weights[i] * self.key
            p[self.free] += motion[i]
            expected = np.vstack(
                [arc_turns(p, r, spans, 2, knots=True) for r in self.lines]
            )
            chord = np.degrees(2 * np.sin(np.radians(expected) / 2))
            np.testing.assert_allclose(result.T, chord, atol=1e-10)
        # The same curves can satisfy a 6 mm window but not an 8 mm one.
        _, longer = arc_windows(
            self.points * 0.78,
            self.key,
            self.weights,
            self.free,
            self.lines,
            spans=spans,
        )
        with self.assertRaisesRegex(ValueError, "incomplete"):
            longer(motion)

    def test_sparse_derivatives_include_whole_crossing_paths_and_bank_average(self):
        free = self.free
        sets = (self.rows, np.array([[4, 1, 3, -1], [8, 3, 9, 7]]))
        sample = np.zeros((2, len(free), 3))

        def evaluate(x):
            motion = x[0] + self.weights * x[1]
            score = self.measure(motion)
            rms = np.sqrt(
                np.mean(motion[:, [[0, 1, 3], [2, 3, 4]], :] ** 2, axis=(2, 3)) + 1e-11
            )
            return score.ravel(), rms.ravel()

        reference = evaluate(sample)
        dirs, hues, owner, row = course_directions(
            free, sets, [v.size for v in reference]
        )
        base = np.concatenate(reference)
        shrink = np.array([np.concatenate(evaluate(q)) - base for q in dirs])
        jac = np.zeros((sample.size, len(base)))
        jac[owner, row] = shrink[hues, row]
        exact = [
            np.concatenate(evaluate(x.reshape(sample.shape))) - base
            for x in np.eye(sample.size) * 1e-5
        ]
        np.testing.assert_allclose(jac, exact, atol=1e-12)

    def test_no_borrowing_distance_from_next_path(self):
        for factor in (0.0, 0.3, 10.0):
            _, f = arc_windows(
                self.points * factor, self.key, self.weights, self.free, self.lines
            )
            with self.assertRaisesRegex(ValueError, "incomplete"):
                f(np.zeros((len(self.weights), len(self.free), 3)))


class LowerPorts(unittest.TestCase):
    def setUp(self):
        # The two corner fans, not production mesh IDs. Only the faces
        # at the seven plus four pins are required to test the junctions.
        order = np.random.default_rng(427).permutation(300)
        grid = order[:30].reshape(5, 6)
        rim = order[30:64].copy()
        nodes = order[64:124].copy()
        rim[22] = grid[0, 4]
        end, back, heel, pivot, foot = order[124:129]
        flank, corner, top = grid[1:4, 0]
        a, b, c, d, e = rim[22:27]
        faces = [
            [grid[i, j], grid[i, j + 1], grid[i + 1, j + 1], grid[i + 1, j]]
            for i in range(4)
            for j in range(5)
        ]
        x, y, z, w, v = order[129:134]
        faces += [
            [end, flank, corner, top],
            [end, top, grid[4, 0], back],
            [end, back, x, y],
            [end, y, z, w],
            [end, w, grid[0, 0], flank],
            [c, b, heel, pivot],
            [foot, d, c, pivot],
            [b, a, grid[0, 3], heel],
            [b, nodes[54], grid[0, 5], a],
            [nodes[54], b, c, nodes[53]],
            [c, d, nodes[52], nodes[53]],
            [d, e, nodes[51], nodes[52]],
            [e, d, foot, v],
            [heel, grid[0, 3], grid[0, 2], order[134]],
            [heel, order[134], order[135], pivot],
            [pivot, order[135], order[136], order[137]],
            [pivot, order[137], v, foot],
        ]
        self.cells = np.array(faces)
        self.plans = {
            "mouth_ribbons": {"rim": rim, "inside": nodes},
            "lip_transitions": {"core": grid},
            "sleeves": {"rails": order[140:173].reshape(3, 11).copy()},
            "chin_entry": {"grid": order[174:194]},
            "cheek_course": {"inside": [], "active": []},
            "jaw_spacing": {"active": []},
            "upper_wing": {"active": []},
        }
        paths = [[*r, t] for r, t in zip(grid[:4], order[195:199], strict=True)]
        paths += [
            [s, *r, t]
            for s, r, t in zip(
                [order[199], order[200], heel, b],
                grid[:, 1:5].T,
                order[201:205],
                strict=True,
            )
        ]
        paths += [
            [e, d, c, *paths[-1]],
            [order[200], heel, b, nodes[54], *order[205:209]],
            [order[209], foot, d, nodes[52], *order[210:214]],
        ]
        self.triples = np.array(
            [line[j : j + 3] for line in paths for j in range(len(line) - 2)]
        )

    def test_permutation_and_locked_chin(self):
        follow = relief_routes(self.triples)
        active, _, _, (_, lines) = arc_chart(self.plans.__getitem__, self.cells, follow)
        self.assertEqual(len(set(active)), 45)
        self.assertEqual([len(g) for g in lines], [4, 4, 1, 2])
        for plan, name in [("sleeves", "rails"), ("chin_entry", "grid")]:
            data = self.plans[plan][name].ravel()
            old = data[0]
            data[0] = active[-1]
            with self.assertRaisesRegex(ValueError, "protected"):
                arc_chart(self.plans.__getitem__, self.cells, follow)
            data[0] = old

    def test_missing_lip_spoke_fails_instead_of_crossing_pole(self):
        with self.assertRaisesRegex(ValueError, "continuation"):
            arc_chart(
                self.plans.__getitem__, self.cells, relief_routes(self.triples[:-1])
            )
