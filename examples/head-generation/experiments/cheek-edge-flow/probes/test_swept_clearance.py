"""Regressions for the separating-axis certificate, independent of face data."""

import unittest

import numpy as np
from swept_clearance import certify


class SweptClearance(unittest.TestCase):
    def setUp(self):
        tri = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
        self.fixed = np.stack((tri, tri))[None]

    def test_swept_boxes_overlap_while_a_constant_offset_remains(self):
        moving = self.fixed.copy()
        moving[:, 1, :, 2] += 15
        result = certify(moving, moving + [0, 0, 0.6], 0.59)
        self.assertEqual(result["max_depth"], 0)

    def test_fast_crossing_between_samples_does_not_pass(self):
        moving = self.fixed.copy()
        moving[:, 0, :, 2] = -0.07
        moving[:, 1, :, 2] = 15
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            certify(self.fixed, moving, 0.001)

    def test_coplanar_oblique_edge_and_vertex_are_measured(self):
        # The nearest features are a vertex and the middle of the hypotenuse.
        other = self.fixed + [0.6, 0.6, 0]
        certify(self.fixed, other, 0.14)
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            certify(self.fixed, other, 0.142, depth=2)

    def test_diagonal_gap_is_already_certified_without_subdivision(self):
        # x + y of the translation stays at -2.5. A single oblique axis
        # separates the unit triangles by 1.5 / sqrt(2) for the whole sweep.
        other = self.fixed.copy()
        other[:, 0] += [-3, 0.5, 0]
        other[:, 1] += [1, -3.5, 0]
        self.assertEqual(certify(self.fixed, other, 0.5)["max_depth"], 0)

    def test_passing_a_corner_needs_different_separators_in_time(self):
        # The hull of both endpoints contains the fixed triangle, but no
        # single pose reaches it. x stays <= -0.75 in the first half, then
        # y stays <= -0.75. Different moving corners determine the extrema.
        other = self.fixed.copy()
        other[0, 0] = [[-1, 3, 0], [-4.5, -5.5, 0], [-6, -6, 0]]
        other[0, 1] = [[-5.5, -4.5, 0], [3, -1, 0], [-6, -6, 0]]
        with self.assertRaisesRegex(ValueError, "Uncertified"):
            certify(self.fixed, other, 0.5, depth=0)
        result = certify(self.fixed, other, 0.5)
        self.assertGreater(result["max_depth"], 0)


if __name__ == "__main__":
    unittest.main()
