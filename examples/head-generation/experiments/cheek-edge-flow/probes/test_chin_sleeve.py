"""Disk, symmetry, shared solver and derivative checks without a GLB fixture."""

import sys
import unittest
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sleeve_audit import harmonic_residual

from chin_arc import chin_arc_pressure
from chin_finish import underside_nodes, underside_pressure
from chin_sleeve import sleeve_chart, sleeve_layout, sleeve_weights
from guided_section_bundle import claim_helpers
from lower_panel import surround_nodes, surround_pressure
from panel_balance import (
    balance_nodes,
    balance_pressure,
    cheek_entry_pressure,
    shoulder_domain,
    skin_quality,
)
from profile_envelope import profile_envelope
from profile_outline import contour_penalty
from sleeve_fit import fit_panel
from sleeve_guides import sleeve_guides
from sleeve_pressure import sleeve_nodes, sleeve_pressure
from sleeve_transfer import sleeve_mates
from surface_bands import _surface_links, surface_network


def sheet():
    """Two incoming rows, a roof sector and the fixed centerline at column zero."""
    lattice = np.arange(63).reshape(7, 9)
    a, b = lattice[:-1], lattice[1:]
    grid = np.stack((a[:, :-1], a[:, 1:], b[:, 1:], b[:, :-1]), -1).reshape(-1, 4)
    incoming = lattice[:, 5:8].T
    hard = set(lattice[:, 0])
    field, roof = sleeve_chart(grid, incoming, hard)
    old, new, inside, rails = sleeve_layout(field, roof, incoming, np.arange(63, 70))
    remove = set(map(frozenset, old))
    cells = np.vstack(([q for q in grid if frozenset(q) not in remove], new))
    return grid, incoming, hard, field, old, new, inside, rails, cells


