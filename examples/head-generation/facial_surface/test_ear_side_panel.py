"""Blender geometry regression; skipped by the Python-only suite."""
import unittest

try:
    import bpy
except ImportError:
    bpy = None

from source_ear_side_panel import rebuild_ear_side_panel


@unittest.skipIf(bpy is None, "Requires native Blender")
class EarSidePanelTests(unittest.TestCase):
    def setUp(self):
        self.mesh = bpy.data.meshes.new("Ear side panel fixture")
        points, tris = [], []
        columns, rows = 7, 22
        for side in (-1, 1):
            offset = len(points)
            for j in range(rows):
                for i in range(columns):
                    y, z = -.047 + i*.010, 1.628 + j*.002 + (j%2)*.00165*(.8 if i in (0, columns-1) else 1)
                    points.append((side*(.084-1.2*(y+.025)**2), y, z))
            for j in range(rows-1):
                for i in range(columns-1):
                    a = offset + j*columns + i
                    for t in [(a, a+1, a+columns+1), (a, a+columns+1, a+columns)]:
                        tris.append(t if side > 0 else tuple(reversed(t)))
        self.mesh.from_pydata(points, [], tris)
        self.mesh.update()
        tag = self.mesh.attributes.new("NormalRegion", "INT", "FACE")
        for v in tag.data:
            v.value = 1
        for f in self.mesh.polygons:
            f.use_smooth = True
        delta = self.mesh.attributes.new("MouthOpenDelta", "FLOAT_VECTOR", "POINT")
        uv = self.mesh.uv_layers.new(name="UV2")
        for v in self.mesh.vertices:
            delta.data[v.index].vector = (v.co.x/1000, 0, 0)
        for loop in self.mesh.loops:
            p = self.mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (p.y, p.z)
        self.pin = columns * 7 + 2

    def tearDown(self):
        bpy.data.meshes.remove(self.mesh)

    def boundary(self):
        from collections import Counter

        points = [tuple(v.co) for v in self.mesh.vertices]
        count = Counter(tuple(sorted((points[a],points[b])))
                        for f in self.mesh.polygons for a,b in f.edge_keys)
        self.assertEqual(set(count), {tuple(sorted(points[i] for i in e.vertices))
                                     for e in self.mesh.edges})
        self.assertLessEqual(max(count.values()), 2)
        return {e for e,n in count.items() if n==1}

    def test_bilateral_reduction_preserves_boundary_uv_and_anchor(self):
        old = self.boundary()
        p = self.mesh.vertices[self.pin].co.copy()
        n = len(self.mesh.polygons)
        report, remap = rebuild_ear_side_panel(self.mesh, [[], []], [self.pin])
        self.assertGreater(report["triangles_removed"], 60)
        self.assertEqual(n-len(self.mesh.polygons), report["triangles_removed"])
        self.assertEqual(self.mesh.vertices[remap[self.pin]].co, p)
        self.assertEqual(old, self.boundary())
        for loop in self.mesh.loops:
            v = self.mesh.vertices[loop.vertex_index].co
            self.assertEqual(tuple(self.mesh.uv_layers["UV2"].data[loop.index].uv), (v.y, v.z))



    def test_bilateral_rebuild_aborts_without_changing_one_side(self):
        for face, tag in zip(self.mesh.polygons, self.mesh.attributes["NormalRegion"].data):
            if self.mesh.vertices[face.vertices[0]].co.x < 0:
                tag.value = 99
        n = len(self.mesh.polygons)
        outline = self.boundary()
        report, remap = rebuild_ear_side_panel(self.mesh, [[], []], [self.pin])
        self.assertEqual(report["triangles_removed"], 0)
        self.assertFalse(remap)
        self.assertEqual(outline, self.boundary())
        self.assertEqual(len(self.mesh.polygons), n)
if __name__ == "__main__":
    unittest.main(argv=["test_ear_side_panel"])
