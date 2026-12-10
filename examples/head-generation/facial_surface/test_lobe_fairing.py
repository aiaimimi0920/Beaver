import unittest

import numpy as np

from source_lobe_fairing import solve_rim_fairing


class LobeFairingTests(unittest.TestCase):
    def test_soft_corner_fit_leaves_frozen_vertices_exact(self):
        points = np.array([[0., 0., 0.], [5., 0., 0.], [0., 5., 0.], [5., 5., 0.]])
        before = points.copy()
        faces = np.array([[0, 1, 2], [1, 3, 2]])
        fold_pairs = np.array([[0, 1]])
        edges = np.array([[1, 3], [2, 3]])
        open_mouth = np.zeros_like(points)
        open_mouth[1, 2] = .1
        fixed, free = np.array([0, 1, 2]), np.array([3])
        aim = np.array([[0., -2., 1.]])
        a = solve_rim_fairing(points, faces, fold_pairs, edges, free, aim,
                              (np.zeros_like(points), open_mouth))
        b = solve_rim_fairing(points, faces, fold_pairs, edges, free, aim,
                              (np.zeros_like(points), open_mouth))
        np.testing.assert_array_equal(points, before)
        np.testing.assert_array_equal(a[fixed], before[fixed])
        np.testing.assert_array_equal(a, b)
        self.assertLess(a[3, 1], points[3, 1])
        self.assertLess(np.linalg.norm(a[free] - points[free] - aim), np.linalg.norm(aim))

    def test_zero_goal_does_not_change_mesh(self):
        p = np.array([[0., 0., 0.], [5., 0., 0.], [0., 5., 0.], [5., 5., 0.]])
        f = np.array([[0, 1, 2], [1, 3, 2]])
        actual = solve_rim_fairing(p, f, np.array([[0, 1]]), np.array([[1, 3], [2, 3]]),
                                   np.array([3]), np.zeros((1, 3)), (np.zeros_like(p),))
        np.testing.assert_array_equal(actual, p)

