"""Numerical regressions for continuous rows, independent of Blender."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jaw_flank import flank_layout
from surface_bands import (
    confluence_stations,
    detail_domain,
    fit_surface_bands,
    polish_surface,
    surface_network,
)
from surface_insets import fair_inset, inset_layouts, temple_fan

from surface_quality import corner_check


class Bands(unittest.TestCase):
    def setUp(self):
        y, x = np.indices((7, 7)).reshape(2, -1)
        self.p = np.column_stack((x * 4.0, y * 3.0, x * x * 0.06))
        self.p[24] += [1.1, -0.5, 0.2]
        self.delta = np.column_stack((x * 0.0, -y * 0.1, y * y * 0.02))
        self.cells = np.array(
            [[i, i + 1, i + 8, i + 7] for i in range(42) if i % 7 < 6]
        )
        self.free = np.flatnonzero((x > 0) & (x < 6) & (y > 0) & (y < 6))
        self.fork = {"ring": [2, 3, 10, 17, 24, 23, 16, 15, 14, 7, 0, 1]}

    def test_poles_and_crease_end_both_directions(self):
        paths, pairs = surface_network(self.cells.tolist())
        self.assertIn((23, 24, 25), paths)
        self.assertIn((17, 24, 31), paths)
        self.assertEqual(len(pairs), 40)
        for cells, hard in ((self.cells, {24}), (self.cells[:-1], set())):
            paths, _ = surface_network(cells.tolist(), hard)
            self.assertNotIn(24 if hard else 40, {j for _, j, _ in paths})
        with self.assertRaises(ValueError):
            surface_network([*self.cells.tolist(), self.cells[0].tolist()])

    def test_flank_reducers_keep_the_rim_and_crease_in_both_windings(self):
        from collections import Counter

        cells, split = flank_layout()
        for side in (-1, 1):
            triangles = [row[::side] for _, row in split]
            edges = Counter(
                (a, b) for row in triangles for a, b in zip(row, row[1:] + row[:1])
            )
            self.assertEqual(max(edges.values()), 1)
            self.assertEqual(
                {edge for edge in edges if edge[::-1] not in edges},
                {(i, (i + side) % 21) for i in range(21)},
            )
            self.assertEqual(edges[0, 5], 1)
            self.assertEqual(edges[5, 0], 1)
            covered = set()
            for quad in cells:
                pair = {i for i, t in enumerate(triangles) if set(t) <= set(quad)}
                self.assertEqual(len(pair), 2)
                self.assertEqual(len({split[i][0] for i in pair}), 1)
                self.assertFalse(covered & pair)
                covered.update(pair)
            self.assertEqual(len(triangles) - len(covered), 3)
            for i in range(21, 24):
                self.assertEqual(sum(i in q for q in cells), 3)

    def test_corner_check_detects_collapse_between_safe_endpoints(self):
        square = self.p[[0, 1, 8, 7]].copy()
        square[:, 2] = 0
        cells = [[0, 1, 2, 3]]
        # Halfway to a 180 degree turn the entire quad collapses.
        motion = -2 * square
        report = corner_check(square, motion, cells)
        self.assertEqual(report["neutral_nonpositive"] + report["open_nonpositive"], 0)
        self.assertEqual(report["uncertified"], 4)
        rotated = square[:, [1, 0, 2]] * [-1, 1, 1]
        self.assertEqual(
            corner_check(square, rotated - square, cells)["uncertified"], 0
        )

    def test_insets_follow_the_rim_not_vertex_numbers_or_winding(self):
        from collections import Counter
        from itertools import pairwise

        cells, triangles, hard = [], [], {0, 1}
        for offset in (10, 60):
            rim = list(range(offset, offset + 24))
            hard.update([rim[0], *rim[15:]])
            fan = rim[3:] + rim[:3]
            triangles.extend([fan[0], a, b] for a, b in pairwise(fan[1:]))
            # Mark the step end with the two exterior cells. The opposite
            # end of the protected rail has no such two-cell neighbour.
            a, b, c, d, e, f, g, h, i, j, k, l, m, n = range(offset + 24, offset + 38)
            cells.extend(
                [
                    [rim[0], rim[1], a, b],
                    [rim[1], rim[2], c, a],
                    [0, d, e, f],
                    [0, f, g, 1],
                    [1, g, h, i],
                    [g, f, j, h],
                    [0, k, l, d],
                    [d, l, m, n],
                ]
            )
        for a, b, c, d in cells:
            triangles.extend([[a, b, c], [c, d, a]])

        for direction in (1, -1):
            ids = np.random.default_rng(128).permutation(100)
            mapped = ids[np.array(triangles)[:, ::direction]].tolist()
            grid = ids[np.array(cells)[:, ::direction]].tolist()
            plans = inset_layouts(mapped[::-1], grid, set(ids[list(hard)]))
            self.assertEqual(len(plans), 4)
            for src, rim, panels, split, weights, removed in plans:
                lip = len(rim) == 6
                self.assertEqual(len(src), 4 if lip else 22)
                self.assertEqual(len(removed), 2 if lip else 0)
                self.assertEqual(len(panels), 3 if lip else 13)
                for w in weights:
                    self.assertAlmostEqual(sum(w.values()), 1)
                uses = Counter(
                    (a, b)
                    for _, face in split
                    for a, b in zip(face, face[1:] + face[:1])
                )
                self.assertEqual(max(uses.values()), 1)
                self.assertEqual(
                    {e for e in uses if e[::-1] not in uses},
                    {(i, (i + 1) % len(rim)) for i in range(len(rim))},
                )
                if lip:
                    self.assertEqual([rim[0], rim[5]], [ids[0], ids[1]])
                    self.assertNotIn((0, 3), uses)
                    self.assertNotIn((3, 0), uses)
                else:
                    self.assertIn(rim[0], {ids[10], ids[60]})

    def test_temple_fan_follows_opposite_edges_and_stops_at_a_crease(self):
        ids = np.random.default_rng(42).permutation(len(self.p))
        for winding in (1, -1):
            cells = ids[self.cells[:, ::winding]].tolist()
            paths, pairs = surface_network(cells)
            rows = temple_fan(np.asarray(paths), pairs, ids[9], ids[10])
            expected = ids[[[9, 10, 11], [16, 17, 18], [23, 24, 25]]]
            np.testing.assert_array_equal(rows[:, 1], expected[:, 1])
            np.testing.assert_array_equal(
                rows[:, [0, 2]], np.sort(expected[:, [0, 2]], axis=1)
            )
            paths, pairs = surface_network(cells, {ids[17]})
            with self.assertRaisesRegex(ValueError, "Broken temple fan"):
                temple_fan(np.asarray(paths), pairs, ids[9], ids[10])

    def test_fan_uses_the_pending_inset_but_not_locked_eye_neighbours(self):
        paths, pairs = surface_network(self.cells.tolist())
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        # The outer rail 9-10-11 has just been completed. The old surface
        # does not yet know about centre 10; the eye-side vertex 25 stays fixed.
        nodes = [
            0,
            1,
            2,
            3,
            4,
            36,
            37,
            38,
            39,
            32,
            31,
            30,
            8,
            9,
            10,
            5,
            6,
            13,
            20,
            27,
            34,
            41,
            48,
            47,
            29,
            22,
            15,
        ]
        plan = {"nodes": nodes, "removed": []}
        movable = np.setdiff1d(self.free, [10, 25])

        def fit(mask):
            p = self.p.copy()
            p[24] -= [1.1, -0.5, 0.2]
            fixed = p[25].copy()
            fair_inset(
                p,
                self.delta,
                triangles,
                self.cells,
                np.asarray(paths),
                plan,
                set(),
                polish_surface,
                pairs=pairs,
                movable=mask,
            )
            np.testing.assert_array_equal(p[25], fixed)
            self.assertEqual(corner_check(p, self.delta, self.cells)["uncertified"], 0)

        fit(movable)
        self.assertIn(10, plan["fan"]["free"])
        self.assertNotIn(25, plan["fan"]["free"])
        with self.assertRaisesRegex(ValueError, "locked centre"):
            fit(np.setdiff1d(movable, [17]))

    def test_inset_fairing_reduces_the_fold_in_both_poses_and_locks_the_seam(self):
        points = np.array(
            [
                [0, 0, 0],
                [4, 0, 0],
                [4, 6, 0],
                [2.4, 6, 0],
                [0.9, 6.1, 0],
                [0, 5, 0],
                [2.4, 3.8, 0.36],
                [4, 9, 0],
                [2.4, 9, 0],
                [0.9, 9, 0],
                [0, 9, 0],
            ]
        )
        motion = np.zeros_like(points)
        motion[6, 2] = 0.08
        motion[7:, 1] = -0.5
        cells = [
            [0, 1, 6, 5],
            [1, 2, 3, 6],
            [3, 4, 5, 6],
            [3, 2, 7, 8],
            [4, 3, 8, 9],
            [5, 4, 9, 10],
        ]
        grid = np.asarray(cells)
        triangles = grid[:, [1, 2, 3, 3, 0, 1]].reshape(-1, 3)
        hard = {0, 5, 10}
        paths = np.asarray(surface_network(cells, hard)[0])
        plan = {
            "nodes": list(range(7)),
            "removed": [(0, [0, 1, 2, 3]), (1, [0, 3, 4, 5])],
        }
        start = points.copy()

        def peak(x):
            a, b, c = x[triangles].transpose(1, 0, 2)
            n = np.cross(b - a, c - a)
            n /= np.linalg.norm(n, axis=1, keepdims=True)
            return np.linalg.norm(n[:6, :2], axis=1).max()

        args = points, motion, triangles, grid, paths, plan
        with self.assertRaisesRegex(ValueError, "protected"):
            fair_inset(*args, hard | {6}, polish_surface, pairs=[], movable=[])
        np.testing.assert_array_equal(points, start)
        fair_inset(*args, hard, polish_surface, pairs=[], movable=[])
        fixed = [0, 5, 7, 8, 9, 10]
        np.testing.assert_array_equal(points[fixed], start[fixed])
        for offset in (0, motion):
            self.assertLess(peak(points + offset), peak(start + offset))
        self.assertEqual(corner_check(points, motion, cells)["uncertified"], 0)

    def test_detail_finds_speech_only_crowding_and_respects_the_fork(self):
        points = self.p.copy()
        points[:, 2] = 0
        points[24] = (points[23] + points[25]) / 2
        paths, _ = surface_network(self.cells.tolist())
        motion = np.zeros_like(points)
        fork = [{"ring": [17], "free": [25]}]

        def locate():
            return detail_domain(
                points, motion, self.cells, paths, self.free, set(), fork
            )

        self.assertEqual(locate()[0].size, 0)
        motion[24, 0] = 2.7
        active, wedges = locate()
        self.assertIn(24, active)
        self.assertTrue({17, 25, 8}.isdisjoint(active))
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        shift, _, _ = polish_surface(
            points,
            points,
            points,
            motion,
            self.cells,
            paths,
            active,
            triangles,
            set(),
            finish=True,
            wedges=wedges,
        )
        result = points.copy()
        result[active] += shift

        def ratio(p):
            l, r = np.linalg.norm(np.diff((p + motion)[[23, 24, 25]], axis=0), axis=1)
            return l / r

        self.assertLess(ratio(result), ratio(points) - 0.1)
        self.assertEqual(corner_check(result, motion, self.cells)["uncertified"], 0)

    def test_detail_finds_a_wedge_without_continuing_through_a_pole(self):
        # Six quads around 0; only the opposite vertex 2 is trivalent.
        cells = [[0, i, i + 1, i + 2] for i in range(1, 12, 2)]
        cells[-1][-1] = 1
        cells += [[2, 1, 13, 14], [2, 14, 15, 3]]
        p = self.p.copy()
        p[:, 2] = 0
        for winding in (1, -1):
            q = np.array(cells)[:, ::winding]
            active, mask = detail_domain(
                p, p * 0, q, [(29, 30, 31)], np.arange(1, 16), {0}, []
            )
            self.assertIn(2, active)
            self.assertNotIn(0, active)
            np.testing.assert_array_equal(q[mask], [0])
            self.assertEqual(np.roll(q, 2, axis=1)[mask].item(), 2)

    def test_polish_corrects_a_local_spike_without_moving_anchors(self):
        paths, _ = surface_network(self.cells.tolist())
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        original = self.p.copy()
        original[24] -= [1.1, -0.5, 0.2]
        free = np.array([24])
        delta, _, _ = polish_surface(
            self.p,
            original,
            original,
            self.delta,
            self.cells,
            paths,
            free,
            triangles,
            set(),
        )
        result = self.p.copy()
        result[free] += delta
        self.assertLess(np.linalg.norm(result[24] - original[24]), 0.1)
        self.assertEqual(corner_check(result, self.delta, self.cells)["uncertified"], 0)

    def test_corner_repair_does_not_depend_on_triangulation_hiding_a_dent(self):
        points = self.p.copy()
        points[:, 2] = 0
        points[8] = 0.49 * (points[1] + points[7])
        motion = np.zeros_like(points)
        paths, _ = surface_network(self.cells.tolist())
        self.assertEqual(
            corner_check(points, motion, self.cells)["affected_cells"], [[0, 1, 8, 7]]
        )
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        free = np.array([8])
        correction, _, _ = polish_surface(
            points, points, points, motion, self.cells, paths, free, triangles, set()
        )
        points[free] += correction
        self.assertEqual(corner_check(points, motion, self.cells)["uncertified"], 0)

    def test_fork_uses_adjacent_rails_but_not_crossings_or_crease(self):
        # A boundary spoke reaches a crease after two ordinary stations.
        paths, pairs = surface_network(self.cells.tolist(), {17})
        selected = confluence_stations(self.p, paths, pairs, [self.fork])
        self.assertEqual(
            {paths[k] for k in selected},
            {(v - 1, v, v + 1) for v in (8, 9, 15, 16, 22, 23)},
        )
        with self.assertRaisesRegex(ValueError, "Missing outgoing"):
            paths, pairs = surface_network(self.cells.tolist(), {15})
            confluence_stations(self.p, paths, pairs, [self.fork])

    def test_finish_respects_a_hinge_visible_only_during_speech(self):
        points = self.p.copy()
        points[:, 2] = 0
        points[24] = 2 * points[23] - points[22]
        delta = np.zeros_like(points)
        delta[24, 2] = 0.66
        paths, _ = surface_network(self.cells.tolist())
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)

        def finish(p, d):
            shift, _, _ = polish_surface(
                p,
                p,
                p,
                d,
                self.cells,
                paths,
                np.array([24]),
                triangles,
                set(),
                finish=True,
            )
            return shift[0]

        # Swapping the two endpoints must not turn off the hinge correction.
        shift = finish(points, delta)
        np.testing.assert_allclose(shift, finish(points + delta, -delta), atol=1e-5)
        self.assertLess(shift[2], -0.001)
        self.assertGreater(shift[2], -0.02)

    def test_finish_opens_a_convex_but_nearly_flat_corner(self):
        p = self.p.copy()
        p[:, 2] = 0
        p[8] = 0.505 * (p[1] + p[7])
        delta = np.zeros_like(p)
        delta[8] = [0.2, 0.2, 0.2]
        paths, _ = surface_network(self.cells.tolist())
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        self.assertEqual(corner_check(p, delta, self.cells)["uncertified"], 0)
        shift, _, _ = polish_surface(
            p,
            p,
            p,
            delta,
            self.cells,
            paths,
            np.array([8]),
            triangles,
            set(),
            finish=True,
        )
        p[8] += shift[0]
        for pose in (p, p + delta):
            edges = pose[[1, 7]] - pose[8]
            cosine = np.dot(*edges) / np.prod(np.linalg.norm(edges, axis=1))
            self.assertLess(abs(cosine), 0.5)
        self.assertEqual(corner_check(p, delta, self.cells)["uncertified"], 0)

    def test_refinement_opens_a_nearly_flat_fork_sector(self):
        paths, pairs = surface_network(self.cells.tolist(), {17})
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        p = self.p.copy()
        p[7] = p[14] + [-3, -0.5, 0]
        free = np.append(self.free, 14)
        correction, _, _ = fit_surface_bands(
            p, self.delta, triangles, paths, pairs, free, original=p, forks=[self.fork]
        )
        fitted = p.copy()
        fitted[free] += correction

        def corner(points):
            edges = points[[15, 7]] - points[14]
            cos = np.dot(*edges) / np.prod(np.linalg.norm(edges, axis=1))
            return np.degrees(np.arccos(cos))

        for offset in (0, self.delta):
            self.assertGreater(corner(p + offset), 165)
            self.assertLess(corner(fitted + offset), 155)

    def test_renumbering_cannot_change_taper_direction(self):
        def solve(ids):
            inv = np.argsort(ids)
            cells = ids[self.cells]
            paths, pairs = surface_network(cells.tolist())
            triangles = cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
            free = np.sort(ids[self.free])
            points = self.p[inv].copy()
            original = points.copy()
            shift, _, _ = fit_surface_bands(
                points, self.delta[inv], triangles, paths, pairs, free
            )
            points[free] += shift
            broad = points[ids]
            correction, cost, _ = fit_surface_bands(
                points,
                self.delta[inv],
                triangles,
                paths,
                pairs,
                free,
                original=original,
            )
            self.assertLess(cost[1], cost[0])
            points[free] += correction
            return broad, points[ids]

        broad, fitted = solve(np.arange(len(self.p)))
        first, other = solve(np.random.default_rng(42).permutation(len(self.p)))
        np.testing.assert_allclose(broad, first, atol=1e-5)
        # The second pass activates one-sided penalties at the first
        # solution. Bound order-dependent line search noise to one micron.
        np.testing.assert_allclose(fitted, other, atol=1e-3, rtol=0)
        border = np.setdiff1d(np.arange(len(self.p)), self.free)
        np.testing.assert_array_equal(fitted[border], self.p[border])

        def roughness(p):
            q = p.reshape(7, 7, 3)
            return sum(np.linalg.norm(np.diff(q, n=2, axis=i)) for i in (0, 1))

        for offset in (0, self.delta):
            self.assertLess(roughness(fitted + offset), roughness(self.p + offset))


if __name__ == "__main__":
    unittest.main()
