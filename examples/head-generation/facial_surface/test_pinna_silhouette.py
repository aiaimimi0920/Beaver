"""Exercise the pinna profile against real Blender mesh attributes."""

import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_pinna_silhouette import round_pinna_silhouette


@unittest.skipUnless(bpy is not None, "requires Blender")
class PinnaSilhouetteTests(unittest.TestCase):
    def mesh(self, unilateral=False):
        mesh = bpy.data.meshes.new("Pinna silhouette test")
        self.addCleanup(bpy.data.meshes.remove, mesh)
        points = [(0, 0, 1.525), (0, 0, 1.759)]
        faces = []
        for side in (-1, 1):
            i = len(points)
            points += [(side*x, y, z) for x,y,z in
                       ((.081, .006, 1.634), (.114, .014, 1.635),
                        (.124, .027, 1.650), (.101, .025, 1.649))]
            faces += [(i,i+1,i+2), (i,i+2,i+3)]
        mesh.from_pydata(points, [], faces)
        tags = mesh.attributes.new("NormalRegion", "INT", "FACE")
        for i, t in enumerate(tags.data):
            t.value = 47 if i < 2 else (1 if unilateral else 48)
        animated = mesh.attributes.new("MouthOpenDelta", "FLOAT_VECTOR", "POINT")
        animated.data[4].vector = (0, .001, 0)
        return mesh

    def test_rounds_tips_without_altering_weld_height_or_build_topology(self):
        mesh = self.mesh()
        before = [v.co.copy() for v in mesh.vertices]
        faces = [tuple(p.vertices) for p in mesh.polygons]
        delta = [tuple(d.vector) for d in mesh.attributes["MouthOpenDelta"].data]
        normals = {(0, None): before[0], (4,47): before[4]}
        result = round_pinna_silhouette(mesh, [[2],[6]], [3,7], normals)
        self.assertGreater(result["vertices"], 0)
        for i in (0,1,2,3,6,7):
            self.assertEqual(mesh.vertices[i].co, before[i])
        for i in (4,8):
            self.assertLess(abs(mesh.vertices[i].co.x), abs(before[i].x))
            self.assertEqual(mesh.vertices[i].co.z, before[i].z)
        self.assertEqual([tuple(p.vertices) for p in mesh.polygons], faces)
        self.assertEqual([tuple(d.vector) for d in mesh.attributes["MouthOpenDelta"].data], delta)
        self.assertEqual(set(normals), {(0,None)})

    def test_front_arc_lowers_flared_tips_and_preserves_depth_bounds(self):
        mesh = self.mesh()
        before = [v.co.copy() for v in mesh.vertices]
        old_faces = [tuple(f.vertices) for f in mesh.polygons]
        result = round_pinna_silhouette(mesh, [[2],[6]], [3,7], {}, front_arc=True)
        self.assertGreater(result["vertices"], 0)
        for i in (0,1,2,3,6,7):
            self.assertEqual(mesh.vertices[i].co, before[i])
        for i in (4,8):
            self.assertLess(abs(mesh.vertices[i].co.x), abs(before[i].x))
            self.assertLess(mesh.vertices[i].co.z, before[i].z)
        self.assertLessEqual(max(v.co.y for v in mesh.vertices), max(p.y for p in before))
        self.assertEqual([tuple(f.vertices) for f in mesh.polygons], old_faces)

    def test_leaves_non_bilateral_input_unchanged(self):
        mesh = self.mesh(unilateral=True)
        before = [v.co.copy() for v in mesh.vertices]
        result = round_pinna_silhouette(mesh, [[2],[6]], [3,7], {})
        self.assertEqual(result["vertices"], 0)
        self.assertEqual([v.co.copy() for v in mesh.vertices], before)


if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Pinna silhouette regression failed")