class Sleeve(unittest.TestCase):
    def test_helpers_cannot_silently_replace_a_different_stage(self):
        scope = {}
        claim_helpers(scope, "a.py", "def guide(x):\n    def fit(): pass")
        claim_helpers(scope, "b.py", "def fit(): pass")
        with self.assertRaisesRegex(ValueError, "c.py redefines guide from a.py"):
            claim_helpers(scope, "c.py", "def guide(x, y): pass")

    def test_extract_from_connectivity_and_stop_at_seam(self):
        grid, incoming, hard, field, old, new, inside, rails, cells = sheet()
        rng = np.random.default_rng(413)
        mixed = grid[rng.permutation(len(grid))]
        mixed[::2] = mixed[::2, ::-1]
        other, _ = sleeve_chart(mixed, incoming, hard)
        np.testing.assert_array_equal(field, other)
        self.assertEqual((len(old), len(new), len(inside)), (29, 36, 25))
        np.testing.assert_array_equal(incoming[:, :3], rails[:, :3])
        self.assertEqual(len(set(rails.flat)), 33)
        self.assertEqual(set(rails.flat) & hard, set(rails[:, -1]))
        network = set(surface_network(cells.tolist(), hard)[0])
        for a, b, c in np.lib.stride_tricks.sliding_window_view(rails, 3, 1).reshape(
            -1, 3
        ):
            self.assertIn((min(a, c), b, max(a, c)), network)
        for a, b in pairwise(rails):
            for i in range(10):
                self.assertIn(
                    frozenset((a[i], a[i + 1], b[i], b[i + 1])),
                    set(map(frozenset, cells)),
                )

    def test_invalid_fan_or_fixed_interior_is_rejected(self):
        grid, incoming, hard, field, _, new, inside, _, _ = sheet()
        with self.assertRaisesRegex(ValueError, "chin sector"):
            sleeve_chart(grid[:-1], incoming, hard)
        with self.assertRaisesRegex(ValueError, "protected sleeve"):
            sleeve_chart(grid, incoming, hard | {field[2, 4]})
        with self.assertRaisesRegex(ValueError, "dimensions"):
            sleeve_weights(new, inside[:-1])

    def test_extension_is_harmonic_not_a_position_copy(self):
        _, _, _, _, old, new, inside, _, _ = sheet()
        border, weights = sleeve_weights(new, inside)
        self.assertEqual(set(old.flat) - set(inside), set(border))
        self.assertTrue((weights >= -1e-12).all())
        np.testing.assert_allclose(weights.sum(1), 1)
        # Multiple UV channels and a 3D mouth delta live on the same perimeter.
        values = np.random.default_rng(19).normal(size=(70, 9))
        before = values[border].copy()
        values[inside] = weights @ values[border]
        np.testing.assert_array_equal(before, values[border])
        self.assertLess(harmonic_residual(new, inside, values), 1e-12)
        values[inside[3], 7] += 0.1
        self.assertGreater(harmonic_residual(new, inside, values), 0.09)

    def test_mirror_by_chart_or_unique_geometric_pair(self):
        pts = np.array([[-3, 1, 0], [-5, 0, 0], [3, 1, 0.02], [4, 0, 0], [3, 1, 0]])
        plans = [{"inside": [1]}, {"inside": [3]}]
        a = np.array([1, 0])
        np.testing.assert_array_equal(sleeve_mates(pts, a, [0, 2], plans), [3, 2])
        for available in ([0, 2, 4], [0, 3]):
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                sleeve_mates(pts, a, available, plans)

    def test_surround_respects_seal_profile_and_directed_rails(self):
        x = np.arange(-25.0, -1.0)
        points = np.column_stack((x, np.full_like(x, -82), np.full_like(x, 1558)))
        points[20, 2] = 1602
        plans = [{"inside": [0, 1, 2], "rails": [[0, 3, 4]]}]
        bands = {
            "hard": [13],
            "profile": [{"arc": [14], "bridge": [15]}],
            "commissures": [{"nodes": list(range(5, 14))}],
        }
        free = np.r_[3:11, 14:24]
        chosen = surround_nodes(points, free, bands, plans, {19})
        np.testing.assert_array_equal(
            chosen, [1, 2, 7, 8, 9, 11, 12, 16, 17, 18, 21, 22, 23]
        )

    def test_final_pass_excludes_chart_edges_and_eyelids(self):
        x = np.arange(-25.0, -1.0)
        p = np.column_stack((x, np.full_like(x, -82), np.full_like(x, 1558)))
        p[12:, 2] += 10
        p[21:, 2] = 1592
        p[19, 1] = -49
        bands = {
            "hard": [1, 13],
            "profile": [{"arc": [2, 14], "bridge": [3, 15]}],
            "sleeves": [{"rails": [[4, 5, 16]]}],
            "mouth_ribbons": [{"inside": [6, 7, 17], "rim": [8, 9, 18]}],
            "surround": [{"active": list(range(13))}],
        }
        np.testing.assert_array_equal(
            balance_nodes(p, np.arange(len(x)), bands), [0, 10, 11, 12, 20]
        )

    def test_incoming_path_keeps_the_rim_but_not_retired_spokes(self):
        chart = np.arange(9).reshape(3, 3)
        p = np.tile([-22.0, -72.0, 1576.0], (16, 1))
        p[13, 2] += 16  # skull above the patch
        p[14, 0] *= -1  # opposite side
        skin = np.array([[3, 4, 6], [3, 6, 11], [7, 9, 8]])
        grid = np.array([[3, 4, 7, 6], [3, 6, 11, 12]])
        paths = np.array([[0, 3, 6], [12, 3, 4], [11, 6, 9], [6, 11, 10]])
        active, (tris, quads, through) = shoulder_domain(
            p, np.arange(15), chart, [9], skin, grid, paths
        )
        np.testing.assert_array_equal(active, [10, 11, 12])
        np.testing.assert_array_equal(tris, skin[1:2])
        np.testing.assert_array_equal(quads, grid[1:])
        np.testing.assert_array_equal(through, paths[[0, 3]])

    def test_rear_turn_only_recruits_two_rings_of_available_support(self):
        x, y = np.meshgrid(np.arange(8), np.arange(4))
        p = np.column_stack((x.ravel(), y.ravel() - 42, np.zeros(x.size)))
        r = np.arange(x.size).reshape(x.shape)
        cells = np.stack((r[:-1, :-1], r[1:, :-1], r[1:, 1:], r[:-1, 1:]), -1).reshape(
            -1, 4
        )
        paths = np.array(surface_network(cells.tolist())[0])
        available = r[1]
        self.assertFalse(underside_nodes(p, cells, paths, available).size)
        p[available[2], 2] += 0.4
        np.testing.assert_array_equal(
            underside_nodes(p, cells, paths, available), available[:5]
        )
        p[:, 1] -= 40
        self.assertFalse(underside_nodes(p, cells, paths, available).size)

    def test_panel_fits_propagate_directions_through_the_whole_stencil(self):
        grid, _, hard, field, _, new, inside, rails, cells = sheet()
        rim, weights = sleeve_weights(new, inside)
        plan = {"rails": rails, "inside": inside, "rim": rim}
        row, col = np.indices((7, 9))
        rng = np.random.default_rng(71)
        p = np.zeros((70, 3))
        p[:63] = np.stack(
            (-3.2 * col, -84 + 0.38 * row**2 + 0.08 * col**2, 1551 - 4 * row), -1
        ).reshape(-1, 3)
        p += rng.normal(0, 0.18, p.shape)
        p[inside] = weights @ p[rim]
        motion = rng.normal(0, 0.11, p.shape)
        free = np.setdiff1d(np.unique(cells), list(hard))
        active = sleeve_nodes(p, cells, free, hard, plan)
        tris = cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        paths = np.asarray(surface_network(cells.tolist(), hard)[0])
        old = surface_network(grid.tolist(), hard)[0]
        outer = np.r_[new[21:28, 3], new[27, 2]]

        def inspect(fn, shape, steps):
            x = rng.normal(0, 0.14, shape)
            x[-1] += [1.32, 1.07, 0.5]
            _, grad = fn(x)
            for vec in rng.normal(size=(6, *shape)):
                eps = 2.0e-6
                slope = (fn(x + eps * vec)[0] - fn(x - eps * vec)[0]) / (2 * eps)
                np.testing.assert_allclose(
                    slope, np.sum(vec * grad), rtol=2e-6, atol=1e-5
                )
            return x, [], steps

        for pressure, args in [
            (sleeve_pressure, (plan, old, field, outer, sleeve_guides)),
            (surround_pressure, (rails, lambda _: None)),
            (cheek_entry_pressure, ()),
            (chin_arc_pressure, (plan, skin_quality)),
            (underside_pressure, (None,)),
            (balance_pressure, (lambda _, strength: None, plan, {"inside": [10, 11]})),
        ]:
            with self.subTest(stage=pressure.__name__):
                shift, _, _ = fit_panel(
                    p,
                    motion,
                    tris,
                    cells,
                    paths,
                    active,
                    hard,
                    _surface_links,
                    inspect,
                    None
                    if pressure
                    in (cheek_entry_pressure, chin_arc_pressure, underside_pressure)
                    else lambda *_: field[-1:, 1:4],
                    contour_penalty,
                    pressure,
                    *args,
                )
                self.assertTrue(np.isfinite(shift).all())

    def test_silhouette_switches_layers_and_scatter_matches_energy(self):
        x = np.arange(0.0, 65.0, 4.0)
        z = 1529 + 0.008 * x**2 + 0.4 * np.sin(x / 4)
        p = np.column_stack((-x, np.full_like(x, -50), z))
        # Two disconnected layers overlap exactly on screen. Their depths
        # are different and neither is a fabricated chord between layers.
        layer = np.vstack((p, p + [0, 3, 5]))
        points = np.vstack((layer, layer + [0, 10, 0]))
        i = np.arange(len(x) - 1)
        tri = np.stack((i, i + 1, i + len(x)), 1)
        panel = SimpleNamespace(
            ids=np.arange(len(points)),
            points=points,
            samples=np.array([points, points + [0, 0, -3]]),
            triangles=np.vstack((tri, tri + len(layer))),
        )
        cost = profile_envelope(panel)

        def evaluate(offset):
            g = np.zeros_like(points)
            return cost(panel.samples + offset, g), g

        move = np.zeros_like(points)
        _, g = evaluate(move)
        a, b = np.split(g, 2)
        np.testing.assert_allclose(a, b)
        self.assertGreater(np.linalg.norm(a), 1)
        move[: len(layer), 2] += 0.5
        _, g = evaluate(move)
        a, b = np.split(g, 2)
        self.assertLess(np.linalg.norm(a), 1.0e-10)
        self.assertGreater(np.linalg.norm(b), 1)
        rng = np.random.default_rng(42)
        move = rng.normal(0, 0.09, points.shape)
        _, g = evaluate(move)
        for vec in rng.normal(size=(4, *move.shape)):
            eps = 2.0e-6
            slope = (evaluate(move + eps * vec)[0] - evaluate(move - eps * vec)[0]) / (
                2 * eps
            )
            np.testing.assert_allclose(slope, 2 * np.sum(g * vec), rtol=2.0e-5)
        # A much sharper minimum and twice the column resolution are
        # needed for speech. Check the derivative away from a layer tie.
        cost = profile_envelope(panel, detail=True)
        _, g = evaluate(move)
        for vec in rng.normal(size=(4, *move.shape)):
            eps = 2.0e-6
            slope = (evaluate(move + eps * vec)[0] - evaluate(move - eps * vec)[0]) / (
                2 * eps
            )
            np.testing.assert_allclose(slope, 2 * np.sum(g * vec), rtol=5.0e-5)
        panel.triangles = tri[:3]
        with self.assertRaisesRegex(ValueError, "Incomplete lower silhouette"):
            profile_envelope(panel)


if __name__ == "__main__":
    unittest.main()
