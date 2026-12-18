"""Focused tests of source field without Blender or a reference asset."""

import math
import unittest

from nasal_profile_coupled import _profile, coupled_profile_delta, transport_normal


class CoupledProfile(unittest.TestCase):
    A = 1.5901148319
    OPT = (0.00285, 0.00042, 0.00165)

    def sample(self, x, offset):
        return _profile(x, self.A + offset, self.A, *self.OPT)

    def test_scope_and_mirrored_profile(self):
        for z in (-0.026, 0.023):
            self.assertEqual(self.sample(0, z), (0.0,) * 6)
        self.assertEqual(self.sample(0.02001, 0), (0.0,) * 6)
        for x in (0.001, 0.006, 0.013, 0.017):
            for z in (-0.020, -0.015, -0.008, 0, 0.009, 0.019):
                a = self.sample(x, z)
                b = self.sample(-x, z)
                self.assertEqual(a[:2], b[:2])
                self.assertEqual(a[2], -b[2])
                self.assertEqual(a[4], -b[4])

    def test_apex_and_lower_turn_are_distinct(self):
        self.assertEqual(
            coupled_profile_delta(0, self.A, self.A), (-self.OPT[1], self.OPT[0])
        )
        center = self.sample(0, -0.0154)
        self.assertGreater(center[0], 0.0014)
        self.assertLess(abs(self.sample(0, -0.024)[0]), 0.0002)
        self.assertLess(center[1], self.OPT[0])

    def test_derivatives_and_positive_jacobian(self):
        eps = 1.0e-7
        for ix in range(-19, 20):
            for iz in range(-25, 23):
                x, z = ix / 1000, iz / 1000
                _, _, yx, yz, zx, zz = self.sample(x, z)
                self.assertGreater(1.0 + zz, 0.75)
                for axis in (0, 1):
                    f1 = self.sample(
                        x - (eps if not axis else 0), z - (eps if axis else 0)
                    )
                    f2 = self.sample(
                        x + (eps if not axis else 0), z + (eps if axis else 0)
                    )
                    self.assertAlmostEqual(
                        (f2[0] - f1[0]) / (2 * eps), (yx, yz)[axis], places=6
                    )
                    self.assertAlmostEqual(
                        (f2[1] - f1[1]) / (2 * eps), (zx, zz)[axis], places=6
                    )

    def test_transformed_normal_is_perpendicular_to_mapped_tangents(self):
        for x, z in ((0, -0.02), (0.010, -0.014), (-0.01, 0.007), (0, 0)):
            ax, az, bx, bz = self.sample(x, z)[2:]
            old = (0.6, 0, 0.8)
            N = transport_normal(old, (ax, az, bx, bz))
            tangent1 = (0, 1, 0)
            tangent2 = (0.8, 0.8 * ax - 0.6 * az, 0.8 * bx - 0.6 * (1 + bz))
            self.assertAlmostEqual(sum(i * j for i, j in zip(N, tangent1)), 0)
            self.assertAlmostEqual(sum(i * j for i, j in zip(N, tangent2)), 0)
            self.assertAlmostEqual(math.hypot(*N), 1)
            left = transport_normal((-0.4, -0.5, 0.7), self.sample(0, z)[2:])
            right = transport_normal((0.4, -0.5, 0.7), self.sample(0, z)[2:])
            self.assertEqual(left[0], -right[0])
            self.assertEqual(left[1:], right[1:])


if __name__ == "__main__":
    unittest.main()
