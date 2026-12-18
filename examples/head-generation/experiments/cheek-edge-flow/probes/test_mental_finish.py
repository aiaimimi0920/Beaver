"""Lower-face regressions without Blender, a saved model, or a reference asset."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ribbon_views import spatial_chords

from mental_light import mental_light
from mental_pressure import mental_pressure
from mental_surface import mental_surface
from ribbon_cuts import ribbon_cuts
from ribbon_profile import ribbon_sample
from surface_bands import _surface_ops, surface_network


def grid_cells(g):
    return np.stack((g[:-1, :-1], g[:-1, 1:], g[1:, 1:], g[1:, :-1]), axis=-1).reshape(
        -1, 4
    )


class LowerCuts(unittest.TestCase):
    def setUp(self):
        # Original face covers two columns. The three collinear midpoints
        # are new. No inner UV diagonal is allowed to become a cage edge.
        self.p = np.array([[x, y, 0.0] for y in range(3) for x in range(3)])
        self.panel = SimpleNamespace(
            name="mentum",
            top=[0, 1, 2],
            sole=[[3, 4, 5], [6, 7, 8]],
            cells=grid_cells(np.arange(9).reshape(3, 3)),
            tips=np.empty((0, 3), int),
            slots=np.arange(4),
            original=np.array([[0, 2, 5], [0, 5, 3], [3, 5, 8], [3, 8, 6]]),
            fold=[3, 4, 8],
        )

    def test_subdivision_preserves_both_directions_and_stops_at_the_fold(self):
        p = self.panel
        lines = [[2, 1, 0], [6, 7, 8]]
        self.assertEqual(ribbon_cuts(self.p, [p], 4, subdivisions=lines), 8)
        self.assertEqual(set(p.target), set(range(8)))
        for i, j in [(3, 4), (4, 8)]:
            link = (p.tri == i).any(1) & (p.tri == j).any(1)
            self.assertCountEqual(p.tags[link], [1, 2])
        self.assertTrue(
            all(
                not {4, 8} <= set(edge)
                for q in p.cells
                for edge in zip(q, np.roll(q, 1))
            )
        )
        for broken in (lines[:1], [[0, 7, 2], lines[1]]):
            with self.assertRaisesRegex(ValueError, "boundary"):
                ribbon_cuts(self.p, [p], 4, subdivisions=broken)

    def test_diagonal_accounts_for_the_open_pose(self):
        p = self.panel
        p.name = "orbit"
        p.cells = p.cells[:1]
        p.original = np.array([[0, 1, 4], [4, 3, 0]])
        p.slots = np.arange(2)
        self.p[4, 0] = 1.15
        opened = self.p.copy()
        opened[4, 0] = 0.08
        ribbon_cuts(self.p, [p], 2)
        self.assertEqual(set(p.tri[0]) & set(p.tri[1]), {1, 3})
        ribbon_cuts(self.p, [p], 2, opened=opened)
        self.assertEqual(set(p.tri[0]) & set(p.tri[1]), {0, 4})

    def test_two_light_banks_stay_split_at_one_shared_position(self):
        plan = self.panel
        plan.fold = plan.seam = [3, 4, 5]
        plan.partition = [3, 4]
        plan.rim = [0, 1, 2, 5, 8, 7, 6, 3]
        plan.original = plan.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        plan.slots = np.arange(8)
        ribbon_cuts(self.p, [plan], 8)
        normals = np.zeros((8, 3, 3))
        normals[:4, :, 1] = -1
        normals[4:, :, 2] = -1
        order = np.empty_like(plan.tri)
        order[plan.target] = plan.tri
        n, labels, _ = mental_light(
            self.p,
            plan.original,
            np.repeat([1, 2], 4),
            normals,
            normals,
            self.p,
            order,
            [plan],
            np.array([4]),
            [],
            np.array([0]),
            np.array([[0.0, 0.0, 1.0]]),
        )
        self.assertEqual(len(set(labels[order == 4])), 2)
        self.assertEqual(plan.split_normal, [3, 4])
        v = np.asarray(n).reshape(-1, 3, 3)[plan.target]
        for tag, normal in ((1, [0, -1, 0]), (2, [0, 0, -1])):
            active = (plan.tri == 4) & (plan.tags[:, None] == tag)
            self.assertTrue((v[active] == normal).all())


class EqualArc(unittest.TestCase):
    def test_splitting_an_edge_does_not_hide_a_turn_or_bridge_a_stop(self):
        x = np.array([[-5, 0, 0], [0, 0, 0], [0, 5, 0], [0, 1, 0], [1, 1, 0]])
        old = spatial_chords(x, [(0, 1, 2)], {}, 4)
        new = spatial_chords(x, [(0, 1, 3), (0, 1, 4)], {(1, 3): 2}, 4)
        self.assertEqual(new["complete"], 1)
        self.assertEqual(new["short_or_interrupted"], 1)
        self.assertEqual(new["max_deg"], old["max_deg"])
        self.assertAlmostEqual(new["max_deg"], 90)


class Speech(unittest.TestCase):
    def test_directional_derivatives_and_locked_stations_across_the_roll(self):
        # A front patch, the receding rear plane and a narrow, peaked
        # underside where one, two and three-bay chords see different turns.
        rng = np.random.default_rng(126)
        g = rng.permutation(147).reshape(3, 7, 7)
        points = np.empty((g.size, 3))
        y, x = np.indices((7, 7))
        points[g[0]] = np.stack([2 * x - 6, -86 + 0.08 * x**2, 1559 - 2 * y], -1)
        points[g[1]] = np.stack(
            [4 * x + 8, -46 + 4 * y, 1531 + 0.12 * x**2 + 0.09 * y**2], -1
        )
        points[g[2]] = np.stack(
            [3 * x - 9, -64 + 4 * y, 1525 + 0.81 * abs(x - 3) + 0.08 * y**2], -1
        )
        grid = np.vstack([grid_cells(row) for row in g])
        skin = grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        free = g[:, 1:-1, 1:-1].ravel()
        locked = np.setdiff1d(g, free)
        endpoint = np.zeros_like(points)
        endpoint[g[0], 1] = 0.15 * y
        endpoint[g[0], 2] = 0.04 * x * y
        seed = points.copy()
        seed[g[0, 2, 3], 0] += 1.05
        seed[g[1, 3, 4], 1] -= 1.6
        seed[g[2, 3, 3], 2] -= 0.9
        calls = []

        def check_step(objective, shape, steps):
            here = rng.normal(size=shape) * 0.035
            direction = rng.normal(size=shape)
            value, grad = objective(here)
            step = 1e-6
            a, b = [objective(here + s * direction)[0] for s in (-step, step)]
            self.assertGreater(value, 0)
            np.testing.assert_allclose(
                (b - a) / (2 * step), np.sum(direction * grad), rtol=3e-6, atol=2e-6
            )
            calls.append(steps)
            return np.zeros_like(here), [value, value], 1

        rest, state, _ = mental_surface(
            points,
            endpoint,
            skin,
            [SimpleNamespace(ids=free)],
            grid,
            free,
            seed,
            endpoint,
            (surface_network, ribbon_sample, _surface_ops, check_step, mental_pressure),
        )
        self.assertGreater(len(calls), 1)
        np.testing.assert_array_equal(rest[locked], points[locked])
        np.testing.assert_array_equal(state[locked], endpoint[locked])


if __name__ == "__main__":
    unittest.main()
