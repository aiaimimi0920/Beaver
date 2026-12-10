"""Regression of the bounded lower-face template, independent of any asset."""

import math
import unittest

from source_chin_loft import CHIN_SECTION_FIELDS, chin_section_weight, mouth_pose_margin

class Vec(tuple):
    def __sub__(self, other):
        return Vec(a-b for a,b in zip(self,other))

    def __add__(self, other):
        return Vec(a+b for a,b in zip(self,other))

    def cross(self, other):
        a,b,c = self
        x,y,z = other
        return Vec((b*z-c*y, c*x-a*z, a*y-b*x))

    def dot(self, other):
        return sum(a*b for a,b in zip(self,other))

    @property
    def length_squared(self):
        return self.dot(self)


class ChinSectionTests(unittest.TestCase):
    def test_pins_center_fold_rear_border_mouth_and_upper_face(self):
        for p in ((0, .08, .10, .12), (.13, .08, .10, 0), (.06, -.01, .15, .12),
                  (.13, .32, .10, .12), (.13, .08, .31, .12)):
            self.assertEqual(chin_section_weight(*p), 0.0)

    def test_scope_and_transition_are_bounded(self):
        self.assertAlmostEqual(chin_section_weight(.14, .10, .10, .12), 1.0)
        weights = [chin_section_weight(.14, .10, .10, i / 1000) for i in range(60)]
        self.assertEqual(weights, sorted(weights))
        self.assertEqual(weights[0], 0.0)
        self.assertEqual(weights[-1], 1.0)
        self.assertLess(max(b-a for a,b in zip(weights, weights[1:])), .040)

    def test_compact_template_has_only_normalized_finite_parameters(self):
        self.assertEqual(len(CHIN_SECTION_FIELDS), 4)
        for field in CHIN_SECTION_FIELDS:
            self.assertEqual([len(axis) for axis in field], [64] * 3)
            self.assertTrue(all(math.isfinite(a) and abs(a) < .20 for axis in field for a in axis))

    def test_motion_checks_the_interior_even_when_both_endpoints_are_valid(self):
        a = Vec((0,0,0))
        b = Vec((1,0,0))
        c = Vec((0,1,0))
        self.assertEqual(mouth_pose_margin(a,b,c,a,a,a), 1.0)
        self.assertEqual(mouth_pose_margin(a,b,c,a,Vec((-2,0,0)),Vec((0,-2,0))), 0.0)



if __name__ == "__main__":
    unittest.main()
