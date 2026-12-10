"""Regression of repair eligibility, not permission to waive final mesh checks."""

import ast
from types import SimpleNamespace
from pathlib import Path
import unittest
from source_optional_bridges import (
    adapt_bridge_pair_source, adapt_ear_boundary_source, protect_swept_chin_support,
)

RECIPE = Path(__file__).resolve().parents[1] / "checkpoints/current"


class OptionalBridgeTests(unittest.TestCase):
    def setUp(self):
        scope = {}
        exec(adapt_bridge_pair_source((RECIPE / "bridge_pairs.py").read_text()), scope)
        self.pair = scope["paired_bridge_indices"]
        self.points = [
            (-1, 0, 0),
            (-1, 0.1, 0),
            (-1, 0, 0.1),
            (1, 0, 0),
            (1, 0.1, 0),
            (1, 0, 0.1),
        ]
        self.candidates = {10: [0, 1, 2], 20: [3, 4, 5]}

    def test_no_invalid_bridge_needs_no_pair(self):
        self.assertEqual(self.pair(self.points, self.candidates, []), [])
        scope = {}
        exec(adapt_ear_boundary_source((RECIPE / "ear_boundary.py").read_text()), scope)
        moved = [(x, y + 0.001, z) for x, y, z in self.points]
        self.assertEqual(
            scope["coherent_bridge_targets"](self.points, moved, []), moved
        )
        self.assertEqual(
            scope["blend_rim_displacements"](moved, moved, {}, set(), set())[0], moved
        )

    def test_required_pair_stays_strict(self):
        self.assertEqual(self.pair(self.points, self.candidates, [10]), [10, 20])
        self.assertEqual(self.pair(self.points, self.candidates, [10, 20]), [10, 20])
        for candidates, initial in [
            ({10: [0, 1, 2]}, [10]),
            (self.candidates, [10, 20, 30]),
            ({**self.candidates, 30: [3, 4, 5]}, [10]),
        ]:
            with self.assertRaises(AssertionError):
                self.pair(self.points, candidates, initial)
        self.points[3] = (1.01, 0, 0)
        with self.assertRaises(AssertionError):
            self.pair(self.points, self.candidates, [10, 20])

    def test_other_geometry_assertions_are_unchanged(self):
        old = (RECIPE / "ear_boundary.py").read_text()
        new = adapt_ear_boundary_source(old)

        def checks(source):
            return [
                ast.dump(n, include_attributes=False)
                for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.Assert)
                and "bridge_groups" not in ast.unparse(n.test)
            ]

        self.assertEqual(checks(old), checks(new))
        self.assertEqual(checks(old), checks(adapt_ear_boundary_source(old, protect_sweep=True)))
        # The scope restriction mentions bridge_ids, so remains among these checks.
        self.assertIn("Bridge outside authorized local support", new)
        self.assertIn("Ear-jaw rim fairing inverted a face", new)

    def test_sweep_limits_only_interior_support_and_keeps_real_rim_target(self):
        before = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        proposal = [(.1, 0., 0.), (1., 0., 0.), (0., -2., 0.)]
        vertices = [SimpleNamespace(co=p) for p in before]
        poly = SimpleNamespace(vertices=(0, 1, 2), area=1.)
        poly.normal = SimpleNamespace(dot=lambda _: vertices[2].co[1])
        data = SimpleNamespace(vertices=vertices, polygons=[poly], update=lambda: None)
        out = protect_swept_chin_support(data, before, proposal, {0, 1}, {2}, [None])
        self.assertEqual(out[:2], proposal[:2])
        self.assertEqual(out[2], (0., .25, 0.))
        with self.assertRaisesRegex(ValueError, "retain the posterior rim"):
            protect_swept_chin_support(data, before, proposal, {0, 1, 2}, set(), [None])

    def test_contract_drift_is_rejected(self):
        with self.assertRaises(ValueError):
            adapt_bridge_pair_source("")
        with self.assertRaises(ValueError):
            adapt_ear_boundary_source("")


if __name__ == "__main__":
    unittest.main()
