"""Exercise the lateral blink bridge without a Blender scene or stored model IDs."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from malar_step import malar_step_chart, malar_step_layout, malar_step_motion
from surface_bands import surface_network


class StepDisk(unittest.TestCase):
    def setUp(self):
        self.src = np.array(
            [
                [1, 11, 0],
                [7, 8, 14],
                [5, 15, 4],
                [6, 13, 15],
                [6, 15, 5],
                [6, 7, 14],
                [6, 14, 13],
                [13, 12, 2],
                [13, 2, 15],
                [12, 11, 1],
                [12, 1, 2],
                [15, 2, 3],
                [15, 3, 4],
                [9, 10, 14],
                [14, 8, 9],
                [14, 10, 0],
                [0, 11, 14],
                [12, 13, 14],
                [11, 12, 14],
            ]
        )
        self.index = np.random.default_rng(42).permutation(80)
        node = np.arange(20, 47)
        node[:6], node[22:24] = [0, 11, 12, 13, 14, 8], [9, 10]
        halo = np.arange(47, 59)
        halo[3:6] = [13, 15, 4]
        rail = np.arange(56, 80).reshape(8, 3)
        rail[:2, 2] = [6, 5]
        self.plan = {
            "nodes": node,
            "orbit": {"blink": {"halo": {"nodes": halo}, "buffer": {"nodes": rail}}},
            "cells": [[0, 11, 14, 10], [10, 14, 8, 9]],
        }

    def trace(self, side=-1, hard=(0, 9, 10)):
        skin = self.index[np.roll(self.src[::-1, ::-side], 1, 1)]
        return malar_step_chart(
            self.plan, self.index, skin, set(self.index[list(hard)]), side
        )

    def test_both_windings_permuted_map_and_unchanged_boundary(self):
        for side in (-1, 1):
            rim, old, _, kept, _ = self.trace(side)
            np.testing.assert_array_equal(rim, self.index[:11])
            np.testing.assert_array_equal(old, self.index[11:16])
            grid, ids, hits, weights = malar_step_layout(rim, old, 80)
            np.testing.assert_array_equal(ids, np.r_[old, 80, 81])
            np.testing.assert_allclose(weights.sum(1), 1)
            self.assertTrue((weights >= 0).all())
            self.assertLessEqual(
                set(map(frozenset, hits)), set(map(frozenset, self.index[self.src]))
            )
            split = grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
            faces = np.vstack((kept, split))[:, ::-side]
            edges = [(a, b) for row in faces for a, b in zip(row, np.roll(row, -1))]
            self.assertEqual(len(set(edges)), 3 * 23)
            self.assertEqual(
                {(a, b) for a, b in edges if (b, a) not in edges},
                set(zip(rim, np.roll(rim, side))),
            )
            neighbours = self.index[
                [
                    [18, 5, 15, 4],
                    [5, 6, 13, 15],
                    [6, 7, 14, 13],
                    [1, 11, 0, 16],
                    [7, 17, 8, 14],
                    [15, 13, 12, 2],
                    [2, 12, 11, 1],
                    [4, 15, 2, 3],
                ]
            ]
            paths, _ = surface_network(np.vstack((neighbours, grid)))
            centers = [v for _, v, _ in paths if v != ids[4]]
            np.testing.assert_array_equal(
                sorted(centers), np.repeat(np.sort(ids[[0, 1, 2, 3, 5]]), 2)
            )

    def test_same_rim_different_donors_rejected(self):
        self.src[7:9] = [[13, 12, 15], [12, 2, 15]]
        with self.assertRaisesRegex(ValueError, "diagonal"):
            self.trace()

    def test_crease_missing_mapping_and_blink_anchors_rejected(self):
        with self.assertRaisesRegex(ValueError, "fold"):
            self.trace(hard=(0, 9, 10, 11))
        with self.assertRaisesRegex(ValueError, "fold"):
            self.trace(hard=(0, 9))
        self.index[4] = -1
        with self.assertRaisesRegex(ValueError, "controls"):
            self.trace()
        self.plan["orbit"]["blink"]["halo"]["nodes"][5] = 2
        with self.assertRaisesRegex(ValueError, "rail"):
            self.trace()

    def test_reconstruct_full_blink_key_not_just_offset(self):
        _, ids, hits, weights = malar_step_layout(np.arange(11), np.arange(11, 16), 16)
        p = np.zeros((16, 3), np.float32)
        p[:, 2] = 1.6
        p[[5, 6, 13, 15], 0] = [0.002, 0.001, 0.003, 0.002]
        verts = [SimpleNamespace(co=row.tolist()) for row in p]

        def lift(x, z, tag, gain):
            self.assertEqual(tag, "skin")
            return gain * x**2 * (z - 1.6)

        runtime = SimpleNamespace(closure_delta=lift)
        gain = 90
        offsets = {13: [0, 0, 1e-5], 15: [0, 0, 3e-5], 5: [0, 0, 7e-6]}

        def key(i, xyz):
            x, _, z = xyz.astype(float)
            delta = lift(x, z + 0.021, "skin", gain) + offsets.get(i, [0, 0, 0])[2]
            return float(np.float32(z + delta)) - z

        with patch.dict(sys.modules, {"semantic_eye_runtime": runtime}):
            old = np.array([key(i, row) for i, row in enumerate(p)])
            pos = malar_step_motion(verts, offsets, hits, weights, ids, gain)
            self.assertEqual(set(offsets), {5, 13, 15})
            self.assertEqual(offsets[5], [0, 0, 7e-6])
            expected = (old[hits] * weights).sum(1)
            actual = [key(i, row) for i, row in zip(ids, pos)]
            np.testing.assert_allclose(actual, expected, rtol=0, atol=6e-8)
            with self.assertRaisesRegex(ValueError, "halo"):
                malar_step_motion(
                    verts, {**offsets, 11: [0, 0, 0]}, hits, weights, ids, gain
                )
            offsets[13] = [0, 0, 0.001]
            with self.assertRaisesRegex(ValueError, "Excessive"):
                malar_step_motion(verts, offsets, hits, weights, ids, gain)


if __name__ == "__main__":
    unittest.main()
