import unittest
from collections import Counter
from pathlib import Path

from source_lower_topology import (
    adapt_lower_topology, compact_cage, lower_columns, lower_front_band, underside_bands,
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

    def test_underside_thins_depth_without_removing_side_rim_stations(self):
        rows = [list(range(5*i, 5*i+5)) for i in range(5)]
        faces = underside_bands(rows)
        counts = edges(faces)
        self.assertEqual(len(faces), 10)
        for i in range(4):
            self.assertEqual(counts[(rows[i][-1], rows[i+1][-1])], 1)
        self.assertEqual(counts[(0, 10)], 1)
        self.assertEqual(counts[(10, 20)], 1)
        self.assertNotIn(5, {i for face in faces for i in face})
        self.assertLessEqual(max(counts.values()), 2)

    def test_compaction_removes_only_unused_vertices(self):
        verts, faces, remap = compact_cage(list("abcde"), [(0, 3, 2), (3, 4, 2)])
        self.assertEqual(verts, list("acde"))
        self.assertEqual(faces, [(0, 2, 1), (2, 3, 1)])
        self.assertEqual(remap, {0: 0, 2: 1, 3: 2, 4: 3})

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
