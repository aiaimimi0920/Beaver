"""Exercise fan simplification with real Blender mesh custom data."""

import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_pinna_fans import simplify_pinna_fans


@unittest.skipUnless(bpy is not None, "requires Blender")
class PinnaFanTests(unittest.TestCase):
    def fixture(self, different_region=False, surface_region=47):
        mesh = bpy.data.meshes.new("Pinna fan test")
        self.addCleanup(bpy.data.meshes.remove, mesh)
        verts, faces = [], []
        for side in (-1, 1):
            first = len(verts)
            verts.append((side * .08, 0, 0))
            verts.extend(
                (side * (.08 + x), 0, z)
                for x, z in ((.005, -.008), (.025, -.008), (.025, .014),
                             (.005, .014), (.006, .001))
            )
            faces.extend((first + 5, first + i, first + i % 4 + 1) for i in range(1, 5))
        mesh.from_pydata(verts, [], faces)
        tags = mesh.attributes.new("NormalRegion", "INT", "FACE")
        for i, tag in enumerate(tags.data):
            tag.value = 1 if i == 0 and different_region else surface_region
        mesh.attributes.new("MouthOpenDelta", "FLOAT_VECTOR", "POINT")
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            layer.uv[loop.index].vector = (co.x, co.z)
        return mesh

    def test_removes_fans_but_keeps_rim_and_uv(self):
        mesh = self.fixture()
        points = [v.co.copy() for v in mesh.vertices]
        result, remap = simplify_pinna_fans(mesh, [[0], [6]], [1, 2, 3, 4, 7, 8, 9, 10])
        self.assertEqual(result["removed_per_ear"], [1, 1])
        self.assertEqual(result["triangles_removed"], 4)
        self.assertEqual(set(remap), set(range(12)) - {5, 11})
        self.assertTrue(all(mesh.vertices[j].co == points[i] for i, j in remap.items()))
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            self.assertEqual(tuple(mesh.uv_layers["UVMap"].uv[loop.index].vector), (co.x, co.z))

    def test_cheek_patch_is_opt_in_and_respects_anterior_limit(self):
        mesh = self.fixture(surface_region=1)
        for i in range(7, 12):
            mesh.vertices[i].co.y = -.058
        mesh.update()
        roots = [[0], [6]]
        default_result, _ = simplify_pinna_fans(mesh, roots, [])
        self.assertEqual(default_result["removed_per_ear"], [0, 0])
        result, _ = simplify_pinna_fans(mesh, roots, [], cheek_patch=True)
        self.assertEqual(result["removed_per_ear"], [1, 0])

    def test_upper_crown_uses_its_own_height_scope(self):
        mesh = self.fixture()
        for i in range(1, 12):
            if i == 6:
                continue
            mesh.vertices[i].co.x += -.017 if i < 6 else .017
            mesh.vertices[i].co.z += .047
        mesh.update()
        roots = [[0], [6]]
        unscoped, _ = simplify_pinna_fans(mesh, roots, [])
        self.assertEqual(unscoped["triangles_removed"], 0)
        crown, _ = simplify_pinna_fans(mesh, roots, [], crown_patch=True)
        self.assertEqual(crown["removed_per_ear"], [1, 1])

    def test_protects_pinned_or_mixed_region_fans(self):
        mesh = self.fixture(different_region=True)
        result, remap = simplify_pinna_fans(mesh, [[0], [6]], [11])
        self.assertEqual(result["removed_per_ear"], [0, 0])
        self.assertEqual(remap, {})
        self.assertEqual(len(mesh.polygons), 8)


    def test_finish_resamples_only_ear_interior_and_keeps_normals(self):
        mesh = self.fixture()
        for polygon in mesh.polygons:
            polygon.use_smooth = True
        points = [v.co.copy() for v in mesh.vertices]
        fields = {}
        result, remap = simplify_pinna_fans(
            mesh, [[0], [6]], [], finish_patch=True, prior_normals=fields,
        )
        self.assertEqual(result["removed_per_ear"], [1, 1])
        self.assertTrue(all(mesh.vertices[j].co == points[i] for i, j in remap.items()))
        rim = set(range(1, 5)) | set(range(7, 11))
        self.assertEqual(set(fields), {(remap[i], tag) for i in rim for tag in (None, 47)})
        self.assertTrue(all(abs(n.length - 1.) < 1e-6 for n in fields.values()))
        self.assertTrue(all(p.use_smooth for p in mesh.polygons))
        self.assertTrue(all(row.value == 47 for row in mesh.attributes["NormalRegion"].data))
        for loop in mesh.loops:
            co = mesh.vertices[loop.vertex_index].co
            self.assertEqual(tuple(mesh.uv_layers["UVMap"].uv[loop.index].vector), (co.x, co.z))

    def test_finish_does_not_remove_expression_support_or_pinned_vertices(self):
        mesh = self.fixture()
        mesh.attributes["MouthOpenDelta"].data[5].vector = (0, .003, 0)
        result, remap = simplify_pinna_fans(
            mesh, [[0], [6]], [11], finish_patch=True,
        )
        self.assertEqual(result["triangles_removed"], 0)
        self.assertFalse(remap)

if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Pinna fan regression failed")

