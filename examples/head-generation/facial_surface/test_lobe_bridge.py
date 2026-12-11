"""Verify the crease-safe chart search at the lower lobe junction."""
import sys
import unittest
from pathlib import Path
try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0,str(Path(__file__).resolve().parent))
from source_pinna_crown_rail import rebuild_crown_rail

POINTS=[
    (0,0,0),(4.52,-.4817,-.6286),(6.2538,.3564,-2.642),
    (7.2657,-1.4399,-1.161),(9.568,-2.6531,-2.9795),(10.4994,-.5924,-4.5631),
    (7.9008,-1.2804,.8427),(11.5328,-2.8659,-3.7029),(12.0899,-2.0258,-4.4039),
    (9.8194,-.8651,2.0602),(12.4894,-2.7091,-1.6311),(14.3103,-1.8005,-2.9786),
    (7.7428,1.8078,-3.7655),
]
TRIS=[
    (2,3,1),(5,7,4),(10,9,6),(4,10,6),(2,12,5),(2,4,3),
    (5,8,7),(4,7,10),(2,5,4),(3,4,6),(7,11,10),(1,3,6),
]

@unittest.skipUnless(bpy is not None, "requires Blender")
class LobeBridgeTests(unittest.TestCase):
    def fixture(self):
        mesh=bpy.data.meshes.new("Generated lobe bridge fixture")
        self.addCleanup(bpy.data.meshes.remove,mesh)
        n=len(POINTS)
        mesh.from_pydata(
            [(s*(.069+.001*x),.001*y,1.594+.001*z) for s in (-1,1) for x,y,z in POINTS],
            [],
            [tuple(reversed(t)) for t in TRIS]+[tuple(i+n for i in t) for t in TRIS],
        )
        region=mesh.attributes.new("NormalRegion","INT","FACE")
        for i,p in enumerate(mesh.polygons):
            region.data[i].value=(147 if i==4 else 47) if i<len(TRIS) else (
                148 if i==len(TRIS)+4 else 48)
            p.use_smooth=True
        mouth=mesh.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
        mouth.data[4].vector=(.00001,0,0)
        uv=mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            p=mesh.vertices[loop.vertex_index].co
            uv.uv[loop.index].vector=(p.x,p.z)
        for e in mesh.edges:
            e.use_edge_sharp=tuple(sorted(i%n for i in e.vertices))==(2,5)
        mesh.update()
        return mesh

    def test_lower_bridge_clears_the_fold_without_altering_marked_edges(self):
        mesh=self.fixture()
        n=len(POINTS)
        original=[v.co.copy() for v in mesh.vertices]
        sharp={tuple(sorted(e.vertices)) for e in mesh.edges if e.use_edge_sharp}
        result,remap=rebuild_crown_rail(mesh,[[0],[n]],[],{},lower_bridge=True)
        self.assertGreater(result["bridge_fold_score"],1.)
        self.assertGreaterEqual(result["triangles_removed"],0)
        self.assertTrue(all(mesh.vertices[j].co==original[i] for i,j in remap.items()))
        self.assertEqual({tuple(sorted(remap[i] for i in e)) for e in sharp},
                         {tuple(sorted(e.vertices)) for e in mesh.edges if e.use_edge_sharp})
        for loop in mesh.loops:
            p=mesh.vertices[loop.vertex_index].co
            self.assertEqual(tuple(mesh.uv_layers["UVMap"].uv[loop.index].vector),(p.x,p.z))


if __name__=="__main__":
    result=unittest.main(argv=[__file__],exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Lobe bridge regression failed")

