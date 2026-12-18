"""Small independent cages: continuations, field falloff, cuts and camera visibility."""

import sys
import unittest
from collections import Counter
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ribbon_views import camera, exposed

from ribbon_cuts import ribbon_cuts
from ribbon_fair import ribbon_fair
from ribbon_grid import ribbon_grid
from ribbon_profile import ribbon_sample, superciliary_field
from surface_bands import _surface_descent, surface_network


def sample_charts():
    random = np.random.default_rng(907)
    slots = iter(random.permutation(1200).tolist())

    def take(n):
        return [next(slots) for _ in range(n)]

    panels = []
    guards = set()
    for sign in (-1, 1):

        def panel(name, rim, count, sign=sign, **fields):
            entry = SimpleNamespace(
                name=name, rim=rim, sign=sign, body=np.array(take(count)), **fields
            )
            panels.append(entry)
            return entry

        border = take(64)
        cap = panel(
            "forehead",
            border,
            129,
            bottom=border[:23],
            outer=border[22:33],
            top=border[54:31:-1],
            center=[border[0], *border[:53:-1]],
        )
        front = take(24) + cap.outer
        foot = [front[0]] + take(6)
        back = [foot[-1], *take(35), front[-1]]
        panel(
            "flank",
            foot + back[1:] + front[-2:0:-1],
            138,
            foot=foot,
            back=back,
            front=front,
        )
        rail = front[15:9:-1]
        turn = take(6)
        landing = take(2)
        panel(
            "orbit",
            rail + landing + turn[::-1],
            10,
            rail=rail,
            landing=landing,
            orbit=turn,
        )
        top = foot[::-1] + take(6)
        chin = [top[-1]] + take(5)
        rear = [top[0]] + take(5)
        sole = [chin[-1], *take(4), rear[-1]]
        jaw = panel(
            "mandible",
            top + chin[1:] + sole[1:] + rear[-2:0:-1],
            44,
            top=top,
            chin=chin,
            rear=rear,
            sole=sole,
        )
        jaw.descent = [top[6], *jaw.body[-2:].tolist()]
        guards.update(jaw.descent)
    return panels, guards


class RibbonCharts(unittest.TestCase):
    def test_rails_cross_the_mandible_without_index_or_diagonal_guesses(self):
        panels, hard = sample_charts()
        size = ribbon_grid(panels, 1200, hard)
        self.assertEqual(size, 1314)
        recycled = np.concatenate([a.ids for a in panels])
        self.assertEqual(len(recycled), len(np.unique(recycled)))
        self.assertEqual(
            set(recycled),
            set(np.concatenate([a.body for a in panels])) | set(range(1200, size)),
        )
        for start in [0, 4]:
            cap, side, eye, jaw = panels[start : start + 4]
            self.assertEqual(np.shape(cap.rows), (11, 23))
            self.assertEqual([len(x.tips) for x in (cap, side, eye, jaw)], [0, 8, 0, 1])
            self.assertEqual(len(eye.cells), 6)
            for region in [cap, side, eye, jaw]:
                cage = region.cells.tolist() + region.tips.tolist()
                edges = Counter(
                    (i, j) for row in cage for i, j in pairwise(row + row[:1])
                )
                self.assertEqual(max(edges.values()), 1)
                rim = region.rim[:: region.sign]
                self.assertEqual(
                    {e for e in edges if e[::-1] not in edges},
                    set(pairwise(rim + rim[:1])),
                )
            cells = [q for chart in [cap, side, eye, jaw] for q in chart.cells.tolist()]
            paths = surface_network(cells)[0]
            nxt = {(a, b): c for i, b, j in paths for a, c in ((i, j), (j, i))}
            for line in [*cap.rows[1:-1], *np.array(cap.rows).T[1:-1]]:
                for a, b, c in zip(line, line[1:], line[2:]):
                    self.assertEqual(nxt[a, b], c)
            for col in range(1, 6):
                self.assertEqual(
                    nxt[side.rows[1][col], side.foot[col]], jaw.rows[1][6 - col]
                )
            # Only one regular course must terminate inside the jaw patch.
            degree = Counter(jaw.cells.ravel())
            self.assertEqual([k for k in jaw.ids if degree[k] == 3], [jaw.rows[2][3]])

    def test_unexpected_semantic_hard_edge_cannot_be_consumed(self):
        panels, hard = sample_charts()
        hard.add(panels[0].body[0])
        with self.assertRaisesRegex(ValueError, "protected"):
            ribbon_grid(panels, 1200, hard)

    def test_triangles_preserve_winding_and_reject_a_missing_sector(self):
        p = np.array([[0, 0, 0], [1, 0, 0], [1.8, 1, 0], [0, 1, 0]], float)
        a = SimpleNamespace(
            name="orbit",
            cells=np.array([[0, 1, 2, 3]]),
            tips=np.empty((0, 3), int),
            slots=np.array([5, 12]),
            original=np.array([[0, 1, 2], [0, 2, 3]]),
        )
        self.assertEqual(ribbon_cuts(p, [a], 19), 19)
        self.assertEqual(set(a.tri[0]) & set(a.tri[1]), {1, 3})
        np.testing.assert_array_equal(a.target, [5, 12])
        a.original = a.original[:1]
        with self.assertRaisesRegex(ValueError, "boundary"):
            ribbon_cuts(p, [a], 19)


