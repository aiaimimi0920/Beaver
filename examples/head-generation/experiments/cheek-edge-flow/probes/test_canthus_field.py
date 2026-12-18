"""Traceability, contact protection and physical sampling for the orbital return."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from canthus_field import canthus_arcs, canthus_domain, canthus_strain, fair_canthus
from chin_finish import finish_return
from surface_bands import _surface_links, surface_network

from physical_turn import arc_turns


class OrbitalReturn(unittest.TestCase):
    def setUp(self):
        ids = np.random.default_rng(413).permutation(49).reshape(7, 7)
        self.hard = set(ids[:, [0, -1]].flat)
        self.cells = np.stack(
            (ids[:-1, :-1], ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1]), -1
        ).reshape(-1, 4)
        self.paths = np.array(surface_network(self.cells.tolist(), self.hard)[0])
        self.rows = ids[1:-1]
        self.orbit = {
            "strip": self.rows[:, 1:5].tolist(),
            "locked": [*self.rows[:, 1], self.rows[-1, 2]],
        }
        self.points = np.zeros((49, 3))
        self.points[ids, :2] = np.indices(ids.shape).transpose(1, 2, 0) * 4
        self.points[ids[:, 2], 2] = 0.9

    def trace(self, paths):
        return canthus_domain(self.orbit, paths, self.hard)

    def test_follow_each_line_without_moving_either_contact_or_tail(self):
        rows, free = self.trace(self.paths[::-1, ::-1])
        np.testing.assert_array_equal(rows, self.rows)
        self.assertEqual(len(free), 16)
        self.assertFalse(set(free).intersection(self.orbit["locked"]))
        self.assertFalse(np.isin(self.rows[-1], free).any())
        self.orbit["locked"].append(free[0])
        with self.assertRaisesRegex(ValueError, "Protected"):
            self.trace(self.paths)

    def test_missing_or_ambiguous_continuation_is_not_filled_by_proximity(self):
        keep = self.paths[:, 1] != self.rows[1, 4]
        with self.assertRaisesRegex(ValueError, "Broken"):
            self.trace(self.paths[keep])
        a, b = self.rows[2, :2]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.trace(np.vstack((self.paths, [a, b, self.rows[3, 2]])))
        self.hard.remove(self.rows[2, -1])
        with self.assertRaisesRegex(ValueError, "Protected"):
            self.trace(self.paths)

    def test_failed_or_moving_return_cannot_write_back(self):
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        motion = np.zeros_like(self.points)
        original = self.points.copy()

        def run(blink):
            fair_canthus(
                self.points,
                motion,
                triangles,
                self.cells,
                self.paths,
                self.orbit,
                self.hard,
                blink,
                _surface_links,
                lambda _, shape, n: (np.zeros(shape),),
            )

        # A microscopic tail on a nonzero coordinate is rounded away in
        # the real keys. Let it reach the deliberate zero-step failure.
        motion[self.rows[1, 3], 0] = 4e-17
        with self.assertRaisesRegex(ValueError, "Unstable"):
            run(lambda p: 0.0)
        with self.assertRaisesRegex(ValueError, "moving"):
            run(lambda p: 0.01 * p[2])
        motion[self.rows[1, 3], 0] = 0.01
        with self.assertRaisesRegex(ValueError, "moving"):
            run(lambda p: 0.0)
        np.testing.assert_array_equal(self.points, original)
        self.assertNotIn("canthus", self.orbit)

    def test_window_samples_real_knots_not_subdivision_or_nearest_point(self):
        p = np.array([[0, 0, 0], [3, 0, 0], [3, 0, 6], [3, 0, 10]], float)
        lines = np.arange(4)[None]
        # With two uniform centers, neither lies on the right-angle corner.
        self.assertLess(arc_turns(p, lines, (2,), 2).item(), 90)
        scores = arc_turns(p, lines, (1, 2, 3), 2, knots=True)
        np.testing.assert_allclose(scores, 90)
        np.testing.assert_allclose(canthus_arcs(p[lines], (1, 2, 3)), scores)
        np.testing.assert_allclose(canthus_arcs(p[lines[:, ::-1]], (1, 2, 3)), scores)
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            canthus_arcs(p[lines], (7,))
        p[2] = p[1]
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            canthus_arcs(p[lines], (2,))

    def test_strain_uses_the_rest_metric_under_shear_and_rotation(self):
        rest = np.array([[0, 0], [3, 0], [3, 2], [0, 2]], float)
        poses = np.stack((rest, rest * [1.4, 0.8], rest @ [[1, 1], [0, 1]]))
        phi = (1 + np.sqrt(5)) / 2
        expected = [[1.4, -0.8, 1.4, -0.8], [phi, -1 / phi, phi, -1 / phi]]
        xyz = np.stack([poses[..., 0], poses[..., 1], np.zeros((3, 4))], -1)
        rotation = np.linalg.qr(np.random.default_rng(42).normal(size=(3, 3, 3)))[0]
        np.testing.assert_allclose(canthus_strain(xyz @ rotation + 6), expected)


class UndersideReturn(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"side": s, "arc": [0, *range(n, n + 9)]} for s, n in [(-1, 1), (1, 10)]
        ]
        line = np.arange(1, 10)[:, None] * [4, 1, 2]
        self.p = np.vstack(([0, 0, 0], line * [-1, 1, 1], line)).astype(float)
        self.motion = np.zeros_like(self.p)

    def test_only_the_six_short_intervals_can_move_per_side(self):
        original = self.p.copy()
        ids = finish_return(self.p, self.motion, self.rows, {0})
        changed = np.flatnonzero((self.p != original).any(1))
        np.testing.assert_array_equal(changed, ids)
        np.testing.assert_array_equal(changed, np.r_[1:7, 10:16])
        np.testing.assert_array_equal(self.p[1:10] * [-1, 1, 1], self.p[10:])

    def test_bad_second_side_or_open_pose_cannot_partially_write(self):
        original = self.p.copy()
        with self.assertRaisesRegex(ValueError, "Protected"):
            finish_return(self.p, self.motion, self.rows, {0, 14})
        self.motion[14, 2] = -3
        with self.assertRaisesRegex(ValueError, "Reversing"):
            finish_return(self.p, self.motion, self.rows, {0})
        np.testing.assert_array_equal(self.p, original)
        self.assertTrue(all("trim" not in row for row in self.rows))


if __name__ == "__main__":
    unittest.main()
