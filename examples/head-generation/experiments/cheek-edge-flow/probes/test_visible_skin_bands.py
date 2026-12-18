"""Reference and authored skin must be compared in the same visible chart."""

import unittest

import numpy as np
from visible_skin_bands import distribution, fixed_turn, visible, window


class VisibleBands(unittest.TestCase):
    def test_nearest_skin_not_a_coincident_back_sheet_or_reversed_cap(self):
        front = np.array([[0, -4, 0], [2, -3, 0], [0, -2, 2]], float)
        p = np.vstack(
            (front, front + [0, 1, 0], front - [0, 2, 0], front.mean(0), [0, -4, 1])
        )
        triangles = np.array([[3, 4, 5], [0, 1, 2], [8, 7, 6]])
        np.testing.assert_array_equal(
            np.flatnonzero(visible(p, triangles)), [0, 1, 2, 9]
        )

    def test_span_follows_only_the_opposite_spoke_and_stops_at_a_pole(self):
        p = np.array(
            [
                [-2, 0, 0],
                [-1, 0, 0],
                [0, 0, 0],
                [0, 1, 0],
                [1, 1, 0],
                [0, 0, 1],
                [0, 2, 0],
            ],
            float,
        )
        paths = np.array([[0, 1, 2], [1, 2, 3], [2, 3, 4], [5, 3, 6]])
        turns = fixed_turn(p, paths, 2.0)
        self.assertAlmostEqual(turns[1], 45.0)
        self.assertEqual(distribution(turns)["count"], 1)
        self.assertTrue(np.isnan(fixed_turn(p, paths[:-2], 2.0)).all())
        self.assertAlmostEqual(fixed_turn(p, paths, 0.8)[1], 90.0)
        self.assertTrue(np.isnan(fixed_turn(p, paths, 2.01)).all())

    def test_windows_are_bilateral_and_half_open(self):
        p = np.array([[-2, 0, 5], [2, 1, 5], [-3, 1, 4], [2, 0, 6]])
        np.testing.assert_array_equal(window(p, (2, 3, 4, 6)), [1, 1, 0, 0])


if __name__ == "__main__":
    unittest.main()
