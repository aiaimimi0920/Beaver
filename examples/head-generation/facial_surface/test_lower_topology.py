import unittest
from collections import Counter
from pathlib import Path

from source_lower_topology import (
    adapt_lower_topology, build_chin_sweep, compact_cage, lower_columns, lower_front_band,
    orient_chin_transition,
)


def edges(faces):
    return Counter(tuple(sorted((a, b))) for f in faces for a, b in zip(f, f[1:] + f[:1]))


class LowerTopologyTests(unittest.TestCase):
    def test_coarse_band_joins_every_fine_boundary_edge(self):
        for cols in (5, 13):
            coarse = lower_front_band(0, cols, False)
            transition = lower_front_band(1, cols, True)
            counts = edges(coarse + transition)
            for i in range(cols - 1):
                self.assertEqual(counts[(2 * cols + i, 2 * cols + i + 1)], 1)
            columns = lower_columns(cols)
            for i, j in zip(columns, columns[1:]):
                self.assertEqual(counts[(cols + i, cols + j)], 2)
            self.assertLessEqual(max(counts.values()), 2)
            self.assertEqual(len(coarse), len(columns) - 1)

    def test_chin_sweep_removes_the_side_strip_without_cutting_the_boundary(self):
        rows = [list(range(5*i, 5*i+5)) for i in range(5)]
        outer = [4, 25, 26, 27, 28]
        verts = [(j * .25, k * .1, j * .01) for k in range(5) for j in range(5)]
        verts += [(1.2, k * .1, .10) for k in range(1, 5)]
        before = list(verts)
        underside, cheek = build_chin_sweep(verts, rows, outer)
        faces = underside + cheek
        self.assertEqual((len(underside), len(cheek)), (8, 4))
        counts = edges(faces)
        self.assertEqual(len(faces), 12)
        expected_rim = set()
        for rail in (rows[0], rows[-1], outer, [0, 10, 20], [24, 28]):
            expected_rim.update(tuple(sorted(pair)) for pair in zip(rail, rail[1:]))
        self.assertEqual({e for e, count in counts.items() if count == 1}, expected_rim)
        used = {i for face in faces for i in face}
        self.assertTrue({9}.isdisjoint(used))
        self.assertTrue(all(verts[i] == before[i] for i in set(rows[0] + rows[-1] + outer + [10])))
        self.assertNotEqual(verts[12], before[12])
        self.assertLessEqual(max(counts.values()), 2)
        directed = {(a, b) for f in faces for a, b in zip(f, f[1:] + f[:1])}
        self.assertTrue(all((a, b) in directed and (b, a) in directed
                            for (a, b), count in counts.items() if count == 2))

    def test_transition_projection_does_not_accept_inward_winding(self):
        points = [(0., 0., 0.), (1., 0., 0.), (0., -1., 0.), (0., -1., -1.),
                  (0., -1., 1.)]
        down, side = orient_chin_transition(points, [(0, 1, 2), (0, 2, 3)])
        self.assertEqual(down, [(0, 1, 2)])
        self.assertEqual(side, [(0, 2, 3)])
        with self.assertRaisesRegex(ValueError, "Inward chin transition"):
            orient_chin_transition(points, [(0, 2, 4)])

    def test_compaction_removes_only_unused_vertices(self):
        verts, faces, remap = compact_cage(list("abcde"), [(0, 3, 2), (3, 4, 2)])
        self.assertEqual(verts, list("acde"))
        self.assertEqual(faces, [(0, 2, 1), (2, 3, 1)])
        self.assertEqual(remap, {0: 0, 2: 1, 3: 2, 4: 3})

    def test_other_templates_retain_the_original_underside_and_side_closure(self):
        path = Path(__file__).resolve().parents[1] / "checkpoints/current/shell.py"
        other = adapt_lower_topology(path.read_text(), sweep_enabled=False)
        self.assertIn("shell_faces.extend(underside_bands(bottom_rows))", other)
        self.assertIn("shell_faces.append((outer[0], side_path[1], outer[1]))", other)
        self.assertNotIn("continuous_chin_sweep", other)

    def test_retained_shell_can_be_adapted_without_touching_mouth(self):
        path = Path(__file__).resolve().parents[1] / "checkpoints/current/shell.py"
        source = path.read_text()
        changed = adapt_lower_topology(source)
        first = "    def patch(boundary, kind, closed):"
        last = '    patch(mouth_boundary, "mouth", False)'
        self.assertEqual(source.split(first)[1].split(last)[0], changed.split(first)[1].split(last)[0])
        compile(changed, str(path), "exec")


if __name__ == "__main__":
    unittest.main()
