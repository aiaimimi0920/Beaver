"""Regression checks for an oriented, mirrored malar landing and its moving surface."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jaw_diagonal import jaw_split
from lower_relief import relief_routes, relief_shape
from malar_chart import malar_chart, malar_endpoints, malar_handles
from surface_overlay import directed_rim, edges
from verify_lid_sweep import hinge_tracks
from weave_surface import lighting


def fixture(side):
    rng = np.random.default_rng(401 + side)
    ids = rng.permutation(140) + 100
    cells = ids[
        [
            [16, 20, 1, 0],
            [4, 5, 6, 13],
            [14, 6, 7, 8],
            [11, 15, 9, 10],
            [15, 14, 8, 9],
            [15, 12, 13, 14],
            [2, 3, 12, 1],
            [3, 4, 13, 12],
        ]
    ]
    faces = ids[
        [
            [14, 13, 6],
            [15, 0, 12],
            [15, 13, 14],
            [11, 0, 15],
            [0, 1, 12],
            [15, 12, 13],
            [6, 8, 14],
            [6, 7, 8],
        ]
    ]
    tail = ids[[18, 19, 10, 11, 0, 16, 17, 21, 22]]
    grid = ids[30:93]
    rows = grid[:27].reshape(9, 3)
    paths = np.vstack(
        [rows, np.column_stack([rows[:, 1:], tail]), [rows[5, 2], tail[5], ids[20]]]
    )
    return ids, dict(
        lower=grid,
        side=side,
        cells=rng.permutation(cells)[:, ::side],
        faces=rng.permutation(faces)[:, ::side],
        hard=set(ids[5:8]),
        follow=relief_routes(rng.permutation(paths)),
        split=jaw_split,
    )


class Landing(unittest.TestCase):
    def test_two_mirrored_disks_retain_rim_donors_and_the_adjacent_quad(self):
        for side in (-1, 1):
            ids, data = fixture(side)
            plan = malar_chart(**data)
            old = data["faces"]
            new = old.copy()
            new[plan.slots] = plan.cuts
            self.assertEqual(directed_rim(old), directed_rim(new))
            self.assertEqual(len(directed_rim(new)), 10)
            self.assertEqual(np.count_nonzero((new != old).any(1)), 5)
            self.assertEqual(len(set(plan.active)), 28)
            np.testing.assert_array_equal(plan.active[-4:], ids[12:16])
            np.testing.assert_array_equal(plan.rim, ids[[11, 0, 1, 12, 13, 6, 14, 15]])
            self.assertTrue(plan.protected.isdisjoint(plan.active))
            claims = np.array(
                [np.isin(new, q).all(1) for q in [*plan.woven, plan.neighbor]]
            )
            np.testing.assert_array_equal(claims.sum(1), 2)
            np.testing.assert_array_equal(claims.sum(0), 1)
            self.assertEqual(
                set.intersection(*map(set, new[claims[-1]])), set(ids[[7, 14]])
            )

    def test_refuse_backwards_or_ambiguous_edges_and_wrong_diagonal(self):
        ids, data = fixture(1)
        with self.assertRaises(ValueError):
            malar_chart(**dict(data, side=-1))
        duplicate = np.vstack([data["faces"], ids[[0, 1, 12]]])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            malar_chart(**dict(data, faces=duplicate))
        faces = data["faces"].copy()
        faces[np.isin(faces, ids[[6, 7, 8, 14]]).all(1)] = ids[[[7, 8, 14], [7, 14, 6]]]
        with self.assertRaisesRegex(ValueError, "transverse"):
            malar_chart(**dict(data, faces=faces))
        for mask in (data["hard"] | {ids[15]}, data["hard"] - {ids[6]}):
            with self.assertRaisesRegex(ValueError, "protected"):
                malar_chart(**dict(data, hard=mask))

    def test_float32_speech_and_blink_mask_survive_an_unequal_lift(self):
        handles = malar_handles()
        live = handles[1].any(1)
        self.assertEqual(live.sum(), 17)
        original = np.tile([0.068, -0.062, 1.595], (28, 1)).astype(np.float32)
        speech = np.full_like(original, 1.1e-7)
        other = original * [-1, 1, 1]
        other[-4:, 1] += 0.00008

        def lift(p):
            return (p[:, 0] - 0.067) * 0.05 + (p[:, 2] - 1.594) * 0.13

        offset = np.zeros_like(original, dtype=float)
        offset[live, 2] = 0.001
        offset[:, 2] -= lift(original.astype(float))
        args = (
            original.astype(float),
            other,
            speech.astype(float),
            offset,
            1,
            handles,
            lift,
            relief_shape,
        )
        rest, change, delta = malar_endpoints(*args)
        self.assertGreater(abs(lift(rest) - lift(args[0])).max(), 1e-5)
        change[:, 2] += lift(rest)
        stored = (rest + change).astype(np.float32) - rest
        np.testing.assert_array_equal(stored.any(1), live)
        np.testing.assert_allclose(delta, handles[1], rtol=0, atol=0.00012)
        moved = rest.astype(np.float32)
        np.testing.assert_array_equal(
            (original + speech) - original, (moved + speech) - moved
        )
        offset[1, 2] += 0.0002
        with self.assertRaisesRegex(ValueError, "blink mask"):
            malar_endpoints(*args)


class SpatialComparison(unittest.TestCase):
    def test_fold_identity_survives_a_reordered_fan_and_changed_opposite_tip(self):
        tris = np.array([[1, 0, 2], [2, 0, 3], [3, 0, 4]])
        other = tris[::-1].copy()
        other[0, 2] = 5
        old, first = hinge_tracks(tris, [0], set())
        new, second = hinge_tracks(other, [0], set())
        self.assertEqual(old, [(0, 2), (0, 3)])
        self.assertEqual(old, new)
        self.assertIn(4, first[1])
        self.assertIn(5, second[1])
        self.assertEqual(hinge_tracks(other, [0], {0, 2})[0], [(0, 3)])

    def test_lighting_checks_the_crossing_not_just_the_shared_vertices(self):
        p = np.array(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]
        )
        faces = [np.array([[0, 1, 2], [2, 3, 0]]), np.array([[1, 2, 3], [3, 0, 1]])]
        lines = [edges(f)[0] for f in faces]
        normal = np.tile([0.0, 0.0, 1.0], (4, 1))
        normal[0] = [0.28, 0, 0.96]
        angles = lighting(
            [p, p], faces, lines, [normal, normal], np.eye(3)[:2], np.arange(4)
        )
        self.assertEqual(len(angles), 5)
        self.assertEqual((angles > 1e-6).sum(), 1)
        self.assertGreater(angles.max(), 8)


if __name__ == "__main__":
    unittest.main()
