"""Topology, independent endpoints and corner strain of the two orbital banks."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from course_fit import course_measure
from lower_relief import relief_routes
from mouth_audit import frames
from orbital_balance import orbital_chart
from orbital_finish import orbital_controls, orbital_rim
from surface_bands import surface_network
from verify_lid_sweep import skin_pairs


class OrbitalChart(unittest.TestCase):
    def setUp(self):
        self.grid = x = np.random.default_rng(355).permutation(27 * 7).reshape(27, 7)
        cells = np.stack((x[:-1, :-1], x[:-1, 1:], x[1:, 1:], x[1:, :-1]), -1).reshape(
            -1, 4
        )
        self.hard = set(x[:, 0])
        self.paths = np.asarray(surface_network(cells.tolist(), self.hard)[0])
        self.rows = r = x[1:26, 2:5]
        self.prior = np.r_[r[:23, 0], r[:17, 1], r[2:8, 2]]

    def trace(self, *, step=(), locked=()):
        return orbital_chart(
            self.rows[:8],
            relief_routes(self.paths[::-1, ::-1]),
            self.hard,
            locked,
            step,
            self.prior[::-1],
        )

    def test_fixed_lash_landing_middle_and_nasal_exit(self):
        outside, inside = self.trace(step=self.rows[9:11], locked=self.grid[:, :2])
        a, b = outside[0], inside[0]
        np.testing.assert_array_equal(a, self.rows[:9])
        np.testing.assert_array_equal(b, self.rows[11:23])
        np.testing.assert_array_equal(outside[1], a[2:6, :2])
        np.testing.assert_array_equal(inside[1], b[5:11])
        np.testing.assert_array_equal(outside[2], self.grid[1:10, :6])
        np.testing.assert_array_equal(inside[2], self.grid[12:24, :6])
        np.testing.assert_array_equal(inside[3], self.rows[11:].T)
        self.assertFalse(np.isin(inside[3][:, -2:], np.r_[a, b]).any())

    def test_no_reuse_of_a_lock_earlier_handle_or_malar_port(self):
        for name, vertex in (("step", self.rows[2, 2]), ("locked", self.rows[22, 1])):
            with self.assertRaisesRegex(ValueError, "protected"):
                self.trace(**{name: [vertex]})
        self.prior[-1] = self.rows[12, 2]
        with self.assertRaisesRegex(ValueError, "Invalid"):
            self.trace()

    def test_no_shortcut_to_fixed_exit_after_last_blink_control(self):
        self.paths = self.paths[self.paths[:, 1] != self.rows[-2, 1]]
        with self.assertRaisesRegex(ValueError, "Broken"):
            self.trace()


class OrbitalEndpoints(unittest.TestCase):
    def setUp(self):
        self.p = np.array([[18.003, -44, 1613.001], [21, -48, 1620.002]], float)
        self.motion = np.array([[0.05, 0.025, 1.002], [0, 0, 0]])
        self.change = np.array(
            [[[0.2, -0.1, 0.011], [0.4, 0.1, 0.02]], [[0.04, 0.01, -0.09], [0, 0, 0]]]
        )

    @staticmethod
    def lift(v):
        return 0.02 * v[:, 0] + 0.001 * v[:, 2]

    def apply(self):
        return orbital_controls(
            self.p, self.motion, [0, 1], self.change, np.array([-1, 1, 1]), self.lift
        )

    def test_reflect_only_adjustment_and_cancel_new_rest_lift(self):
        p, offset, delta = self.apply()
        want = (self.p + [[-0.2, -0.1, 0.011], [-0.4, 0.1, 0.02]]) / 1000
        np.testing.assert_array_equal(p, want.astype(np.float32))
        result = offset.copy()
        result[:, 2] += self.lift(p)
        actual = (p + result).astype(np.float32).astype(float)
        goal = p + (self.motion + [[-0.04, 0.01, -0.09], [0, 0, 0]]) / 1000
        np.testing.assert_array_equal(actual, goal.astype(np.float32))
        np.testing.assert_array_equal(delta, (actual - p) * 1000 - self.motion)
        np.testing.assert_array_equal(p[1], actual[1])

    def test_refuse_new_stationary_motion_or_a_reversed_lid(self):
        self.change[1, 1, 0] = 0.01
        with self.assertRaisesRegex(ValueError, "Unstable"):
            self.apply()
        self.change[1, 1, 0] = 0
        self.motion[0, 2] = 0.03
        with self.assertRaisesRegex(ValueError, "Unstable"):
            self.apply()


class OrbitalNormalRing(unittest.TestCase):
    def setUp(self):
        self.faces = np.array([[0, 1, 2], [2, 1, 3], [0, 2, 4]])
        self.saved = np.tile([0.0, 0.0, 1.0], (9, 1))
        self.corners = list(map(tuple, self.saved))
        self.corners[0] = self.corners[6] = (0.45, 0.0, 0.9)
        self.corners[1] = self.corners[4] = (0.001, 0.0, 1.0)
        self.corners[2] = self.corners[3] = self.corners[7] = (0.00005, 0.0, 1.0)

    def run_calibration(self, hard):
        def trial(goal, faces, rim, decode):
            np.testing.assert_array_equal(rim, [1, 2, 4])
            # The second fan's re-encoding is worse on one of its loops.
            goal[2] = goal[3] = goal[7] = (0.0001, 0.0, 1.0)
            return goal, {}

        return orbital_rim(
            self.corners,
            self.saved,
            self.faces,
            np.ones(3, bool),
            [0],
            hard,
            np.array,
            trial,
        )

    def test_choose_each_complete_fan_once_including_its_outermost_triangle(self):
        start = self.corners.copy()
        proof = self.run_calibration(set())
        self.assertEqual(proof["adjusted"], 1)
        self.assertEqual(proof["peak_chord"], [0.001, 0.00005])
        for i, value in enumerate(self.corners):
            expected = (0.0, 0.0, 1.0) if i in (1, 4) else start[i]
            self.assertEqual(value, expected)

    def test_split_fans_and_locked_neighbors_do_not_get_reencoded(self):
        with self.assertRaisesRegex(ValueError, "protected"):
            self.run_calibration({4})
        self.saved[4, 0] = 0.001
        with self.assertRaisesRegex(ValueError, "Split"):
            self.run_calibration(set())


class OrbitalGauge(unittest.TestCase):
    def test_distinguish_incident_edges_and_preserve_four_derivatives(self):
        p = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
        m = np.zeros_like(p)
        m[2, 0] = -0.4
        cells = np.array([[0, 1, 2, 3]])
        faces = np.array([[0, 1, 2], [0, 2, 3]])
        args = (
            p,
            m,
            np.arange(4),
            np.array([[0, 1, 2]]),
            cells,
            faces,
            faces[None],
            faces,
            [0, 1],
        )

        def evaluate(**kw):
            return course_measure(*args, **kw)[1](np.zeros((2, 4, 3)))

        prior = evaluate()
        full = evaluate(extended=True, gauge=True)
        small = evaluate(extended=True, gauge=np.array([True, False, False, False]))
        self.assertEqual((len(prior), len(full)), (10, 15))
        for a, b in zip(prior, full[:10], strict=True):
            np.testing.assert_array_equal(a, b)
        self.assertAlmostEqual(-full[13].item(), 0.6)
        self.assertAlmostEqual(-small[13].item(), 1)
        transform = np.linalg.inv(np.linalg.qr(frames(p, cells))[1])
        target = np.linalg.svd(frames(p + m, cells) @ transform, compute_uv=False)
        corners = target[0, 1:, -1]
        np.testing.assert_allclose(-full[14][0, :, 0], corners, atol=1e-8)
        self.assertAlmostEqual(-full[12].item(), corners.mean())
        self.assertAlmostEqual(-full[6].item(), corners.min())

    def test_near_zero_speech_is_a_reserve_not_a_waiver(self):
        p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
        d = SimpleNamespace(
            faces=np.arange(6).reshape(2, 3),
            tags=np.array([1, 1]),
            moves=np.zeros((3, 6, 3)),
            points=np.vstack((p, p + [0, 0, 0.4003])),
        )
        d.moves[0, :3, 2] = 0.0002
        d.moves[2, 3:, 2] = -0.00015
        with self.assertRaises(AssertionError):
            skin_pairs(d, d.faces[:1], -1, 0.4)
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            skin_pairs(d, d.faces[:1], -1, 0.4, patch_slack=0.00025)


if __name__ == "__main__":
    unittest.main()
