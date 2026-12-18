"""Connectivity fixtures: synthetic indices, shared crease, no reference geometry."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chin_fan import chin_fan_chart, join_chin_fan
from chin_shoulder import shoulder_stations
from disk_audit import boundary
from fan_audit import atlas_stretch, light_gradient
from fan_controls import chin_fan_controls
from lower_relief import relief_routes
from physical_turn import follow
from surface_bands import surface_network
from verify_chin_fan import lines


def fixture():
    # The first and seventeenth boundary cells have only one triangle
    # inside the disk. The first seven sleeve cells lead into both fans.
    patch = np.array(
        [
            [42, 61, 43, 20],
            [14, 10, 9, 7],
            [28, 9, 10, 30],
            [27, 24, 9, 28],
            [7, 9, 24, 8],
            [20, 43, 44, 21],
            [21, 44, 45, 32],
            [34, 35, 0, 33],
            [0, 14, 7, 1],
            [1, 7, 8, 6],
            [2, 1, 6, 5],
            [5, 4, 23, 2],
            [59, 60, 23, 4],
            [15, 22, 10, 14],
            [22, 21, 32, 31],
            [10, 22, 31, 30],
            [58, 11, 57, 62],
            [58, 59, 4, 11],
            [4, 5, 12, 11],
            [11, 12, 56, 57],
            [12, 13, 55, 56],
            [5, 6, 13, 12],
            [6, 8, 25, 13],
            [13, 25, 54, 55],
            [25, 26, 53, 54],
            [8, 24, 26, 25],
            [24, 27, 29, 26],
            [26, 29, 52, 53],
            [0, 3, 60, 33],
            [1, 2, 3, 0],
            [23, 60, 3, 2],
            [20, 19, 41, 42],
            [19, 18, 40, 41],
            [18, 17, 39, 40],
            [17, 16, 38, 39],
            [16, 15, 37, 38],
            [15, 14, 36, 37],
            [14, 0, 35, 36],
            [20, 21, 18, 19],
            [21, 22, 15, 18],
            [15, 16, 17, 18],
            [51, 52, 29, 50],
            [50, 29, 27, 28],
            [50, 28, 30, 49],
            [48, 49, 30, 31],
            [47, 48, 31, 32],
            [46, 47, 32, 45],
        ]
    )
    faces = patch[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
    faces = faces[(faces < 33).any(1)]
    assert len(faces) == 92
    rng = np.random.default_rng(433)
    names = rng.permutation(142).reshape(2, 71)
    shared = [33, 34, 58, 59, 60]
    names[0, shared] = names[1, shared]
    mesh, grid = [], []
    xyz = np.zeros((142, 3))
    bands = {"hard": names[0, shared].tolist(), "sleeves": []}
    for side, slots in zip((-1, 1), names, strict=True):
        xyz[slots, 0] = side
        xyz[slots[shared], 0] = 0
        grid.extend(slots[patch])
        grid.extend(
            slots[
                np.array(
                    [
                        [42, 41, 63, 64],
                        [41, 40, 65, 63],
                        [40, 39, 66, 65],
                        [39, 38, 67, 66],
                        [38, 37, 68, 67],
                        [37, 36, 69, 68],
                        [36, 35, 70, 69],
                    ]
                )
            ]
        )
        mesh.extend(slots[faces[:, ::side]])
        bands["sleeves"].append(
            {
                "side": side,
                "rails": [slots[[61, 62, *range(42, 33, -1)]].tolist()],
                "cells": slots[patch[[*range(31, 41), 0, 1, 2, 3, 4]]].tolist(),
            }
        )
    return xyz, rng.permutation(mesh), bands, rng.permutation(grid), names


class ChinFan(unittest.TestCase):
    def setUp(self):
        self.xyz, self.faces, self.bands, self.grid, self.names = fixture()

    def join(self, paint, offsets=None):
        return join_chin_fan(
            self.xyz,
            self.faces,
            self.bands,
            self.grid,
            offsets or {},
            surface_network,
            paint,
            chin_fan_chart,
            chin_fan_controls,
        )

    def test_equal_cost_crossings_and_spare_reassigned_to_outer_skin(self):
        writes = []

        def record(before, after, inside, rim, xyz, donors, w, speech):
            self.assertEqual(len(before), len(after))
            self.assertEqual(boundary(before), boundary(after))
            self.assertEqual(set(before.flat), set(after.flat))
            self.assertTrue(set(donors[23]).isdisjoint(inside[:7]))
            self.assertNotIn(inside[23], donors[23])
            self.assertGreaterEqual(w.min(), 0)
            np.testing.assert_allclose(w.sum(1), 1)
            writes.append(len(after))

        cells, panels = self.join(record)
        self.assertEqual(writes, [92, 92])
        self.assertEqual(len(cells), len(self.grid))
        self.assertEqual((self.grid == self.names[0, 60]).sum(), 6)
        self.assertEqual((cells == self.names[0, 60]).sum(), 4)
        paths, _ = surface_network(cells, self.bands["hard"])
        for row, slots in zip(panels, self.names, strict=True):
            np.testing.assert_array_equal(row["inside"], slots[:33])
            np.testing.assert_array_equal(row["rim"], slots[33:61])
            for chain in lines(row):
                follow(paths, [chain], 0, 0)

    def test_shoulder_walk_uses_both_sides_of_the_rim_not_the_centre_crease(self):
        cells, panels = self.join(lambda *args: None)
        for i, panel in enumerate(panels):
            slots = np.r_[self.names[i], np.arange(142, 146)]
            outside = slots[[[42, 64, 71, 61], [43, 73, 72, 61], [43, 44, 74, 73]]]
            g = np.vstack((cells, outside))
            hard = set(self.bands["hard"])
            next_point = relief_routes(surface_network(g.tolist(), hard)[0])
            actual = shoulder_stations(panel, g, next_point, hard)
            self.assertEqual(set(actual), set(slots[np.r_[15:24, 37:44]]))
            self.assertEqual((g == actual[0]).sum(), 3)
            with self.assertRaisesRegex(ValueError, "valence"):
                shoulder_stations(panel, g[:-1], next_point, hard)
            with self.assertRaisesRegex(ValueError, "protected"):
                shoulder_stations(panel, g, next_point, hard | {slots[43]})

    def test_one_bad_half_does_not_write_the_opposite_chart(self):
        def never(*args):
            self.fail("wrote an invalid paired chin")

        bad = self.names[1]
        with self.assertRaisesRegex(ValueError, "foreign feature"):
            self.join(never, {bad[23]: [0, 0, 1]})
        self.bands["hard"].append(bad[15])
        with self.assertRaisesRegex(ValueError, "center crease"):
            self.join(never)
        self.bands["hard"].pop()
        self.faces = self.faces[~np.isin(self.faces, bad[15]).any(1)]
        with self.assertRaisesRegex(ValueError, "Open chin fan"):
            self.join(never)

    def test_uv_stretch_invariant_under_cycle_and_mirror(self):
        # A rotated, asymmetric triangle scaled by three in U. Both
        # windings must recover the same physical distortion.
        xy = np.array([[0, 0], [1, 2], [-3, 1]], float)
        xyz = np.column_stack((xy, np.zeros(3)))
        faces = np.array([np.roll(np.arange(3), i) for i in range(3)])
        for side in (-1, 1):
            uv = xy * [3 * side, 1]
            np.testing.assert_allclose(atlas_stretch(xyz[faces], uv[faces]), 3)

    def test_gradient_is_per_mm_across_all_corner_orders(self):
        x = np.array([[0, 1, 0], [2, 0, 0], [-1, 4, 0]], dtype=float)
        # A rank-one derivative moving 0.05 along the normal field per mm.
        n = x[:, :1] * [0, 0.04, 0.03] + [1, 0, 0]
        for side in (-1, 1):
            faces = np.array([np.roll(np.arange(3)[::side], i) for i in range(3)])
            for scale in (1, 2):
                world = np.roll(x * [side, 1, 1] * scale, 1, axis=1)
                g = light_gradient(world[faces], n[faces])
                np.testing.assert_allclose(g, np.degrees(0.05 / scale))

    def test_interior_collapse_despite_oriented_end_keys(self):
        slots = self.names[1]
        _, _, _, speech = chin_fan_controls(
            self.xyz, self.faces, slots[:33], slots[33:61], 1
        )
        coords = np.zeros((33, 3))
        coords[1, 0] = coords[2, 2] = 0.01
        triangle = slots[None, :3]

        def stationary(_):
            return np.zeros(3)

        speech(coords, np.zeros_like(coords), triangle, stationary)
        # Both endpoints have a positive determinant, but at halfway
        # this shrinks all sides nearly to zero.
        with self.assertRaisesRegex(ValueError, "Inverted chin fan during speech"):
            speech(coords, -2 * coords, triangle, stationary)

    def test_missing_donor_and_misrouted_anchors_fail(self):
        def never(*args):
            self.fail("accepted damaged donors")

        slots = self.names[0]
        self.bands["sleeves"][0]["cells"][1].reverse()
        with self.assertRaisesRegex(ValueError, "anchors"):
            self.join(never)
        with self.assertRaisesRegex(ValueError, "donor diagonal"):
            chin_fan_controls(
                self.xyz,
                self.faces[~np.isin(self.faces, slots[0]).any(1)],
                slots[:33],
                slots[33:61],
                -1,
            )


if __name__ == "__main__":
    unittest.main()
