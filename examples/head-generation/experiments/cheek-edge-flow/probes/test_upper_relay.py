"""The upper lid chart must survive renumbering, not a missing or crossed rail."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lower_relief import relief_routes
from orbital_finish import orbital_controls
from upper_relay import relay_handles, relay_stations


class UpperRelay(unittest.TestCase):
    def setUp(self):
        self.posts = g = np.random.default_rng(873).permutation(55).reshape(11, 5)
        self.paths = [
            triple for line in (*g, *g.T) for triple in zip(line, line[1:], line[2:])
        ]
        self.wedge = np.r_[g[8:3:-1, 1:3].ravel(), g[3:1:-1, 1]]

    def test_follow_both_directions_without_moving_first_or_last_rails(self):
        g = self.posts
        follow = relief_routes(self.paths[::-1])
        ids = relay_stations(self.wedge, follow, set(g[:, 0]), g[:, 4])
        np.testing.assert_array_equal(ids.reshape(11, 3), g[:, 1:4])
        for hard, protected in (({g[0, 3]}, ()), (set(), [g[10, 2]])):
            with self.assertRaisesRegex(ValueError, "Protected"):
                relay_stations(self.wedge, follow, hard, protected)

    def test_reject_broken_line_or_wrong_wedge(self):
        g = self.posts
        paths = [t for t in self.paths if t[1] != g[5, 3]]
        with self.assertRaisesRegex(ValueError, "continuation"):
            relay_stations(self.wedge, relief_routes(paths), set(), ())
        self.wedge[-1] = g[0, 0]
        with self.assertRaisesRegex(ValueError, "wedge"):
            relay_stations(self.wedge, relief_routes(self.paths), set(), ())

    def test_no_new_blink_support_and_float32_endpoints(self):
        p = np.tile([-24.0, -72.0, 1650.0], (33, 1))
        p[:, 0] -= np.repeat(np.arange(11), 3)
        motion = np.zeros_like(p)
        for k, first in enumerate((2, 4, 6)):
            motion.reshape(11, 3, 3)[first:, k, 2] = -1.5
        live = motion.any(1)
        change = relay_handles(p, motion)
        for sign in (-1, 1):
            mirror = [-sign, 1, 1]
            coords, offsets, delta = orbital_controls(
                p * mirror,
                motion,
                np.arange(33),
                change,
                mirror,
                lambda a: a[:, 0] / 10,
                upper=True,
            )
            offsets[:, 2] += coords[:, 0] / 10
            end = (coords + offsets).astype(np.float32).astype(float)
            np.testing.assert_array_equal(end[~live], coords[~live])
            np.testing.assert_array_equal(delta.any(1), live)
            self.assertTrue((end[live, 2] < coords[live, 2]).all())
            self.assertLess(
                np.linalg.norm(end * 1000 - p * mirror - motion, axis=1).max(), 0.25
            )
        motion[0, 2] = -1e-8
        with self.assertRaisesRegex(ValueError, "blink field"):
            relay_handles(p, motion)
