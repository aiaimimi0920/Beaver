"""Synthetic, independently numbered jaw stations and oblique projections."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compare_jaw_views import aligned, distribution
from diagonal_audit import separation
from jaw_contours import lower_edge, turns
from jaw_diagonal import jaw_split
from jaw_envelope import envelope_chart
from jaw_polish import oblique_chart, polish_chart
from lower_relief import relief_axis, relief_routes


class Anchors(unittest.TestCase):
    def setUp(self):
        labels = np.random.default_rng(905).permutation(120)
        grid = labels[:66].reshape(6, 11)
        self.rails = grid[:3]
        self.expected = grid[2:, -2:-5:-1]
        self.hard = set(grid[:3, -1])
        self.routes = []
        for line in [*grid, *grid.T]:
            self.routes.extend(zip(line, line[1:], line[2:]))
        rim, inside = labels[66:79], labels[79:88]
        self.sole = {"rim": rim, "inside": inside}
        front, back = rim[8:10]
        lead = inside[6]
        crest, outer, lip, join, heel, high, anchor, end, stop = labels[88:97]
        self.hard.add(anchor)
        self.cells = np.array(
            [
                [lead, front, crest, back],
                [back, crest, lip, join],
                [crest, outer, anchor, lip],
                [lip, anchor, end, high],
                [front, heel, outer, crest],
                [lead, front, rim[7], inside[8]],
            ]
        )
        self.routes.extend(
            [
                (back, crest, outer),
                (front, crest, lip),
                (lead, front, heel),
                (crest, lip, high),
                (front, rim[7], rim[6]),
                (front, lead, inside[4]),
                (outer, heel, stop),
            ]
        )
        self.cut = [back, crest, lip, join]

    def chart(self):
        return envelope_chart(
            self.rails,
            self.sole,
            self.cells,
            self.hard,
            relief_routes(self.routes),
            relief_axis,
        )

    def test_follow_actual_stations(self):
        grid, flank = self.chart()
        np.testing.assert_array_equal(grid, self.expected)
        np.testing.assert_array_equal(flank[[2, 3, 5, 7]], self.cut)
        self.assertEqual(len(set(np.r_[grid.ravel(), flank])), 28)

    def test_reject_ambiguous_corner_or_broken_continuation(self):
        self.cells = np.vstack((self.cells, self.cells[-1]))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.chart()
        self.cells = self.cells[:-1]
        self.routes.pop()
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.chart()

    def test_no_moving_a_protected_station(self):
        self.hard.add(self.cut[-1])
        with self.assertRaisesRegex(ValueError, "protected"):
            self.chart()


class Heel(unittest.TestCase):
    def setUp(self):
        labels = np.random.default_rng(907).permutation(128)
        self.grid = labels[:16].reshape(4, 4)
        self.tail = labels[16:24]
        self.flank = f = labels[24:40]
        self.index = labels[40:].copy()
        self.index[1] = f[6]
        self.bands = {"flanks": [{"nodes": list(range(i, i + 24))} for i in [24, 0]]}
        n = self.index
        self.sole = {"rim": [*self.grid[1:, 3], *self.tail[3:5]]}
        ridge, edge, corner, turn, back, stop = n[48:54]
        end, near, outer = self.tail[-3:]
        self.routes = [
            *self.grid[:, 1:],
            *zip(*self.grid[2:, :3], self.tail[:3], strict=True),
            *(self.tail[i : i + 3] for i in range(1, 4)),
            (f[3], f[4], ridge),
            (f[1], f[8], edge),
            (f[8], f[15], corner),
            (f[12], f[15], turn),
            (edge, turn, back),
            (f[12], f[14], stop),
            (f[8], edge, n[19]),
            (ridge, edge, turn),
            (stop, back, turn),
            (n[9], n[8], n[7]),
            (n[8], n[7], n[6]),
            (n[2], n[3], n[4]),
            (f[0], f[11], near),
            (back, stop, end),
            (f[11], near, end),
            (f[14], near, outer),
        ]

    def chart(self, *hard):
        return polish_chart(
            self.grid[:, :3],
            self.flank,
            self.sole,
            self.bands,
            self.index,
            relief_routes(self.routes),
            set(hard),
        )

    def test_find_the_matching_collar_and_stop_before_the_neck(self):
        grid, bank, tail = self.chart()
        np.testing.assert_array_equal(grid, self.grid)
        np.testing.assert_array_equal(tail, self.tail)
        np.testing.assert_array_equal(bank[9:25], self.flank)
        np.testing.assert_array_equal(bank[:4], self.index[[20, 8, 9, 19]])
        self.bands["flanks"].reverse()
        np.testing.assert_array_equal(self.chart()[1], bank)
        with self.assertRaisesRegex(ValueError, "protected"):
            self.chart(tail[-1])

    def test_reject_wrong_rim_or_disconnected_return(self):
        self.sole["rim"][3] = self.tail[0]
        with self.assertRaisesRegex(ValueError, "rear jaw"):
            self.chart()
        self.sole["rim"][3] = self.tail[3]
        self.routes.pop()
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.chart()


class Oblique(unittest.TestCase):
    def setUp(self):
        labels = np.random.default_rng(9071).permutation(76)
        self.grid = labels[:16].reshape(4, 4)
        self.bank = b = labels[16:47]
        self.tail = labels[47:55]
        self.extra = e = labels[55:]
        self.sole = {"rim": [*b[:10], e[0], e[6], e[20]]}
        self.cells = np.array([[b[29], e[3], e[5], b[15]]])
        self.paths = []
        for line in (
            [b[11], b[16], e[1], e[16]],
            [b[14], b[16], e[2]],
            [e[6], e[0], e[2], e[13], e[14]],
            [b[14], b[18], e[15]],
            [b[15], b[18], e[1], e[13]],
            [e[14], e[16], e[15], e[5]],
            [b[15], b[29], e[4]],
            [e[3], b[29], e[18]],
            [e[5], e[3], e[19]],
            [e[19], e[4], e[17]],
            [e[0], e[6], e[20], self.grid[0, -1]],
            [b[3], e[8], e[11], e[12]],
            [b[24], b[27], e[8], e[10]],
            [b[25], b[26], e[11], e[7]],
            [b[28], e[12], e[9]],
            [e[9], e[7], e[10]],
        ):
            self.paths.extend(zip(line, line[1:], line[2:]))

    def chart(self, *locked):
        return oblique_chart(
            self.grid,
            self.bank,
            self.tail,
            self.sole,
            relief_routes(self.paths),
            set(locked),
            self.cells,
        )

    def test_follow_both_rims_around_the_two_poles(self):
        np.testing.assert_array_equal(self.chart(), self.extra)
        with self.assertRaisesRegex(ValueError, "protected"):
            self.chart(self.extra[7])
        self.cells[0, 1] = self.tail[0]
        with self.assertRaises(ValueError):
            self.chart()

    def test_reject_ambiguous_pole_and_wrong_rear_direction(self):
        cells = self.cells
        self.cells = np.vstack((cells, cells[:, ::-1]))
        with self.assertRaises(ValueError):
            self.chart()
        self.cells = cells
        self.paths[-1] = (*self.paths[-1][:2], self.tail[-1])
        with self.assertRaisesRegex(ValueError, "oblique"):
            self.chart()


class Saddle(unittest.TestCase):
    def test_equal_height_chin_depth_without_refitting_each_pose(self):
        x = np.array([[0, -10, 4], [1, -8, 6], [-1, -8, 6]], dtype=float)
        reference = np.vstack((x, x[0])) * 0.2 + [0, 52, -1]
        result = aligned(reference, x)
        np.testing.assert_allclose(result[:3, :2], x[:, :2], atol=1e-10)
        np.testing.assert_allclose(result[1] - result[0], x[1] - x[0])
        reference[-1, 0] = 2
        with self.assertRaisesRegex(ValueError, "central chin"):
            aligned(reference, x)
        sample = distribution(np.array([2.0, 5.0, -1.0, -2.0]))
        self.assertAlmostEqual(sample["rms_deg"], np.sqrt(1.25))
        self.assertEqual(sample["over_one_degree"], 1)

    def test_signed_turn_finds_occluded_edge_switch_not_convex_hull(self):
        x = np.array([0, 6, 0, 6, 3, 3], float)
        y = np.array([0, 6, 6, 0, 5, 3], float)
        edges = np.array([[0, 1], [3, 2], [4, 5]])
        sample = np.arange(0, 6.01, 0.125)
        z = lower_edge(x, y, edges, sample)
        np.testing.assert_allclose(z, np.minimum(sample, 6 - sample))
        stations, delta = turns(z)
        self.assertEqual(stations.item(), 3)
        self.assertAlmostEqual(delta.item(), -90)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            turns(z[:-1])
        y[5] = -1
        self.assertEqual(lower_edge(x, y, edges, sample)[24], -1)
        with self.assertRaisesRegex(ValueError, "Missing"):
            lower_edge(x, y, edges, np.r_[sample, 7])

    def test_unchanged_boundary_for_either_face_order_and_winding(self):
        q = np.array([11, 86, 45, 37])
        old = q[[[0, 1, 3], [3, 1, 2]]]
        for side in (-1, 1):
            for order in (-1, 1):
                source = old[::order, ::side]
                slots, result = jaw_split(q, q[None, ::side], source)
                np.testing.assert_array_equal(slots, [0, 1])
                self.assertEqual(set.intersection(*map(set, result)), set(q[::2]))
                for u, v in zip(q, np.roll(q, -side)):
                    self.assertEqual(
                        sum((u, v) in list(zip(f, np.roll(f, -1))) for f in result), 1
                    )
        with self.assertRaisesRegex(ValueError, "transverse"):
            jaw_split(q, q[None], result)
        with self.assertRaisesRegex(ValueError, "in use"):
            jaw_split(q, q[None], np.vstack([old, [11, 45, 126]]))
        with self.assertRaisesRegex(ValueError, "Invalid"):
            jaw_split(q, q[None, [0, 2, 1, 3]], old)

    def test_matching_subtriangles_bound_a_moving_saddle(self):
        p = np.array([[0, 0, 0], [1, 0, 0.2], [1, 1, 0], [0, 1, 0.2]])
        v = np.array([[0, 0, 0.6], [0, 0, 0], [0, 0, 0.6], [0, 0, 0]])
        coef, upper = separation(p, v)
        np.testing.assert_allclose(upper, [0.2, 0.4])
        for t in (0, 0.25, 0.7, 1):
            self.assertLessEqual(np.linalg.norm(coef @ (p + v * t)), max(upper))
        p[2] = p[0]
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            separation(p, v)


if __name__ == "__main__":
    unittest.main()
