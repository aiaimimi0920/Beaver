"""Permuted, mirrored underside disks with a separate crease and atlas fold."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chin_sole import chin_sole_chart, join_chin_sole, sole_sectors
from disk_audit import boundary
from physical_turn import follow
from sole_material import sole_controls
from surface_bands import surface_network
from surface_overlay import edges, track_bound
from verify_sparse_crown import before_jaw, survivors


def sleeve_fixture():
    # Local connectivity only; the last five cells terminate the sleeve.
    # Give each end of the disk another row so the path count is real.
    disk = np.array(
        [
            [6, 22, 47, 23],
            [11, 2, 3, 13],
            [16, 7, 3, 2],
            [19, 8, 3, 7],
            [6, 13, 3, 8],
            [11, 4, 12, 2],
            [1, 0, 12, 4],
            [14, 15, 12, 0],
            [16, 2, 12, 15],
            [19, 7, 18, 41],
            [7, 16, 17, 18],
            [19, 20, 21, 8],
            [8, 21, 22, 6],
            [24, 25, 5, 23],
            [25, 26, 0, 5],
            [26, 51, 14, 0],
            [23, 5, 13, 6],
            [5, 0, 1, 9],
            [5, 9, 10, 13],
            [9, 1, 4, 10],
            [10, 4, 11, 13],
        ]
    )
    ring = np.array(
        [
            [47, 22, 29, 38],
            [23, 47, 46, 36],
            [14, 34, 48, 15],
            [15, 48, 39, 16],
            [16, 39, 49, 17],
            [17, 49, 40, 31],
            [18, 17, 31, 42],
            [41, 18, 42, 32],
            [30, 20, 50, 43],
            [20, 19, 41, 50],
            [20, 30, 44, 21],
            [21, 44, 29, 22],
            [28, 27, 24, 37],
            [27, 35, 25, 24],
            [35, 33, 26, 25],
            [33, 45, 51, 26],
            [37, 24, 23, 36],
            [51, 52, 34, 14],
        ]
    )
    rows = disk.copy()
    rows[[0, 11, 12]] = np.roll(rows[[0, 11, 12]], -1, axis=1)
    faces = rows[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
    rng = np.random.default_rng(483)
    labels = rng.permutation(106).reshape(2, 53)
    xyz = np.zeros((106, 3))
    bands = {"hard": [], "sleeves": []}
    cells, triangles = [], []
    for side, ids in zip((-1, 1), labels, strict=True):
        xyz[ids, 0] = side
        cells.extend(ids[np.vstack((disk, ring))])
        triangles.extend(ids[faces[:, ::side]])
        bands["sleeves"].append(
            {
                "side": side,
                "inside": ids[[5, 9, 10]].tolist(),
                "rails": [ids[[33, 35, 37, 24, 25, 26, 51]].tolist()],
                "cells": ids[disk[-5:]].tolist(),
            }
        )
    return xyz, rng.permutation(triangles), bands, rng.permutation(cells), labels


class ChinSole(unittest.TestCase):
    def setUp(self):
        self.xyz, self.faces, self.bands, self.cells, self.ids = sleeve_fixture()

    def join(self, writer, offsets=None):
        return join_chin_sole(
            self.xyz,
            self.faces,
            self.bands,
            self.cells,
            offsets or {},
            surface_network,
            writer,
            chin_sole_chart,
            sole_sectors,
        )

    def test_oriented_disks_remove_six_poles_without_joining_the_two_sectors(self):
        def writer(old, new, inside, drop, rim, tags):
            self.assertEqual(boundary(old), boundary(new))
            self.assertFalse(np.isin(new, drop).any())
            for region in (1, 2):
                for tris, tag in zip((old, new), tags, strict=True):
                    self.assertIn(region, tag)
                    self.assertEqual(
                        len(boundary(tris[tag == region]) & boundary(tris)),
                        5 if region == 1 else 8,
                    )
            hits, weights, _, atlas, blend = sole_controls(inside, drop, rim)
            self.assertTrue(
                set(map(frozenset, np.vstack((hits, atlas))))
                <= set(map(frozenset, old))
            )
            for w in (weights, blend):
                np.testing.assert_allclose(w.sum(1), 1)
                self.assertGreaterEqual(w.min(), 0)

        cells, panels = self.join(writer)
        paths = surface_network(cells)[0]
        for ids, panel in zip(self.ids, panels, strict=True):
            np.testing.assert_array_equal(panel["inside"], ids[:9])
            np.testing.assert_array_equal(panel["rim"], ids[14:27])
            self.assertEqual(
                [np.sum(cells == i) for i in ids[:9]], [4, 4, 3, 4, 4, 4, 4, 4, 4]
            )
            for line in (
                [14, 0, 5, 23],
                [15, 1, 4, 6],
                [26, 0, 1, 2],
                [25, 5, 4, 3, 7],
            ):
                follow(paths, [ids[line]], 0, 0)

    def test_wrong_diagonal_protected_fold_and_blink_rejected_before_writing(self):
        ids = self.ids[0]

        def never(*_):
            self.fail("modified a damaged or protected chart")

        with self.assertRaisesRegex(ValueError, "footprint"):
            self.join(never, {ids[5]: [0, 0, 0.001]})
        self.bands["hard"] = [ids[14]]
        with self.assertRaisesRegex(ValueError, "protected"):
            self.join(never)
        self.bands["hard"] = []
        mask = np.isin(self.faces, ids[[16, 2, 12, 15]]).all(1)
        self.faces[mask] = ids[[[15, 2, 16], [15, 12, 2]]]
        with self.assertRaisesRegex(ValueError, "footprint"):
            self.join(never)

    def test_retirement_maps_cross_the_appended_supports_only_once(self):
        r = {
            "chin_sole": {"retired_parent": list(range(4, 14))},
            "jaw_bridge": {"retired_parent": [2, 6]},
        }
        sole = survivors(r, "chin_sole", 15)
        self.assertEqual(before_jaw(r, sole).tolist(), [0, 1, 3, 4, *range(16, 27)])
        r["chin_sole"]["retired_parent"][-1] = 24
        with self.assertRaises(AssertionError):
            survivors(r, "chin_sole", 15)

    def test_removed_peak_is_still_part_of_the_surface_bound(self):
        old = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]])
        new = np.array([[0, 1, 2], [2, 3, 0]])
        p = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0.5, 0.5, 0.17]])
        v = np.tile([0.0, 0.0, -0.5], (5, 1))
        (a, rim), (b, _) = map(edges, (old, new))
        d = track_bound(p, p, v, v, [old, new], [a, b], rim, np.eye(3), 8)
        self.assertAlmostEqual(d["overlay_peak_mm"], 0.17)
        self.assertEqual(d["between_mm"], 0)


if __name__ == "__main__":
    unittest.main()
