import math
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0,str(Path(__file__).resolve().parent))
from source_face_perimeter import fair_face_perimeter
from source_face_reflow import reflow_face_cheek

CAL = {"height_m":.23,"origin_y_m":1.55}


@unittest.skipUnless(bpy is not None, "requires Blender")
class FacePerimeterTest(unittest.TestCase):
    def make_mesh(self, points, faces, tags):
        mesh = bpy.data.meshes.new("Generated Face fixture")
        self.addCleanup(bpy.data.meshes.remove,mesh)
        mesh.from_pydata(points,[],faces)
        region = mesh.attributes.new("NormalRegion","INT","FACE")
        for t,r in zip(region.data,tags):
            t.value = r
        mesh.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
        return mesh

    def test_rounds_spike_but_does_not_move_ear_vertices_or_change_faces(self):
        points = []
        for i in range(32):
            a = i*math.tau/32
            points.append((.087*math.sin(a),.011 if i==0 else .015,1.64-.105*math.cos(a)))
        points += [(0.,-.045,1.64)]
        triangles = [(i,(i+1)%32,32) for i in range(32)]
        tags = [1]*32
        tags[7] = 148
        mesh = self.make_mesh(points,triangles,tags)
        before = [v.co.copy() for v in mesh.vertices]
        info = fair_face_perimeter(mesh,CAL)
        self.assertGreater(info["boundary_vertices"],0)
        self.assertLess(info["max_turn_after_deg"],info["max_turn_before_deg"])
        self.assertLessEqual(info["max_motion_m"],.00321)
        self.assertEqual(mesh.vertices[0].co,before[0])
        self.assertEqual([mesh.vertices[i].co for i in (7,8,32)], [before[i] for i in (7,8,32)])
        self.assertEqual([tuple(f.vertices) for f in mesh.polygons],triangles)

    def test_reflow_improves_valid_chart_but_respects_crease(self):
        # A planar convex quadrilateral where the long diagonal makes a
        # pronounced sliver; y/z form the chart and x stays off the midline.
        points = [(.07,.027,1.615),(.07,.030,1.624),
                  (.07,.027,1.628),(.07,.003,1.634)]
        faces = [(0,1,3),(1,2,3)]
        mesh = self.make_mesh(points,faces,[1,1])
        layer = mesh.uv_layers.new(name="Skin")
        for loop in mesh.loops:
            layer.data[loop.index].uv = points[loop.vertex_index][1:]
        crease = mesh.attributes.new("crease_edge","FLOAT","EDGE")
        edge = next(e for e in mesh.edges if set(e.vertices)=={1,3})
        crease.data[edge.index].value = 1
        self.assertEqual(reflow_face_cheek(mesh,CAL)["diagonals_reflowed"],0)
        crease.data[edge.index].value = 0
        self.assertEqual(reflow_face_cheek(mesh,CAL)["diagonals_reflowed"],1)
        self.assertEqual(len(mesh.vertices),4)
        self.assertEqual(len(mesh.polygons),2)
        for loop in mesh.loops:
            for a,b in zip(mesh.uv_layers["Skin"].data[loop.index].uv,points[loop.vertex_index][1:]):
                self.assertAlmostEqual(a,b,places=6)


if __name__ == "__main__":
    if not unittest.main(argv=[__file__],exit=False).result.wasSuccessful():
        raise RuntimeError("Face perimeter fixture failed")
