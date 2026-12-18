"""Independent topological and shading regressions for the ear-front insertion."""

import sys
import unittest
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from disk_audit import ear_front_mask

from chin_sleeve import sleeve_weights
from ear_panel_normals import panel_gradient
from preauricular import preauricular_grid
from preauricular_transfer import preauricular_slots
from profile_normals import profile_gradient
from surface_bands import surface_network


class Preauricular(unittest.TestCase):
    def test_odd_rim_and_five_true_terminations(self):
        grid, tips = preauricular_grid()
        self.assertEqual((grid.shape, tips.shape), ((44, 4), (5, 3)))
        directed = [
            (a, b) for row in [*grid, *tips] for a, b in pairwise([*row, row[0]])
        ]
        self.assertEqual(len(set(directed)), len(directed))
        self.assertEqual(
            set(directed) - {(b, a) for a, b in directed},
            set(pairwise([*range(35), 0])),
        )
        paths = surface_network(grid.tolist(), set(range(35)))[0]
        # Two vertices have four quads but also touch a tip. They are not
        # four-way stations; all six inner tip endpoints must stop a run.
        self.assertEqual(len(paths), 48)
        self.assertTrue(set(tips.flat).isdisjoint(j for _, j, _ in paths))
        for side in (-1, 1):
            rng = np.random.default_rng(324)
            ids = rng.permutation(65)
            tris = np.vstack(
                (grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3), tips, [2, 1, 4])
            )
            plan = {"side": side, "rim": ids[:35].tolist(), "inside": ids[35:].tolist()}
            order = rng.permutation(len(tris))
            faces = ids[tris[order, ::side]]
            mask = ear_front_mask(faces, plan)
            np.testing.assert_array_equal(mask, order != len(order) - 1)
            with self.assertRaises((AssertionError, KeyError)):
                ear_front_mask(faces[order != 0], plan)

    def test_affine_seed_uses_every_edge_and_old_motion_slots_are_unique(self):
        grid, tips = preauricular_grid()
        rim, w = sleeve_weights(grid, np.arange(35, 65), dimensions=(30, 35), tips=tips)
        phi = 2 * np.pi * rim / len(rim)
        p = np.column_stack(
            (4 + 3 * np.cos(phi), 6 * np.sin(phi), np.full_like(phi, 3))
        )
        seed = w @ p
        full = np.vstack((p, seed))
        edges = {
            tuple(sorted(e)) for row in [*grid, *tips] for e in pairwise([*row, row[0]])
        }
        for i in range(35, 65):
            near = [a + b - i for a, b in edges if i in (a, b)]
            np.testing.assert_allclose(full[i], full[near].mean(0), atol=1e-12)
        keep = np.arange(35, 63, 2)[::-1]
        add = np.arange(65, 81)
        slots = preauricular_slots(keep, add, full, seed)
        np.testing.assert_array_equal(slots[keep - 35], keep)
        self.assertEqual(Counter(slots), Counter([*keep, *add]))
        with self.assertRaisesRegex(ValueError, "nearby"):
            preauricular_slots(keep, add, full, seed + 10)

    def test_shading_respects_chart_boundaries_and_angular_budget(self):
        grid, tips = preauricular_grid()
        f = np.vstack((grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3), tips))
        rim, w = sleeve_weights(grid, np.arange(35, 65), dimensions=(30, 35), tips=tips)
        angle = 2 * np.pi * rim / 35
        p = np.column_stack(
            (np.full_like(angle, 83), 15 * np.cos(angle), 20 * np.sin(angle) + 1620)
        )
        points = np.vstack((p, w @ p))
        n = np.tile([1.0, 0.0, 0.0], points.shape[0]).reshape(-1, 3)
        n[55] = [np.cos(0.18), 0, np.sin(0.18)]
        corners = n[f]
        first = np.where(f == 50)
        corners[first[0][0], first[1][0]] = n[55]
        original = corners.copy()
        adjusted, row = profile_gradient(
            points,
            f,
            np.ones(len(f), int),
            corners,
            {48},
            panel_gradient,
            set(range(35, 65)),
        )
        self.assertEqual(set(adjusted), set(range(35, 65)) - {48, 50})
        self.assertEqual(row["side_stations"], 28)
        self.assertAlmostEqual(row["max_degrees"], 6.0)
        self.assertLess(adjusted[55][2], n[55, 2])
        np.testing.assert_array_equal(corners, original)


if __name__ == "__main__":
    unittest.main()
