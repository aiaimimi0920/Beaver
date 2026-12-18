"""Topology, motion and derivative checks for the independent face profile."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_malar_buffer import check_mixed_keys
from profile_projection import lower_envelope

from commissure_fan import commissure_fan, commissure_rim
from malar_buffer import buffer_nodes
from profile_fit import fair_profile
from profile_normals import fold_normals, guide_fold_axes
from profile_outline import contour_penalty
from profile_ribbon import balance_ribbon, rail_pressure
from surface_bands import _surface_links, surface_network
from surface_profile import bridge_profile, return_profile


def grid(height):
    ids = np.arange(7 * height).reshape(height, 7)
    cells = np.stack((ids[:-1, :-1], ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1]), axis=-1)
    return ids, cells.reshape(-1, 4)


class Profile(unittest.TestCase):
    def test_share_only_the_motion_of_unambiguous_pairs(self):
        rest = np.array([[-2.0, 4, 1], [1, 5, 2], [-1, 5, 2.01], [2, 4, 1.02]])
        points = rest.copy()
        points[1] += [1, 0.5, 0]
        points[2] += [-1, 0, 0.2]
        changes = [
            {"side": s, "transition": {"exit": {"active": ids}}}
            for s, ids in ((1, [1, 3]), (-1, [0, 2]))
        ]
        with self.assertRaisesRegex(ValueError, "Protected"):
            balance_ribbon(rest, points, changes, {1})
        bad = rest.copy()
        bad[3] = bad[1]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            balance_ribbon(bad, points, changes, set())
        report = balance_ribbon(rest, points, changes, set())
        self.assertEqual(report["pairs"], 2)
        np.testing.assert_allclose(points[1] - rest[1], [1, 0.25, 0.1])
        np.testing.assert_allclose(points[2] - rest[2], [-1, 0.25, 0.1])
        np.testing.assert_array_equal(points[[0, 3]], rest[[0, 3]])

    def test_return_is_local_and_bridge_cannot_overshoot(self):
        x = np.arange(10, dtype=float)
        line = np.stack((x, x * 2, x * 0.1), axis=1)
        old = line.copy()
        flip = np.array([-1, 1, 1])
        right = return_profile(line, 1)
        np.testing.assert_array_equal(right[[0, -1]], old[[0, -1]])
        np.testing.assert_allclose(return_profile(line * flip, -1), right * flip)
        a = bridge_profile(line[-5:])
        np.testing.assert_allclose(bridge_profile((line * flip)[-5:]), a * flip)
        np.testing.assert_array_equal(line, old)
        with self.assertRaisesRegex(ValueError, "transition"):
            bridge_profile(line[-5:][::-1])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            lower_envelope(line, np.array([[0, 1, 4], [1, 3, 6]]), 1)

    def test_fan_preserves_the_seal_and_follows_local_frame(self):
        # Tip, seams and wings are deliberately not in vertex number order.
        ids = np.array([5, 2, 1, 4, 0, 3])
        points = np.array(
            [[0.0, 1, 1], [0, 2, -1], [1, 2, -1], [1, 1, 1], [1, 0, 0], [2, 1, 0]]
        )
        move = points.copy()
        lip = set(ids[[0, 1, 5]])
        cells = [ids[[5, 4, 3, 0]].tolist(), ids[[0, 1, 2, 3]].tolist()]
        nodes, _ = commissure_rim(cells, lip, points, move, 1)
        self.assertEqual(nodes, ids.tolist())
        with self.assertRaisesRegex(ValueError, "two original"):
            commissure_rim(cells[:1], lip, points, move, 1)
        uv = np.random.default_rng(42).random((6, 3, 2))
        p, d = points[ids], move[ids]
        quads, base, motion, maps = commissure_fan(p, d, uv)
        self.assertEqual(len(quads), 5)
        for src, dst in ((p, base), (d, motion), (uv, maps)):
            np.testing.assert_array_equal(src[[0, 1, 5]], dst[[0, 1, 5]])
        np.testing.assert_array_equal(d, motion[:6])
        for i in range(3):
            self.assertTrue((maps[6:, i] >= uv[:, i].min(0)).all())
            self.assertTrue((maps[6:, i] <= uv[:, i].max(0)).all())
        shift = np.array([25.0, 10.0, -3.0])
        mirror = np.array([-1.0, 1.0, 1.0])
        _, other, keys, _ = commissure_fan(2 * p * mirror + shift, 2 * d * mirror, uv)
        np.testing.assert_allclose(other, 2 * base * mirror + shift)
        np.testing.assert_allclose(keys, 2 * motion * mirror)

    def test_malar_buffer_stops_at_a_crease_or_locked_eye(self):
        ids, cells = grid(16)
        paths = surface_network(cells.tolist(), set())[0]
        orbit = {
            "strip": ids[1:12, 1:5],
            "blink": {"lanes": ids[9:13, 2:4]},
            "locked": [],
        }
        np.testing.assert_array_equal(buffer_nodes(orbit, paths, set()), ids[7:15, 2:5])
        with self.assertRaisesRegex(ValueError, "Protected"):
            buffer_nodes(orbit, paths, {ids[14, 4]})
        orbit["locked"] = [ids[7, 2]]
        with self.assertRaisesRegex(ValueError, "Protected"):
            buffer_nodes(orbit, paths, set())
        orbit["locked"] = []
        with self.assertRaisesRegex(ValueError, "Broken"):
            buffer_nodes(orbit, [t for t in paths if t[1] != ids[13, 3]], set())

    def test_independent_keys_can_fold_a_quad_that_each_key_preserves(self):
        p = np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
        cells = np.array([[0, 1, 2, 3]])
        keys = np.zeros((3, 4, 3))
        keys[0, 2, 0] = -0.6
        keys[1, 2, 0] = -0.2
        check = check_mixed_keys(p, keys, cells)
        self.assertEqual(check["mixed"], 1)
        self.assertGreater(check["min_relative_bound"], 0)
        keys[1, 2, 0] = -0.6
        with self.assertRaisesRegex(ValueError, "mixed"):
            check_mixed_keys(p, keys, cells)
        keys[2, 0, 0] = 0.05
        with self.assertRaisesRegex(ValueError, "Both blink"):
            check_mixed_keys(p, keys, cells)

    def test_folding_preserves_signed_split_and_rejects_a_third_chart(self):
        half = np.array(
            [[9.0, -72, 1530], [8, -71, 1535], [8, -70, 1537], [10, -71, 1536]]
        )
        points = np.vstack([half, half * [-1, 1, 1]])
        faces = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 1]])
        faces = np.vstack([faces, faces[:, ::-1] + 4])
        tags = np.array([1, 1, 2] * 2)
        normals = np.tile([0.0, 0.0, -1.0], (*faces.shape, 1))
        normals[tags == 2] = [0.0, -0.28, -0.96]
        bad = normals.copy()
        bad[1, 0] = [0.0, 0.28, -0.96]
        with self.assertRaisesRegex(ValueError, "third chart"):
            fold_normals(points, faces, tags, bad)
        folds = fold_normals(points, faces, tags, normals)
        self.assertEqual(len(folds), 2)
        before = normals.copy()

        def axis(_, faces, field, ids, scale):
            return {
                i: np.array([0.06, -0.13, -np.sqrt(1 - 0.06**2 - 0.13**2)]) for i in ids
            }

        guide_fold_axes(points, faces, tags, normals, {}, folds, axis)
        for i, base, target in folds:
            self.assertTrue(0 < target < base)
            a, b = before[faces == i], normals[faces == i]
            self.assertGreater(np.linalg.norm(a - b), 0)
            np.testing.assert_allclose(a @ a.T, b @ b.T, atol=1.0e-12)
            self.assertGreater(np.cross(b[0], b[-1]) @ np.cross(a[0], a[-1]), 0)
        np.testing.assert_array_equal(before[faces % 4 != 0], normals[faces % 4 != 0])

    def test_midline_support_is_independent_of_face_order_and_valence(self):
        # A fixed point on the centerline bounds two skin charts per side.
        # One chart contributes two faces and the other only one.
        x = np.array([0, 1, 2, 1, 2, -1, -2, -1, -2])
        points = np.column_stack((x, np.zeros((len(x), 2))))
        faces = np.array([[0, 1, 2], [0, 2, 3], [0, 4, 1]])
        faces = np.vstack((faces, np.where(faces, faces + 4, 0)[:, ::-1]))
        tags = np.array([1, 1, 2] * 2)
        normals = np.tile([0.0, 0.0, -1.0], (*faces.shape, 1))
        normals[tags == 2] = [0.0, -0.28, -0.96]
        mean = np.array([0.0, -0.28, -1.96])

        def support(_, local, source, ids, scale):
            np.testing.assert_allclose(source[0], mean / np.linalg.norm(mean))
            return {i: source[0] for i in ids}

        for order in (np.arange(6), np.array([2, 1, 0, 4, 5, 3])):
            corners = normals[order]
            guide_fold_axes(
                points,
                faces[order],
                tags[order],
                corners,
                {},
                [(1, 18, 12), (5, 18, 12)],
                support,
            )
            np.testing.assert_allclose(corners, normals[order], atol=1e-12)

    def test_exit_gradient_through_contour_spacing_and_grid(self):
        ids, cells = grid(3)
        paths = np.asarray(surface_network(cells.tolist(), set())[0])
        tris = cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        pairs = tris[_surface_links(tris, set()).T]
        turns = np.stack((np.roll(cells, 1, 1), cells, np.roll(cells, -1, 1)), -1)
        rng = np.random.default_rng(317)
        row, col = np.indices(ids.shape)
        x = np.array([0, 2, 4, 4.7, 7, 9, 11])[col] + 0.7 * row
        p = np.stack((x, 2 * row, 0.06 * x**2), axis=-1).reshape(-1, 3)
        p += rng.normal(0, 0.15, p.shape)
        motion = rng.normal(0, 0.08, p.shape)
        active = ids[:, 1:-1].ravel()
        chain = np.array(
            [[t, *ids[2, j : j + 3]] for t in range(5) for j in range(5)]
        ).T

        def pressure(nodes, samples):
            env = contour_penalty(nodes, samples, chain, 1)
            return rail_pressure(nodes, samples, ids, env, preserve=True)

        def inspect_gradient(fn, shape, _):
            x = rng.normal(0, 0.13, shape)
            x[1, 1] = 1.87
            _, grad = fn(x)
            for vec in rng.normal(size=(5, *shape)):
                dx = vec * 1.0e-6
                slope = (fn(x + dx)[0] - fn(x - dx)[0]) / 2.0e-6
                np.testing.assert_allclose(
                    slope, np.sum(grad * vec), rtol=5.0e-6, atol=1.0e-6
                )
            return True

        self.assertTrue(
            fair_profile(
                p,
                motion,
                paths,
                pairs,
                active,
                np.zeros_like(p[active]),
                inspect_gradient,
                rails=np.zeros(len(paths), dtype=bool),
                turns=turns.reshape(-1, 3),
                contour=pressure,
                stage="exit",
            )
        )


if __name__ == "__main__":
    unittest.main()
