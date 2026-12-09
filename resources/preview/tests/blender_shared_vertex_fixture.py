"""A native Blender regression for sharing points within, but never across, objects."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from blender_picking import FrozenMeshes


def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    root = bpy.context.scene
    mesh = bpy.data.meshes.new("Indexed quad grid")
    width, height = 14, 17
    points = [
        (-0.7 + 1.4 * x / width, -0.6 + 1.2 * y / height, 0)
        for y in range(height + 1) for x in range(width + 1)
    ]
    stride = width + 1
    quads = [
        (i, i + 1, i + stride + 1, i + stride)
        for y in range(height) for x in range(width)
        for i in [y * stride + x]
    ]
    index = len(points)
    points += [(0.9, 0.1, -0.4)] * 3
    quads.append((index, index + 1, index + 2))  # Degenerate, but still a source triangle.
    points += [(12 + i, 0, 0) for i in range(13)]
    mesh.from_pydata(points, [], quads)
    mesh.update()

    direct = bpy.data.objects.new("Direct", mesh)
    root.collection.objects.link(direct)
    direct.location = (-1.2, 0, 0)
    direct.rotation_euler = (0.06, 0.1, 0.43)
    direct.scale = (-1.2, 0.8, 1.5)
    linked = bpy.data.objects.new("Linked", mesh)
    root.collection.objects.link(linked)
    linked.location = (1.2, 0, 0.2)
    linked.rotation_euler = (-0.1, -0.1, -0.4)
    linked.scale = (0.9, -0.6, 0.8)

    empty = bpy.data.objects.new("EmptyMesh", bpy.data.meshes.new("Empty"))
    root.collection.objects.link(empty)
    collection = bpy.data.collections.new("InstanceSource")
    collection.objects.link(bpy.data.objects.new("Unlinked source", mesh))
    instance = bpy.data.objects.new("Collection Instance", None)
    root.collection.objects.link(instance)
    instance.instance_type = "COLLECTION"
    instance.instance_collection = collection
    instance.location.y = 13

    camera_data = bpy.data.cameras.new("Orthographic")
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 6.0
    camera = bpy.data.objects.new("Camera", camera_data)
    root.collection.objects.link(camera)
    camera.location.z = 8
    root.camera = camera
    bpy.context.view_layer.update()
    projected = camera.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=960, y=540)
    return root, camera, projected, mesh, (direct, linked), index + 3


def test():
    root, camera, projection, mesh, objects, referenced = scene()
    geometry = FrozenMeshes(root, camera, projection)
    shapes = dict(geometry.meshes)
    assert geometry.metadata()["skipped"] == 1 and shapes["/objects/EmptyMesh"] == []
    assert geometry.triangles == 2 * len(mesh.loop_triangles)
    identities = []
    for obj in objects:
        faces = shapes["/objects/" + obj.name]
        assert len(faces) == len(mesh.loop_triangles)
        identities.append({id(v) for face in faces for v in face})
        assert len(identities[-1]) == referenced
        for face, tri in zip(faces, mesh.loop_triangles, strict=True):
            for vertex, index in zip(face, tri.vertices, strict=True):
                expected = obj.matrix_world @ mesh.vertices[index].co
                assert tuple(vertex) == tuple(expected)
    assert identities[0].isdisjoint(identities[1])

    def snapshot():
        return tuple(
            (path, tuple(tuple(tuple(point) for point in tri) for tri in faces))
            for path, faces in geometry.meshes
        )

    before = snapshot()
    for x, name in [(0.3, "Direct"), (0.7, "Linked")]:
        point = {"x": x, "y": 0.5}
        assert geometry.pick(point)["hit"]["nodePath"] == "/objects/" + name
        rect = {"x": x - 0.035, "y": 0.465, "width": 0.07, "height": 0.07}
        assert geometry.pick(point, rect)["nodePaths"] == ["/objects/" + name]
    assert snapshot() == before
    assert FrozenMeshes(root, camera, projection, copy_geometry=False).meshes == []
    print("BEAVER_BLENDER_SHARED_VERTEX_OBJECT_SCOPE_OK", flush=True)


test()
