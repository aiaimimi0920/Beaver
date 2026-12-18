"""Synthetic orbital rails: hard rim, moving lower lid and cheek."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from malar_buffer import buffer_nodes
from malar_coupling import couple_malar
from malar_halo import corner_stretch, halo_support
from orbital_turn import malar_lift, orbital_fit, orbital_rows
from surface_bands import _surface_descent, _surface_links, surface_network

from compare_malar_coupling import compression_meter
from compare_surface_finish import measures
from mouth_audit import frames
from surface_quality import corner_check


class Orbit(unittest.TestCase):
    def setUp(self):
        self.make_grid(13)

    def make_grid(self, height):
        self.ids = np.arange(height * 7).reshape(height, 7)
        self.cells = np.array(
            [[i, i + 1, i + 8, i + 7] for i in range(self.ids.size - 7) if i % 7 < 6]
        )
        self.hard = set(self.ids[:, 0])
        self.nodes = np.zeros(27, dtype=int)
        self.nodes[[9, 8, 7]] = self.ids[2:5, 4]
        self.nodes[[26, 25, 24]] = self.ids[2:5, 5]

    def test_strip_is_topological_and_cannot_cross_locked_vertices(self):
        ids = np.random.default_rng(80).permutation(91)
        hard = set(ids[list(self.hard)])
        cells = ids[self.cells[::-1, ::-1]]
        paths, _ = surface_network(cells.tolist(), hard)
        rows = orbital_rows(paths, ids[self.nodes], hard)
        np.testing.assert_array_equal(rows, ids[self.ids[1:12, 1:5]])
        with self.assertRaisesRegex(ValueError, "rim"):
            orbital_rows(paths, ids[self.nodes], set())
        hard.add(ids[self.ids[8, 3]])
        paths, _ = surface_network(cells.tolist(), hard)
        with self.assertRaisesRegex(ValueError, "Broken"):
            orbital_rows(paths, ids[self.nodes], hard)

    def test_blink_eases_only_paired_bends_on_supported_skin(self):
        self.make_grid(14)
        paths, _ = surface_network(self.cells.tolist(), self.hard)
        strip = orbital_rows(paths, self.nodes, self.hard)
        lanes = self.ids[9:13, 2:4]
        lift = np.zeros(self.ids.size)
        lift[lanes] = [[1, 2], [1.5, 2.5], [2.5, 3.5], [4, 5]]
        result = malar_lift(strip, paths, self.hard, lift.__getitem__)
        np.testing.assert_array_equal(result["lanes"], lanes)
        delta = np.asarray(result["lift_mm"])
        self.assertTrue((delta > 0).all() and delta.max() <= 0.1)
        old = np.diff(lift[lanes], n=2, axis=0)
        new = np.diff(lift[lanes] + delta, n=2, axis=0)
        self.assertTrue(((new > 0) & (new < old)).all())
        lift[lanes] = [[1, 1], [2, 2], [3, 3], [4, 5]]
        flat = malar_lift(strip, paths, self.hard, lift.__getitem__)
        self.assertFalse(np.any(flat["lift_mm"]))
        with self.assertRaisesRegex(ValueError, "support"):
            malar_lift(strip, paths, self.hard | {lanes[-1, 0]}, lift.__getitem__)

    def test_halo_only_extends_complete_unprotected_radials(self):
        self.make_grid(17)
        rng = np.random.default_rng(42)
        ids = rng.permutation(self.ids.size)
        cells = ids[self.cells[::-1, ::-1]]
        hard = set(ids[list(self.hard)])
        paths = surface_network(cells.tolist(), hard)[0]
        grid = ids[self.ids]
        strip = orbital_rows(paths, ids[self.nodes], hard)
        orbit = {"strip": strip, "locked": [], "blink": {"lanes": grid[9:13, 2:4]}}
        nodes = buffer_nodes(orbit, paths, hard)
        active = halo_support(orbit, paths, hard, nodes)
        np.testing.assert_array_equal(np.sort(active), np.sort(grid[7:16, 2:6].ravel()))
        self.assertFalse(np.isin(grid[6], active).any())
        for v in (grid[15, 4], grid[9, 5]):
            with self.assertRaisesRegex(ValueError, "protected"):
                halo_support(orbit, paths, hard | {v}, nodes)
        broken = [t for t in paths if t[1] != grid[11, 4]]
        with self.assertRaisesRegex(ValueError, "Broken"):
            halo_support(orbit, broken, hard, nodes)

    def test_corner_deformation_matches_svd_on_creased_cells(self):
        rng = np.random.default_rng(123)
        row, col = np.indices(self.ids.shape)
        rest = np.stack(
            (col, 0.24 * col**2 + 0.03 * row**2, 1.3 * row - 0.5 * col), axis=-1
        ).reshape(-1, 3)
        samples = rest + rng.normal(0, 0.15, (3, *rest.shape))
        qr = np.linalg.qr(frames(rest, self.cells)[:, 1:])[1]
        actual = corner_stretch(rest, self.cells, lambda v: np.linalg.norm(v, axis=-1))
        maps = np.stack(
            [frames(p, self.cells)[:, 1:] for p in samples]
        ) @ np.linalg.inv(qr)
        expected = np.linalg.svd(maps, compute_uv=False)[..., -1]
        np.testing.assert_allclose(actual(samples), expected, rtol=1.0e-9)

    def test_corner_and_center_extension_survive_shear_and_area_compensation(self):
        # An area-preserving deformation can still double one dimension.
        z, x = np.indices(self.ids.shape)
        p = np.column_stack((x.ravel(), z.ravel(), np.zeros(self.ids.size)))
        poses = np.stack((p * [0.5, 2.0, 1.0], p + np.sin(p[:, ::-1]) * 0.21))
        qr = np.linalg.qr(frames(p, self.cells))[1]
        sv = np.linalg.svd(
            np.stack([frames(s, self.cells) for s in poses]) @ np.linalg.inv(qr),
            compute_uv=False,
        )
        metric = corner_stretch(
            p, self.cells, lambda v: np.linalg.norm(v, axis=-1), extension=True
        )
        lo, high = np.split(metric(poses), [4 * len(self.cells)], axis=1)
        np.testing.assert_allclose(lo, sv[:, :, 1:, 1].reshape(2, -1), atol=1e-8)
        np.testing.assert_allclose(-high, sv[:, :, :, 0].reshape(2, -1), atol=1e-8)
        np.testing.assert_allclose(lo[0], 0.5)
        np.testing.assert_allclose(-high[0], 2.0)

    def test_curved_grid_relaxes_crossings_and_compression_together(self):
        self.make_grid(14)
        paths, _ = surface_network(self.cells.tolist(), self.hard)
        strip = orbital_rows(paths, self.nodes, self.hard)
        z, x = np.indices(self.ids.shape)
        x, z = x.ravel() - 2.5, z.ravel() - 10.5
        rest = np.column_stack((3 * x, 0.4 * (x * x + z * z), 3 * z))
        lift = 2 - 0.3 * z
        fit = malar_lift(strip, paths, self.hard, lift.__getitem__)
        lanes = self.ids[9:13, 2:4]
        rails = np.asarray(paths)
        offset = couple_malar(
            fit, rest, lift.__getitem__, rails, self.cells, _surface_descent
        )
        before = np.zeros_like(rest)
        before[:, 2] = lift
        after = before.copy()
        after[lanes] += offset * 1000
        stations = np.vstack(
            (lanes[:3].T, lanes[1:].T, self.ids[9:13, 1:4], self.ids[9:13, 2:5])
        )
        meter = compression_meter(rest, self.cells, lanes)
        for t in (0.0625, 0.5, 1):
            old, new = rest + t * before, rest + t * after
            self.assertTrue(
                (measures(new, stations)[0] < measures(old, stations)[0]).all()
            )
            self.assertTrue(np.all(np.array(meter(new)[:2]) > meter(old)[:2]))
        self.assertEqual(corner_check(rest, after, self.cells)["uncertified"], 0)
        with self.assertRaisesRegex(ValueError, "Incomplete crossing"):
            couple_malar(
                fit,
                rest,
                lift.__getitem__,
                rails[rails[:, 1] != lanes[1, 0]],
                self.cells,
                _surface_descent,
            )

    def fit_ridge(self, ridge):
        z, x = np.indices(self.ids.shape)
        y = 0.42 * np.abs(x - ridge(z))
        p = np.column_stack((x.ravel(), y.ravel(), z.ravel())).astype(float)
        paths, _ = surface_network(self.cells.tolist(), self.hard)
        triangles = self.cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        old = p.copy()
        plan = {"nodes": self.nodes}

        def closure(v):
            return 0.12 * (6 - v[0]) * v[2] / 12

        def solve():
            return orbital_fit(
                p,
                triangles,
                self.cells,
                np.asarray(paths),
                plan,
                self.hard,
                closure,
                _surface_links,
                _surface_descent,
            )

        return old, p, plan, solve, closure

    def test_stepped_ridge_cannot_force_a_release_of_the_contact_ring(self):
        old, p, plan, solve, _ = self.fit_ridge(lambda z: np.where(z < 5, 2, 3))
        with self.assertRaisesRegex(ValueError, "Unresolved orbital turn"):
            solve()
        np.testing.assert_array_equal(old, p)
        self.assertNotIn("orbit", plan)

    def test_supported_exit_relaxes_both_directions_without_moving_the_rim(self):
        self.make_grid(14)
        old, p, plan, solve, closure = self.fit_ridge(
            lambda z: 2 + np.clip((z - 4) / 2, 0, 1)
        )
        old[self.ids[11, 3:5], 1] += 0.03
        p[:] = old
        solve()
        bridge = self.ids[12, 3:5]
        np.testing.assert_array_equal(plan["orbit"]["bridge"], bridge)
        np.testing.assert_array_equal(p[self.ids[12:, :3]], old[self.ids[12:, :3]])
        np.testing.assert_array_equal(p[self.ids[-1]], old[self.ids[-1]])
        exits = np.vstack((self.ids[11, 2:5], self.ids[10:13, 3:5].T))
        move = np.zeros_like(p)
        move[:, 2] = [closure(v) for v in p]
        for fraction in np.linspace(0, 1, 17):
            before, after = [measures(v + fraction * move, exits)[0] for v in (old, p)]
            self.assertTrue(np.all(after < before))

    def test_bridge_cannot_cross_a_crease_or_continue_on_one_side_only(self):
        self.make_grid(14)
        paths, _ = surface_network(self.cells.tolist(), self.hard)
        a, b = self.ids[12, 3:5]
        with self.assertRaisesRegex(ValueError, "Invalid malar bridge"):
            orbital_rows(paths, self.nodes, self.hard | {a}, with_bridge=True)
        broken = [row for row in paths if row[1] != b]
        with self.assertRaisesRegex(ValueError, "Incomplete malar bridge"):
            orbital_rows(broken, self.nodes, self.hard, with_bridge=True)

    def test_fit_preserves_the_aperture_and_depth_only_motion(self):
        old, p, plan, solve, closure = self.fit_ridge(
            lambda z: 2 + np.clip((z - 4) / 2, 0, 1)
        )
        active = solve()
        self.assertEqual(plan["orbit"]["bridge"], [])
        np.testing.assert_array_equal(old[:, [0, 2]], p[:, [0, 2]])
        contact = np.r_[self.ids[1:12, 1], self.ids[5:7, 2]]
        np.testing.assert_array_equal(old[contact], p[contact])
        fixed = np.setdiff1d(self.ids, active)
        np.testing.assert_array_equal(old[fixed], p[fixed])
        move = np.zeros_like(p)
        move[:, 2] = [closure(v) for v in p]
        self.assertEqual(corner_check(p, move, self.cells)["uncertified"], 0)
        rows = np.array(plan["orbit"]["rows"])
        inner = self.ids[8:12, 1:4]

        def turns(points, rails):
            edges = np.diff(points[rails], axis=1)
            edges /= np.linalg.norm(edges, axis=2, keepdims=True)
            chord = np.linalg.norm(edges[:, 1] - edges[:, 0], axis=1)
            return np.degrees(2 * np.arcsin(chord / 2))

        for fraction in np.linspace(0, 1, 9):
            after, before = p + fraction * move, old + fraction * move
            self.assertTrue(np.all(turns(after, rows) < turns(before, rows)))
            # The ridge is sharp but its inner neighbor starts straight.
            self.assertLess(max(turns(after, inner) - turns(before, inner)), 0.5)


if __name__ == "__main__":
    unittest.main()