class RibbonSurface(unittest.TestCase):
    def test_shared_turn_gradient_and_fixed_rim_across_two_views(self):
        rng = np.random.default_rng(16)
        front = np.arange(11 * 23).reshape(11, 23)
        side = np.arange(8 * 9).reshape(8, 9) + front.size
        cap = SimpleNamespace(
            name="forehead", rows=front, center=front[:, 0], outer=front[:, -1]
        )
        xy = np.zeros((front.size + side.size, 3))
        y, x = np.indices(front.shape)
        xy[front] = np.stack((4 * x, 0 * x - 90, 1652 + 5 * y), axis=2)
        y, x = np.indices(side.shape)
        xy[side] = np.stack((0 * x + 70, 5 * x - 66, 1540 + 5 * y), axis=2)
        xy[side[3, 4], 1:] += [2.4, -1.6]
        xy[front[2, 9], 2] += 2.5
        grids = [
            np.stack((a[:-1, :-1], a[:-1, 1:], a[1:, 1:], a[1:, :-1]), -1)
            for a in (front, side)
        ]
        cells = np.vstack([g.reshape(-1, 4) for g in grids])
        free = np.r_[front[:-1, 1:-1].ravel(), side[1:-1, 1:-1].ravel()]
        fixed = np.setdiff1d(np.arange(len(xy)), free)

        def project(p):
            return p.copy(), np.eye(3)[(free < front.size).astype(int)]

        def checked_step(objective, shape, steps):
            d = rng.normal(size=shape)
            here = rng.normal(size=shape) * 0.1
            value, grad = objective(here)
            a, b = [objective(here + s * d)[0] for s in (-1e-5, 1e-5)]
            self.assertGreater(value, 0)
            np.testing.assert_allclose(
                (b - a) / 2e-5, np.sum(d * grad), rtol=2e-6, atol=1e-7
            )
            return _surface_descent(objective, shape, min(steps, 16))

        new, _ = ribbon_fair(
            xy, cells, [cap], free, project, surface_network, checked_step
        )
        np.testing.assert_array_equal(new[fixed], xy[fixed])

        def sharpest(p):
            step = np.diff(p, axis=0)
            unit = step / np.linalg.norm(step, axis=1, keepdims=True)
            return np.linalg.norm(np.diff(unit, axis=0), axis=1).max()

        for path in (side[3], side[:, 4], front[2]):
            self.assertLess(sharpest(new[path]), sharpest(xy[path]) / 4)

    def test_brow_and_upper_shoulder_move_oppositely_without_moving_the_ear(self):
        source = np.array(
            [
                [32, -87, 1658],
                [32, -87, 1718],
                [0, -96, 1642],
                [80, 8, 1680],
                [30, -74, 1640],
                [0, -90, 1618],
            ],
            float,
        )
        v = superciliary_field(source)
        mirror = [-1, 1, 1]
        np.testing.assert_allclose(
            superciliary_field(source * mirror), v * mirror, atol=1e-12
        )
        np.testing.assert_array_equal(v[:, 2], source[:, 2])
        self.assertLess(v[0, 0], source[0, 0])
        self.assertGreater(v[0, 1], source[0, 1])
        self.assertLess(v[1, 1], source[1, 1])
        self.assertGreater(v[2, 1], source[2, 1])
        self.assertEqual(v[2, 0], 0.0)
        np.testing.assert_array_equal(v[3:], source[3:])

    def test_glabellar_relief_does_not_dent_the_open_crown(self):
        arch = np.array(
            [[-3.32, -61.53, 1758.79], [0, -61.67, 1758.79], [3.32, -61.53, 1758.79]]
        )
        left, center, right = superciliary_field(arch)
        np.testing.assert_allclose(left, right * [-1, 1, 1])
        self.assertGreater(right[1] - center[1], 0)
        self.assertLess(right[1] - center[1], 0.25)

    def test_nearest_simplex_is_not_necessarily_the_nearest_centroid(self):
        p = np.array(
            [[0, 0, 0], [8, 0, 0], [0, 8, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1]], float
        )
        tri = np.arange(6).reshape(2, 3)
        samples = np.tile(
            [[0.1, 0.2, 0.1], [-1, 3, 0.2], [5, 5, 0.3], [-1, -1, 0.85]], (13, 1)
        )
        ids, w = ribbon_sample(p, tri, samples)
        np.testing.assert_array_equal(ids, np.tile([0, 0, 0, 1], 13))
        np.testing.assert_allclose(w.sum(1), 1)
        self.assertGreaterEqual(w.min(), 0)
        actual = np.einsum("ni,nij->nj", w, p[tri[ids]])
        np.testing.assert_allclose(
            actual[:4], [[0.1, 0.2, 0], [0, 3, 0], [4, 4, 0], [0, 0, 1]]
        )

    def test_side_window_culls_hidden_cheek_and_preserves_neutral_scale(self):
        v = np.array(
            [
                [1, -1, 0],
                [1, 1, 0],
                [1, 0, 2],
                [-1, -1, 0],
                [-1, 1, 0],
                [-1, 0, 2],
                [1, 0, 1],
            ],
            float,
        )
        screen = camera(v, v, (90, 0, 200, 40, 50))
        np.testing.assert_allclose(screen[6, :2], [40, 50])
        self.assertGreater(screen[3, 2], screen[0, 2])
        np.testing.assert_array_equal(
            exposed(screen, np.array([[3, 4, 5]]), [3, 6]), [3]
        )
        top = camera(v, v + [0, 0, 1], (90, 0, 200, 40, 50))
        np.testing.assert_allclose(top[:, 1] - screen[:, 1], -100)


if __name__ == "__main__":
    unittest.main()
