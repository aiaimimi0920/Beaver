"""The lobe must flow through the old seam, without changing its attachment."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_pinna_lobe as fixtures
from pinna_sections import sections
from pinna_taper_audit import (
    course_turns,
    depth_error,
    outline_error,
    taper_paths,
)

from pinna_caps import pinna_caps
from pinna_taper import pinna_taper


class Taper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.Lobe.setUpClass()
        cls.base = fixtures.Lobe.lobe
        cls.old = deepcopy(cls.base)
        cls.new = deepcopy(cls.base)
        pinna_caps(cls.old)
        pinna_caps(cls.new, taper=pinna_taper(cls.new))
        cls.chart = {
            "cells": cls.base.quads,
            "core": cls.base.core,
            "rim": cls.base.rim,
        }

    def test_follow_both_families_of_quads_beyond_the_old_seam(self):
        rails, rows = taper_paths(self.chart)
        self.assertEqual((rails.shape, rows.shape), ((4, 11), (5, 9)))
        before, after = (
            course_turns(c.pos[None], rails, rows) for c in (self.old, self.new)
        )
        self.assertLess(
            after["rail_interior_3d_deg"], before["rail_interior_3d_deg"] * 0.6
        )
        for key in ("rail_3d_deg", "row_profile_deg"):
            self.assertLess(after[key], before[key])
        # Moving the kink from the bowl into the next rim cell must still
        # be caught, even if it happens in only one of several poses.
        poses = np.stack([self.new.pos] * 2)
        poses[1, rows[1, -2], 2] += 3
        self.assertGreater(course_turns(poses, rails, rows)["row_profile_deg"], 40)
        poses[1, rows[1, -2], 1] = poses[1, rows[1, -1], 1]
        with self.assertRaisesRegex(ValueError, "Reversing profile"):
            course_turns(poses, rails, rows)

    def test_weld_and_entire_upper_ear_are_fixed_on_a_scaled_chart(self):
        a, b = self.old, self.new
        changed = np.flatnonzero((a.pos != b.pos).any(1))
        self.assertFalse(np.isin(changed, a.line).any())
        high = np.r_[a.rim[:, 11:].ravel(), a.core[6:].ravel(), a.rear[1:].ravel()]
        np.testing.assert_array_equal(a.pos[high], b.pos[high])
        np.testing.assert_array_equal(a.tri, b.tri)
        np.testing.assert_array_equal(a.quads, b.quads)
        c = deepcopy(self.base)
        scale, origin = 1.24, [71.0, -22.0, 9.0]
        c.pos = c.pos * scale + origin
        sites, controls = pinna_taper(c)
        np.testing.assert_array_equal(np.sort(sites), changed)
        pinna_caps(c, taper=(sites, controls))
        np.testing.assert_allclose(c.pos, b.pos * scale + origin, rtol=0, atol=1e-10)

    def test_wrong_support_and_inverted_cells_fail_without_installing_either_end(self):
        c = deepcopy(self.base)
        ids, controls = pinna_taper(c)
        for vertex in (c.line[1], c.rim[1, -1], ids[-1]):
            wrong = ids.copy()
            wrong[0] = vertex
            with self.assertRaisesRegex(ValueError, "support"):
                pinna_caps(c, taper=(wrong, controls))
            np.testing.assert_array_equal(c.pos, self.base.pos)
        controls[0] = [400, 400, -400]
        with self.assertRaisesRegex(ValueError, "Reversed"):
            pinna_caps(c, taper=(ids, controls))
        np.testing.assert_array_equal(c.pos, self.base.pos)

    def test_shared_profile_edge_does_not_double_count_or_use_reverse_sheet(self):
        yz = np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
        front = np.column_stack((2 + yz[:, 0] + yz[:, 1], yz))
        points = np.vstack((front, front - [2, 0, 0]))
        tri = np.array([[0, 1, 2], [0, 2, 3]])
        faces = np.vstack((tri, tri[:, ::-1] + 4))
        for side in (-1, 1):
            near, far, thickness = sections(
                points * [side, 1, 1],
                faces[:, ::side],
                side,
                [0.5],
                np.array([[0.25, 0.5, 0.75]]),
                profile=True,
            )
            np.testing.assert_allclose(near[0], [2.75, 3.0, 3.25])
            np.testing.assert_allclose(near - far, 2)
            np.testing.assert_allclose(thickness, 2)
        guide = np.zeros(100)
        new = np.full(100, -0.5)
        new[:10] = 0.25
        new[-1] = np.nan
        result = depth_error(guide, guide, new)
        self.assertEqual(result["common_hits"], 99)
        self.assertEqual(result["new"]["outset_p95_mm"], 0.25)
        new[-3:] = np.nan
        with self.assertRaisesRegex(ValueError, "coverage"):
            depth_error(guide, guide, new)

    def test_detect_new_shoulder_even_with_smaller_mean_width_error(self):
        heights = np.linspace(0, 25, 161)
        target = (heights * 0.6)[:, None]
        warped = target.copy()
        warped[77, 0] += 0.4
        smooth = outline_error(target + 0.1, target, heights)
        shoulder = outline_error(warped, target, heights)
        self.assertLess(shoulder["mean_mm"], smooth["mean_mm"])
        self.assertLess(smooth["profile_turn_deg"], 1e-10)
        self.assertGreater(shoulder["profile_reverse_deg"], 10)


if __name__ == "__main__":
    unittest.main()
