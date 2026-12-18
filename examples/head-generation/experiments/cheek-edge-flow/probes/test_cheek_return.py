"""Exercise the ear/skin boundary and projected shapes without reference assets."""

import base64
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cheek_projection import curvature, near_sheet, outline, rear_view
from pinna_audit import ear_attachment, ear_mask
from pinna_occlusion import profile_ink
from quad_flow_audit import check_cells
from stage_review.prepare import wire_mask
from test_pinna_finish import attachment

from pinna_bridge import pinna_bridge, pinna_bridge_uv
from pinna_cage import pinna_split, pinna_weave
from pinna_form import pinna_form
from surface_bands import surface_network


def model(side):
    cage = pinna_weave(attachment(), pinna_form)
    ear = pinna_split(cage.pos, cage.quads)
    cheek = np.column_stack(
        (cage.line[:-1], cage.line[1:], len(cage.pos) + np.arange(17))
    )
    tri = np.vstack((ear, cheek))[:, ::side]
    tag = 47 if side < 0 else 48
    regions = np.r_[tag + np.repeat(cage.zones, 2), np.ones(17, int)]
    heel = np.r_[cage.rim[3:, 0], cage.rear[1:3, 0]]
    return cage.line, heel, tri, regions


class Attachment(unittest.TestCase):
    def test_derives_each_chain_from_directed_half_edges_only(self):
        for side in (-1, 1):
            root, heel, faces, tags = model(side)
            line, rear = ear_attachment(faces, tags, side)
            np.testing.assert_array_equal(line, root)
            self.assertEqual(len(rear), 0)
            rim = np.column_stack((heel[1:], heel[:-1], faces.max() + 1 + np.arange(4)))
            new = np.vstack((faces, rim[:, ::side]))
            regions = np.r_[tags, np.ones(4, int)]
            rng = np.random.default_rng(90)
            rename = rng.permutation(new.max() + 1)
            order = rng.permutation(len(new))
            line, rear = ear_attachment(rename[new[order]], regions[order], side)
            np.testing.assert_array_equal(line, rename[root])
            np.testing.assert_array_equal(rear, rename[heel])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                ear_attachment(new[:-1], regions[:-1], side)
            new[-2] = new[-2, ::-1]
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                ear_attachment(new, regions, side)

    def test_a_wrong_weld_region_is_not_an_ear_return(self):
        root, heel, faces, tags = model(1)
        self.assertEqual(root[0], heel[0])
        rim = np.column_stack((heel[1:], heel[:-1], faces.max() + 1 + np.arange(4)))
        new = np.vstack((faces, rim))
        regions = np.r_[tags, np.ones(4, int)]
        regions[regions == 158] = 148
        with self.assertRaisesRegex(ValueError, "missed the return"):
            ear_attachment(new, regions, 1)

    def test_return_appends_four_cells_and_keeps_both_jaw_uv_edges(self):
        for side in (-1, 1):
            # Two old jaw edges and the free shell margin, flattened in YZ.
            source = np.array(
                [[0, 0], [0, 1], [0, 2], [1, 2], [2, 2], [3, 2], [4, 2], [-1, 1]]
            )
            xyz = np.column_stack((np.zeros(len(source)), source)) * 0.004
            faces = np.array([[0, 1, 7], [1, 2, 7]])[:, ::side]
            crown = {"cells": [], "hard": []}
            span = SimpleNamespace(
                bank=np.arange(-2, 3)[:, None],
                heel=np.arange(2, 7),
                shell=np.arange(3, 7),
                xyz=0.004 * np.array([[0, 1, 0], [0, 2, 0], [0, 3, 0], [0, 1, 1]]),
            )
            panel = SimpleNamespace(
                span=span,
                root=np.array([2]),
                side=side,
                record={},
                projected=np.arange(3),
            )
            pos, tri, patch = pinna_bridge([panel], xyz, faces, crown, surface_network)
            np.testing.assert_array_equal(pos[: len(xyz)], xyz)
            np.testing.assert_array_equal(tri[: len(faces)], faces)
            self.assertEqual(check_cells(tri[2:], crown["cells"]), 2)
            self.assertEqual(len(crown["cells"]), 4)
            self.assertFalse(ear_mask(patch[0].tags, side).any())
            tex = np.zeros((*tri.shape, 3, 2))
            tex[:2, :, 0] = xyz[faces, 1:] + [0.2, 0.3]
            pinna_bridge_uv(panel, tri, tex)
            for i in [0, 1, 2]:
                np.testing.assert_array_equal(np.ptp(tex[tri == i, 0], axis=0), [0, 0])
            self.assertGreater(
                (-side * np.linalg.det(tex[2:, 1:, 0] - tex[2:, :1, 0])).min(), 0
            )
            tex[1, 2 if side < 0 else 0, 0] += 0.01
            with self.assertRaisesRegex(ValueError, "Split pigment"):
                pinna_bridge_uv(panel, tri, tex)

    def test_triangle_bit_does_not_spill_across_the_seam(self):
        faces = np.array([[0, 1, 2], [2, 1, 3], [2, 3, 4]])
        cells = np.array([[0, 1, 3, 2]])
        ears = np.array([True, True, False])

        def unpack(**kw):
            return np.frombuffer(
                base64.b64decode(wire_mask(faces, cells, [2], **kw)), np.uint8
            )

        old = unpack()
        new = unpack(ears=ears)
        np.testing.assert_array_equal(new & 63, old)
        np.testing.assert_array_equal(new >> 6, ears)
        self.assertTrue((old & 56).all())
        for wrong in (
            ears[:-1],
            ears.astype(float),
            np.ones(3, bool),
            np.zeros(3, bool),
        ):
            with self.assertRaisesRegex(ValueError, "ear triangle"):
                unpack(ears=wrong)


