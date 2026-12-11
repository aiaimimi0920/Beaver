"""Blender contract for depth-only fairing across a cheek-to-ear weld."""
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0,str(Path(__file__).resolve().parent))
from source_ear_insertion import soften_ear_insertion


@unittest.skipUnless(bpy is not None, "requires Blender")
class EarInsertionTests(unittest.TestCase):
    def fixture(self):
        points = [(0.,-.112,1.525),(0.,.028,1.759)]
        triangles = []
        for side in (-1,1):
            first = len(points)
            points += [(side*x,y,z) for x,y,z in (
                (.071,.0078,1.598),(.0722,.00735,1.600),(.082,.010,1.600),
                (.080,.010,1.591),(.0771,.00637,1.5953),(.0711,-.0044,1.5934),
            )]
            shape = [(0,4,1),(1,4,2),(2,4,3),(3,4,0),(5,0,1)]
            triangles += [tuple(first+j for j in (s if side>0 else s[::-1])) for s in shape]
        # Sampled rear silhouettes are supported by an independent outer rail.
        for side in (-1,1):
            i = len(points)
            points += [(side*.1,-.002,1.58),(side*.1,-.002,1.64),(side*.101,0.,1.61)]
            triangles.append((i,i+1,i+2))
        mesh = bpy.data.meshes.new("Bilateral insertion test")
        self.addCleanup(bpy.data.meshes.remove,mesh)
        mesh.from_pydata(points,[],triangles)
        tags = mesh.attributes.new("NormalRegion","INT","FACE")
        for i,k in enumerate((47,47,47,47,1,48,48,48,48,2,47,48)):
            tags.data[i].value = k
        morph = mesh.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
        for i in (6,12):
            morph.data[i].vector = (0.,.0004,0.)
        return mesh

    def test_rounds_geometric_fold_without_moving_weld_or_front_projection(self):
        mesh = self.fixture()
        before = [v.co.copy() for v in mesh.vertices]
        faces = [tuple(f.vertices) for f in mesh.polygons]
        delta = [tuple(v.vector) for v in mesh.attributes["MouthOpenDelta"].data]
        result = soften_ear_insertion(mesh,[[2,3],[8,9]],[],{})
        self.assertEqual(result["vertices"],2)
        for a,b in zip(result["fold_before_deg"],result["fold_after_deg"]):
            self.assertLess(b,a-3.)
        for i,v in enumerate(mesh.vertices):
            self.assertEqual((v.co.x,v.co.z),(before[i].x,before[i].z))
            if i not in (6,12):
                self.assertEqual(v.co,before[i])
        self.assertEqual([tuple(f.vertices) for f in mesh.polygons],faces)
        self.assertEqual([tuple(v.vector) for v in mesh.attributes["MouthOpenDelta"].data],delta)

    def test_protecting_a_side_leaves_the_entire_mesh_untouched(self):
        mesh = self.fixture()
        before = [v.co.copy() for v in mesh.vertices]
        self.assertEqual(soften_ear_insertion(mesh,[[2,3],[8,9]],[6],{})["vertices"],0)
        self.assertEqual([v.co.copy() for v in mesh.vertices],before)


if __name__ == "__main__":
    if not unittest.main(argv=[__file__],exit=False).result.wasSuccessful():
        raise RuntimeError("Ear insertion regression failed")
