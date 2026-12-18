"""Permuted cheek ports, local differentiation and a crossing between sampled keys."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cheek_course import course_topology
from course_audit import shading_limits
from course_fit import course_descent, course_directions
from course_transfer import course_guard
from field_intersections import SAMPLES
from surface_bands import _surface_descent, surface_network
from verify_cheek_course import check_pairs, speech_clearance


class CourseTopology(unittest.TestCase):
    def setUp(self):
        order = np.random.default_rng(814).permutation(80).reshape(10, 8)
        grid = np.stack(
            (order[:-1, :-1], order[1:, :-1], order[1:, 1:], order[:-1, 1:]), -1
        )
        self.good = grid.reshape(-1, 4).copy()
        self.replace = grid[3:6, 3].copy()
        (a, b), (c, d), (e, f), (g, h) = order[3:7, 3:5]
        self.inside = np.array([a, c, e, d, f, h])
        self.old = np.array([[f, d, b, a], [c, e, g, h], [f, a, c, h]])
        grid[3:6, 3] = self.old
        self.cells = grid.reshape(-1, 4)
        self.faces = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        self.paths = np.asarray(surface_network(self.cells)[0])

    def build(self, faces, hard=()):
        return course_topology(
            self.cells,
            faces,
            self.old,
            self.replace,
            self.inside,
            self.paths,
            set(hard),
            surface_network,
        )

    def test_restores_eight_stations_on_either_winding_without_changing_rim(self):
        for sign in (-1, 1):
            faces = self.faces[:, ::sign]
            grid, paths, old, new, result = self.build(faces)
            np.testing.assert_array_equal(grid, self.good)
            np.testing.assert_array_equal(paths, surface_network(self.good)[0])
            self.assertEqual(len(result), len(faces))
            self.assertEqual(len(paths), len(self.paths) + 8)
            self.assertEqual(set(old.flat), set(new.flat))
            self.assertEqual(len(np.unique(new)), 8)
            self.assertTrue((np.bincount(grid.ravel())[self.inside] == 4).all())

    def test_a_crease_cannot_become_a_through_station(self):
        with self.assertRaisesRegex(ValueError, "crossings"):
            self.build(self.faces, self.inside)

    def test_check_actual_export_split_not_just_quad_record(self):
        missing = np.flatnonzero(np.isin(self.faces, self.old[0]).all(1))[0]
        with self.assertRaisesRegex(ValueError, "source triangles"):
            self.build(np.delete(self.faces, missing, axis=0))

    def test_a_zero_update_cannot_be_accepted_as_redistribution(self):
        x = np.indices((10, 8)).reshape(2, -1).T
        p = np.zeros((80, 3))
        p[np.random.default_rng(814).permutation(80), :2] = x
        data = p, np.zeros_like(p), self.good, np.array(surface_network(self.good)[0])
        with self.assertRaisesRegex(ValueError, "Unstable"):
            course_guard(data, data, self.inside, self.inside)


class CourseShading(unittest.TestCase):
    def setUp(self):
        self.faces = np.arange(27).reshape(9, 3)
        self.mesh = SimpleNamespace(
            points=np.zeros((27, 3)), faces=self.faces, hard={2}
        )
        self.tags = np.array([1, 2, 1, 1, 1, 1, 1, 1, 9])
        self.delta = np.zeros((9, 3, 12))

    def check(self):
        return shading_limits(self.mesh, [0], self.faces, self.tags, self.delta)

    def test_nearby_crease_and_non_skin_must_be_identical(self):
        for i, j in ((0, 2), (-1, 0)):
            self.delta.fill(0)
            self.delta[i, j, 0] = 1e-9
            with self.assertRaises(AssertionError):
                self.check()

    def test_use_posed_sum_and_bound_the_distant_field(self):
        self.delta[0, 1, 0] = 0.007
        self.check()
        self.delta[0, 1, 3] = 0.007
        with self.assertRaises(AssertionError):
            self.check()
        self.delta.fill(0)
        self.delta[2, 0, 2] = 0.0002
        with self.assertRaises(AssertionError):
            self.check()


class CourseFit(unittest.TestCase):
    def test_skip_only_identically_zero_blink_colours(self):
        free = np.array([4, 3, 7, 0, 1])
        paths = np.array([[4, 3, 7], [4, 7, 1], [0, 3, 7]])
        moving = np.array([True, False, False, True, False])

        def solve(mask):
            calls = 0

            def measure(q, _):
                nonlocal calls
                calls += 1
                x = q.copy()
                x[1, ~moving] = 0
                p = np.zeros((8, 3))
                p[free] = x[0] + 0.71 * x[1]
                u = p[paths]
                bend = u[:, 0] + u[:, 2] - 2 * u[:, 1]
                return [
                    (bend + np.arange(3)[:, None] + 1.2).T.ravel(),
                    (x[0] - 0.37 * x[1] + 1).T.ravel(),
                ]

            y = course_descent(
                measure,
                free,
                (paths, free),
                _surface_descent,
                course_directions,
                4,
                moving=mask,
            )
            return y, calls

        a, cost = solve(None)
        b, reduced = solve(moving)
        np.testing.assert_array_equal(a, b)
        self.assertLess(reduced, cost)
        self.assertTrue(b[1, moving].any())
        self.assertFalse(b[1, ~moving].any())

    def test_coloured_derivatives_match_individual_rest_and_speech_perturbations(self):
        free = np.array([7, 3, 1, 9, 4, 0, 6])
        edges = np.array([[7, 3, 4], [1, 3, 5], [6, 9, 1], [9, 0, 2]])
        hinges = np.array([[[1, 9, 6], [9, 6, 0]], [[4, 3, 7], [4, 7, 5]]])
        rng = np.random.default_rng(12)
        x = rng.random((2, len(free), 3))

        def evaluate(candidate):
            full = np.zeros((10, 3))
            full[free] = candidate[0] + 0.37 * candidate[1]
            return np.r_[
                np.sin(full[edges]).sum((1, 2)),
                np.linalg.norm(full[edges].sum(1), axis=1),
                (full[hinges] ** 2).sum((1, 2, 3)),
                candidate[1].sum(1),
            ]

        directions, batch, owner, row = course_directions(
            free, [edges, hinges, free], [8, 2, len(free)]
        )
        self.assertLess(len(directions), x.size)
        base = evaluate(x)
        delta = np.array([evaluate(x + h) - base for h in directions])
        colored = np.zeros((x.size, len(base)))
        colored[owner, row] = delta[batch, row]
        expected = np.array(
            [evaluate(x + h.reshape(x.shape) * 1e-5) - base for h in np.eye(x.size)]
        )
        np.testing.assert_allclose(colored, expected, rtol=0, atol=1e-14)

    def test_continuous_speech_rejects_an_in_between_collision(self):
        tri = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
        d = SimpleNamespace(
            faces=np.arange(6).reshape(2, 3),
            moves=np.zeros((3, 6, 3)),
            points=np.vstack([tri, tri + [0, 0, -0.175]]),
        )
        d.moves[0, 3:, 2] = 11
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            speech_clearance(d, d.faces[:1], 0.001)

    def test_pairs_can_be_reordered_but_not_substituted(self):
        a = SimpleNamespace(faces=np.arange(9).reshape(3, 3), sha256="a" * 64)
        b = SimpleNamespace(faces=a.faces[::-1, ::-1], sha256="b" * 64)

        def sample(i, j):
            return [
                {"pairs": [[i, j]], "total": 1, "field": 0, "weights": list(w)}
                for w in SAMPLES
            ]

        self.assertEqual(len(set(SAMPLES)), 19)
        data = {
            "base": sample(0, 1),
            "trial": sample(1, 2),
            "sha256": [a.sha256, b.sha256],
        }
        check_pairs(a, b, data)
        for patch in (
            {"sha256": [b.sha256, a.sha256]},
            {"trial": sample(0, 2)},
            {"trial": sample(-2, 2)},
            {"trial": sample(1, 3)},
            {"trial": sample(1, 2)[:-1]},
            {"base": data["base"][:1] * 19, "trial": data["trial"][:1] * 19},
        ):
            with self.assertRaises((AssertionError, ValueError)):
                check_pairs(a, b, {**data, **patch})
        for fault in ({"total": 0}, {"total": 2, "pairs": [[1, 2], [1, 2]]}):
            trial = sample(1, 2)
            trial[1].update(fault)
            with self.assertRaises(AssertionError):
                check_pairs(a, b, {**data, "trial": trial})


if __name__ == "__main__":
    unittest.main()