class Projection(unittest.TestCase):
    def test_only_a_static_exterior_line_over_a_real_cheek_is_an_outline(self):
        ear = np.array([[0, 1, 2], [2, 1, 3]])
        strip = np.array([[0, 0, 4], [4, 0, 4], [0, 4, 4], [4, 4, 4]], float)
        p = np.vstack([strip, strip + [0, 2, -3]])
        dots = np.array([[1.5, 4.5], [2.5, 4.5]])

        def verify(xyz, frames):
            return profile_ink(xyz, ear, ear + 4, frames)

        record = verify(p, [dots, dots.copy()])
        self.assertEqual(record["count"], 2)
        self.assertEqual(record["min_hidden_depth_mm"], 3)
        for frames in (
            [dots, dots + [1, 0]],
            [dots + [0, -1]],
            [dots + [0, 1]],
            [np.vstack([dots, dots[0] + [0, 0.1]])],
        ):
            with self.assertRaises(ValueError):
                verify(p, frames)
        for offset in ([0, 0, 4], [0, 2, 0], [0, -2, 0], [5, 0, 0]):
            moved = p.copy()
            moved[4:] += offset
            with self.assertRaises(ValueError):
                verify(moved, [dots])

    def test_outline_keeps_a_reentrant_cheek_instead_of_convexifying(self):
        points = np.array([[0, 0], [2, 0], [1, 1], [2, 2], [0, 2], [0, 1]])
        faces = np.array([[0, 1, 2], [2, 5, 0], [5, 2, 4], [4, 2, 3]])
        for direction in (-1, 1):
            curve = outline(points, faces[:, ::direction], np.arange(5) / 2)
            np.testing.assert_array_equal(curve, [2, 1.5, 1, 1.5, 2])
            self.assertAlmostEqual(curvature(curve, 0.5)["reverse_sum_deg"], 90)
        with self.assertRaisesRegex(ValueError, "Missing height"):
            outline(points, faces, np.array([1, 3]))
        self.assertEqual(curvature(-curve, 0.5)["reverse_sum_deg"], 0)

    def test_depth_keeps_the_nearest_backface_and_never_fills_a_gap(self):
        p = np.array([[0.0, 0.0, 1.0], [2.0, 0.0, 3.0], [0.0, 2.0, 3.0]])
        points = np.vstack([p, p + [0, 0, 4]])
        f = np.array([[0, 1, 2], [5, 4, 3], [0, 3, 1]])
        hit = near_sheet(
            points, f, np.array([0.5, 1.0, 2.2]), np.array([0.5, 1.0, 2.0])
        )
        np.testing.assert_allclose(hit[:2, :2], [[6.0, 6.5], [6.5, 7.0]])
        self.assertTrue(np.isneginf(hit[2]).all() and np.isneginf(hit[:, 2]).all())

    def test_pivot_uses_pitch_before_yaw_and_mirrors_the_eye_side(self):
        p = np.array([[1.0, 2.0, 3.0], [4.0, -1.0, 2.0]])
        np.testing.assert_allclose(rear_view(p, 1, 90, 0), p[:, [1, 2, 0]], atol=1e-12)
        q = rear_view(p, 1)
        np.testing.assert_allclose(rear_view(p * [-1, 1, 1], -1), q)
        np.testing.assert_allclose(q @ q.T, p @ p.T, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
