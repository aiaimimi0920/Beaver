"""Verify the crown-rail rebuild on a compact generated ear patch."""
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_pinna_crown_rail import rebuild_crown_rail

# Extracted from Beaver's own pre-rebuild crown; offsets are in millimeters.
OFFSETS = [
    (0,0,0), (21.4991,-2.4292,47.5941), (28.4628,6.666,46.7722),
    (39.4082,8.6924,49.3969), (28.2699,4.3754,51.2213),
    (36.9682,6.2486,53.781), (39.4997,6.5437,56.3873),
    (21.788,-.2332,49.7376), (26.6656,1.3717,53.054),
    (32.4441,2.4647,55.3082), (37.8536,4.8229,58.352),
    (24.6774,-2.0286,53.2726), (27.5589,-1.9896,54.4585),
    (29.7709,-1.8651,55.5513), (30.4941,-1.6635,56.0948),
    (22.5237,-2.2644,51.9294), (28.6407,-1.665,55.9909),
]
TRIS = [
    (2,5,4),(3,6,5),(4,9,8),(6,10,14),(8,12,11),(9,13,12),(5,6,9),
    (1,7,15),(7,11,15),(11,12,15),(12,13,15),(13,14,15),(14,16,15),
    (4,8,7),(4,5,9),(7,8,11),(8,9,12),(14,13,9),(6,14,9),
]
SHARP = [(10,14),(14,15),(15,16)]


@unittest.skipUnless(bpy is not None, "requires Blender")
class CrownRailTests(unittest.TestCase):
    def fixture(self):
        mesh = bpy.data.meshes.new("Crown rail")
        self.addCleanup(bpy.data.meshes.remove,mesh)
        n = len(OFFSETS)
        mesh.from_pydata(
            [(s*(.069+.001*x),.001*y,1.59+.001*z) for s in (-1,1) for x,y,z in OFFSETS],
            [],
            [tuple(reversed(t)) for t in TRIS]+[tuple(i+n for i in t) for t in TRIS],
        )
        tags = mesh.attributes.new("NormalRegion","INT","FACE")
        for i,p in enumerate(mesh.polygons):
            tags.data[i].value = (147 if i==12 else 47) if i<len(TRIS) else (
                148 if i==len(TRIS)+12 else 48)
            p.use_smooth = True
        mesh.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            p = mesh.vertices[loop.vertex_index].co
            uv.uv[loop.index].vector = (p.x,p.z)
        for e in mesh.edges:
            e.use_edge_sharp = tuple(sorted(i % n for i in e.vertices)) in SHARP
        mesh.update()
        return mesh

    def test_removes_bilateral_slivers_and_keeps_sharp_boundary_and_uv(self):
        mesh = self.fixture()
        n = len(OFFSETS)
        old = [v.co.copy() for v in mesh.vertices]
        strong = {tuple(sorted(e.vertices)) for e in mesh.edges if e.use_edge_sharp}
        normals = {(0,None): old[0]}
        result, remap = rebuild_crown_rail(mesh, [[0],[n]], [15,15+n],normals)
        self.assertEqual(result["slivers_removed"],6)
        self.assertGreaterEqual(result["triangles_removed"],12)
        self.assertEqual(len(mesh.polygons),2*len(TRIS)-result["triangles_removed"])
        self.assertTrue(all(mesh.vertices[j].co==old[i] for i,j in remap.items()))
        self.assertEqual({tuple(sorted(remap[i] for i in e)) for e in strong},
                         {tuple(sorted(e.vertices)) for e in mesh.edges if e.use_edge_sharp})
        for loop in mesh.loops:
            p = mesh.vertices[loop.vertex_index].co
            self.assertEqual(tuple(mesh.uv_layers["UVMap"].uv[loop.index].vector),(p.x,p.z))
        self.assertIn((0,None),normals)

    def test_rolls_back_both_sides_when_one_chart_is_pinned(self):
        mesh = self.fixture()
        n = len(OFFSETS)
        before = [tuple(f.vertices) for f in mesh.polygons]
        result, remap = rebuild_crown_rail(mesh,[[0],[n]], list(range(n)), {})
        self.assertEqual(result["triangles_removed"],0)
        self.assertFalse(remap)
        self.assertEqual([tuple(f.vertices) for f in mesh.polygons],before)


if __name__ == "__main__":
    result = unittest.main(argv=[__file__],exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Crown rail regression failed")

