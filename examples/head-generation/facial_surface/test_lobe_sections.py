"""Check that the lower section fit is bilateral and scoped to the ear."""
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0,str(Path(__file__).resolve().parent))
from source_lobe_sections import shape_lobe_sections


@unittest.skipUnless(bpy is not None, "requires Blender")
class LobeSectionTests(unittest.TestCase):
    def fixture(self):
        mesh = bpy.data.meshes.new("Lobe section test")
        self.addCleanup(bpy.data.meshes.remove,mesh)
        points = [(0,-.112,1.525),(0,.028,1.759)]
        faces = []
        for s in (-1,1):
            start=len(points)
            points += [(s*x,y,z) for x,y,z in
                       ((.069,.004,1.597),(.089,.006,1.595),(.094,.013,1.596),
                        (.095,.020,1.604),(.104,.012,1.607),(.101,.007,1.603))]
            faces += [(start+1,start+2,start+5),(start+2,start+3,start+4),
                      (start+2,start+4,start+5)]
        mesh.from_pydata(points,[],faces)
        regions=mesh.attributes.new("NormalRegion","INT","FACE")
        for i,r in enumerate(regions.data):
            r.value=47 if i<3 else 48
        mouth=mesh.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
        mouth.data[4].vector=(0,.0001,0)
        return mesh

    def test_scoped_depth_fit_does_not_change_topology_or_height(self):
        mesh=self.fixture()
        old=[v.co.copy() for v in mesh.vertices]
        tris=[tuple(p.vertices) for p in mesh.polygons]
        anim=[tuple(a.vector) for a in mesh.attributes["MouthOpenDelta"].data]
        result=shape_lobe_sections(mesh,[[2],[8]],[3,9],{})
        self.assertGreater(result["vertices"],0)
        for i in (0,1,2,3,8,9):
            self.assertEqual(mesh.vertices[i].co,old[i])
        self.assertTrue(all(v.co.x==old[v.index].x and v.co.z==old[v.index].z
                            for v in mesh.vertices))
        self.assertEqual([tuple(p.vertices) for p in mesh.polygons],tris)
        self.assertEqual([tuple(a.vector) for a in mesh.attributes["MouthOpenDelta"].data],anim)

    def test_does_not_fair_one_side_if_the_other_is_protected(self):
        mesh=self.fixture()
        before=[v.co.copy() for v in mesh.vertices]
        result=shape_lobe_sections(mesh,[[2],[8]],list(range(8)),{})
        self.assertEqual(result["vertices"],0)
        self.assertEqual([v.co.copy() for v in mesh.vertices],before)


    def test_pins_side_silhouette_bearings_at_the_low_tip(self):
        mesh=self.fixture()
        for i in (4,10):
            mesh.vertices[i].co.y=.018
            mesh.vertices[i].co.z=1.590
        mesh.update()
        previous=[mesh.vertices[i].co.copy() for i in (4,10)]
        result=shape_lobe_sections(mesh,[[2],[8]],[3,9],{})
        self.assertGreater(result["vertices"],0)
        self.assertEqual([mesh.vertices[i].co for i in (4,10)],previous)

if __name__=="__main__":
    result=unittest.main(argv=[__file__],exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Lobe section regression failed")


