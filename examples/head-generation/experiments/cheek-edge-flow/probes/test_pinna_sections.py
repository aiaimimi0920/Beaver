"""Synthetic sections with identical silhouettes and deliberately unequal depth."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pinna_audit import hinge_angles, hinge_pairs, hinge_peaks
from pinna_seat_audit import peak_turn, rear_heel_turn
from pinna_sections import compare_sections, rear_sweep, repeat_width, sections


class ObliqueSections(unittest.TestCase):
    def setUp(self):
        near = np.array([[0, 1, 0], [2, 1, 0], [2, 1, 2], [0, 1, 2]], float)
        self.chart = np.vstack((near, near - [0, 3, 0]))
        self.faces = np.array([[0, 1, 2], [0, 2, 3], [6, 5, 4], [7, 6, 4]])
        self.heights = np.linspace(0.1, 1.9, 37)
        self.rays = np.tile(np.linspace(0.1, 1.9, 19), (37, 1))

    def measure(self, side=1, faces=None):
        s = np.sqrt(0.5)
        points = self.chart @ np.array([[s, s, 0], [s, -s, 0], [0, 0, 1]])
        tri = self.faces if faces is None else faces
        return sections(
            points * [side, 1, 1], tri[:, ::side], side, self.heights, self.rays
        )

    def test_equal_edges_do_not_imply_equal_depth(self):
        guide = self.measure()
        self.chart[4:, 1] += 1
        old = self.measure()
        np.testing.assert_allclose(guide[0], old[0])
        np.testing.assert_allclose(guide[2], 3)
        np.testing.assert_allclose(old[2], 2)
        np.testing.assert_allclose(old, self.measure(-1))
        self.chart[4:, 1] -= 0.8
        report = compare_sections(guide, old, self.measure())
        self.assertAlmostEqual(report["all"]["front"]["old_mae_mm"], 0)
        self.assertAlmostEqual(report["lobe"]["thickness"]["new_mae_mm"], 0.2)
        self.assertEqual(report["all"]["rear"]["common_hits"], 703)

    def test_open_return_is_excluded_and_loss_of_coverage_is_rejected(self):
        full = self.measure()
        cut = self.measure(faces=self.faces[:2])
        self.assertTrue(np.isnan(cut[1:]).all())
        np.testing.assert_allclose(cut[0], full[0])
        with self.assertRaisesRegex(ValueError, "coverage"):
            compare_sections(full, full, cut)
        with self.assertRaisesRegex(ValueError, "Inverted"):
            self.measure(faces=self.faces[:, ::-1])

    def test_mirrored_slope_and_a_ray_on_the_diagonal(self):
        self.chart[[5, 6], 1] += 0.5
        for side in (-1, 1):
            values = self.measure(side)
            np.testing.assert_allclose(values[2], 3 - 0.25 * self.rays)
            self.assertAlmostEqual(values[2, 18, 9], 2.75)

    def test_rear_scan_excludes_occlusion_but_detects_a_second_facing_bank(self):
        # Ordinary front and back sheets overlap in projection. Reverse
        # only the second one: now two facing courses cover the same strip.
        points = self.chart.copy()
        points[4:, 0] += 0.75
        faces = points[self.faces]
        self.assertAlmostEqual(repeat_width(faces, 0, 0, 5), 0)
        faces[2:] = faces[2:, ::-1]
        self.assertAlmostEqual(repeat_width(faces, 0, 0, 5), 1.25)
        # A horizontal split exactly on a sample row contributes once.
        lower = faces.copy()
        lower[:, :, 2] *= 0.5
        split = np.vstack([lower, lower + [0, 0, 1]])
        self.assertAlmostEqual(repeat_width(split, 0, 0, 5), 1.25)
        self.assertIsNone(repeat_width(faces[:, ::-1], 0, 0, 5))

    def test_rear_scan_restores_winding_on_the_mirrored_ear(self):
        # A broadside sheet at 120 degrees in Blender coordinates.
        turn = np.radians(120)
        c, s = np.cos(turn), np.sin(turn)
        points = self.chart @ [[c, s, 0], [-s, c, 0], [0, 0, 1]]
        tri = self.faces.copy()
        tri[2:] = tri[2:, ::-1]
        # The selector uses the actual vertices in the reverse chart.
        grid = np.arange(8).reshape(2, 4)
        tri = np.vstack([tri, [0, 1, 5], [0, 5, 4]])
        a = rear_sweep(points, tri, grid, 1)
        b = rear_sweep(points * [-1, 1, 1], tri[:, ::-1], grid, -1)
        self.assertEqual(a, b)
        self.assertGreater(a["peak_mm"], 1.9)
        self.assertEqual(a["measured_views"], a["views"])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            rear_sweep(points, tri[:-1], grid, 1)
        with self.assertRaisesRegex(ValueError, "No front-facing"):
            rear_sweep(points, tri[:, ::-1], grid, 1)


class AttachmentContinuity(unittest.TestCase):
    def test_hinges_include_the_face_opposite_the_moving_corner(self):
        triangles = np.array([[0, 1, 2], [2, 1, 3], [2, 3, 4], [4, 3, 5]])
        points = np.array(
            [[0, 1, 0], [0, 0, 0], [1, 0, 0], [1, -1, 0], [2, -1, 0], [2, -2, 0]],
            float,
        )
        # The shared edge (1, 2) is fixed; only the far corner moves.
        pose = points.copy()
        pose[0, 2] += 1
        pose[5, 2] += 3
        pairs = hinge_pairs(triangles, (triangles == 0).any(1))
        np.testing.assert_array_equal(pairs, [[0, 1]])
        values = hinge_angles(np.stack([points, pose]), triangles[pairs])
        np.testing.assert_allclose(values, [[0], [45]])
        peaks = hinge_peaks(pose, triangles, np.array([True, True, False, False]))
        self.assertAlmostEqual(peaks["root"], 0)
        self.assertAlmostEqual(peaks["shell"], 45)
        multi = np.vstack((triangles, [4, 3, 6]))
        np.testing.assert_array_equal(hinge_pairs(multi, (multi == 0).any(1)), pairs)
        with self.assertRaisesRegex(ValueError, "pairs"):
            hinge_pairs(multi, (multi == 6).any(1))

    def test_heel_is_mirrored_and_measured_in_the_rear_camera(self):
        # Translation in camera depth must not change the projected angle.
        t = np.arange(6)
        curve = np.column_stack((t, t, t)).astype(float)
        bent = curve.copy()
        bent[3:, :2] += (t[3:] - 2)[:, None] * np.array([1, -1]) / np.sqrt(2)
        for side in (-1, 1):
            poses = np.stack([curve, bent]) * [side, 1, 1] + [4, 5, 6]
            self.assertAlmostEqual(rear_heel_turn(poses, side), 45)
            self.assertLess(peak_turn(poses), 45)
            poses[1, 2] = poses[1, 3]
            with self.assertRaisesRegex(ValueError, "Collapsed"):
                rear_heel_turn(poses, side)
