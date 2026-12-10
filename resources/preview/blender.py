import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def direct_render_membership(scene):
    view_layer = bpy.context.view_layer
    if [layer for layer in scene.view_layers if layer.use] != [view_layer]:
        # A separate render layer may see different geometry. Keep its previous
        # framing rather than guessing which layer supplies the final image.
        return None
    visible_collections = []
    restricted = False
    layers = [view_layer.layer_collection]
    while layers:
        layer = layers.pop()
        if layer.exclude or layer.collection.hide_render:
            restricted = True
            continue
        visible_collections.append(layer.collection)
        layers.extend(layer.children)
    if not restricted:
        return None
    return {obj.as_pointer() for collection in visible_collections
            for obj in collection.objects}


def render_only_array_bounds(obj):
    # The viewport's box omits this modifier, while the Workbench render
    # includes it. An unmerged chain of pure translations has exact endpoints.
    if len(obj.modifiers) != 1 or obj.animation_data is not None or obj.data.shape_keys is not None:
        return None
    modifier = obj.modifiers[0]
    if (modifier.type != "ARRAY" or not modifier.show_render or modifier.show_viewport
            or modifier.fit_type != "FIXED_COUNT" or not 2 <= modifier.count <= 128
            or modifier.use_object_offset or modifier.use_merge_vertices
            or modifier.start_cap is not None or modifier.end_cap is not None):
        return None
    if not len(obj.data.vertices):
        return None
    corners = obj.bound_box
    low = Vector(tuple(min(p[i] for p in corners) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in corners) for i in range(3)))
    offset = Vector((0, 0, 0))
    if modifier.use_constant_offset:
        offset += modifier.constant_offset_displace
    if modifier.use_relative_offset:
        size = high - low
        offset += Vector(tuple(size[i] * modifier.relative_offset_displace[i] for i in range(3)))
    end = Vector((0, 0, 0))
    for _ in range(modifier.count - 1):
        end += offset
    if not any(end) or any(not math.isfinite(axis) for axis in end):
        return None
    for i in range(3):
        low[i] += min(0, end[i])
        high[i] += max(0, end[i])
    # Match Blender's object-local combined box before applying world transform.
    return [Vector((x, y, z)) for x in (low.x, high.x)
            for y in (low.y, high.y) for z in (low.z, high.z)]


def automatic_mesh_points(scene, render_only_arrays):
    # Keep the old behavior when multiple view layers can contribute.
    render_only_arrays = (render_only_arrays
        and [layer for layer in scene.view_layers if layer.use] == [bpy.context.view_layer])
    visible = None
    checked_membership = False
    points = []
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        if not checked_membership:
            visible = direct_render_membership(scene)
            checked_membership = True
        # Multi-linked meshes remain visible if any rendered collection owns them.
        if visible is None or obj.as_pointer() in visible:
            if render_only_arrays:
                bounds = render_only_array_bounds(obj)
                if bounds is not None:
                    world = [obj.matrix_world @ corner for corner in bounds]
                    if all(math.isfinite(axis) for corner in world for axis in corner):
                        points.extend(world)
                        continue
            points.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    if points:
        return points
    # A viewport depsgraph may include render-hidden collections. Check the
    # active layer and explicit authored collection membership before using it.
    view_layer = bpy.context.view_layer
    view_layer.update()
    visible_owners = set()
    collections = [view_layer.layer_collection]
    while collections:
        layer = collections.pop()
        if layer.exclude or layer.collection.hide_render:
            continue
        collections.extend(layer.children)
        visible_owners.update(
            obj.as_pointer() for obj in layer.collection.objects
            if obj.type == "EMPTY" and obj.instance_type == "COLLECTION" and not obj.hide_render
        )
    minimum = maximum = None
    for entry in bpy.context.evaluated_depsgraph_get().object_instances:
        if not entry.is_instance or not entry.show_self:
            continue
        source, owner = entry.object, entry.parent
        if owner is None or owner.type != "EMPTY" or owner.instance_type != "COLLECTION":
            continue
        if owner.original.as_pointer() not in visible_owners:
            continue
        collection = owner.original.instance_collection
        if (owner.hide_render or collection is None or collection.hide_render
                or source.type != "MESH" or source.hide_render or not source.data.polygons
                or collection.objects.get(source.name) != source.original):
            continue
        corners = [entry.matrix_world @ Vector(corner) for corner in source.bound_box]
        if any(not math.isfinite(c) for corner in corners for c in corner):
            continue
        for corner in corners:
            if minimum is None:
                minimum, maximum = corner.copy(), corner.copy()
            else:
                for axis in range(3):
                    minimum[axis] = min(minimum[axis], corner[axis])
                    maximum[axis] = max(maximum[axis], corner[axis])
    return [minimum, maximum] if minimum is not None else []


def automatic_font_points(scene):
    view_layer = bpy.context.view_layer
    # Keep mixed scenes on their existing framing and interactive orbit path.
    if (any(obj.type == "MESH" for obj in scene.objects)
            or [layer for layer in scene.view_layers if layer.use] != [view_layer]):
        return []
    visible = direct_render_membership(scene)
    graph = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in scene.objects:
        if (obj.type != "FONT" or obj.hide_render
                or (visible is not None and obj.as_pointer() not in visible)):
            continue
        evaluated = obj.evaluated_get(graph)
        data = evaluated.data
        # Blender's planar FONT bounds do not attest extruded/beveled geometry.
        if (data.dimensions != "2D" or data.fill_mode != "BOTH" or not data.body.strip()
                or data.extrude or data.bevel_depth or data.bevel_object or data.taper_object
                or data.follow_curve or obj.modifiers):
            continue
        bounds = [tuple(corner) for corner in evaluated.bound_box]
        if all(corner == bounds[0] for corner in bounds[1:]):
            continue
        corners = [evaluated.matrix_world @ Vector(corner) for corner in bounds]
        if all(math.isfinite(axis) for point in corners for axis in point):
            points.extend(corners)
    return points


UDIM = "<UDIM>"


def udim_leaf(path):
    return (path.name.count(UDIM) == 1 and UDIM not in str(path.parent)
            and not any(ch in path.name.replace(UDIM, "") for ch in "<>"))


def frozen_udim_sources(root, dependencies):
    counts = {}
    for dependency in dependencies:
        path = Path(dependency)
        if path.is_relative_to(root) and udim_leaf(path):
            path = path.resolve()
            counts[path] = counts.get(path, 0) + 1
    sources = {}
    for image in bpy.data.images:
        if image.library is not None or UDIM not in image.filepath:
            continue
        path = Path(bpy.path.abspath(image.filepath))
        if not path.is_relative_to(root) or not udim_leaf(path):
            continue
        path = path.resolve()
        if counts.get(path) != 1:
            continue
        if path in sources or image.source != "TILED" or image.packed_files:
            sources[path] = ()
        else:
            sources[path] = tuple(tile.number for tile in image.tiles)
    return sources


def frozen_udim_tiles(path, root, numbers):
    if not numbers or len(set(numbers)) != len(numbers):
        return False
    for number in numbers:
        if not 1001 <= number <= 2000:
            return False
        tile = path.with_name(path.name.replace(UDIM, str(number))).resolve()
        if not tile.is_relative_to(root) or not tile.is_file():
            return False
    return True


def prepare(source, root, width, height, *, render_only_arrays=False):
    root = Path(root).resolve()
    bpy.ops.wm.open_mainfile(filepath=source, load_ui=False, use_scripts=False)
    # A frozen preview must never silently render resources from a mutable workspace.
    dependencies = bpy.utils.blend_paths(absolute=True, packed=False)
    udim_sources = None
    for dependency in dependencies:
        raw_path = Path(dependency)
        path = raw_path.resolve()
        if path.is_relative_to(root):
            if path.is_file():
                continue
            if raw_path.is_relative_to(root) and udim_leaf(path):
                if udim_sources is None:
                    udim_sources = frozen_udim_sources(root, dependencies)
                if frozen_udim_tiles(path, root, udim_sources.get(path)):
                    continue
        raise RuntimeError("BLENDER_PREVIEW_DEPENDENCY_NOT_FROZEN: " + dependency)
    scene = bpy.context.scene
    camera_source = "frozen"
    center = None
    if scene.camera is None:
        points = automatic_mesh_points(scene, render_only_arrays) or automatic_font_points(scene)
        if not points:
            raise RuntimeError("BLENDER_PREVIEW_NO_CAMERA_OR_MESH")
        low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
        high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
        center, radius = (low + high) / 2, max((high - low).length / 2, 0.1)
        data = bpy.data.cameras.new("BeaverPreviewCamera")
        camera = bpy.data.objects.new("BeaverPreviewCamera", data)
        scene.collection.objects.link(camera)
        data.sensor_fit = "HORIZONTAL"
        half_x = math.atan(data.sensor_width / (2 * data.lens))
        vertical = math.tan(half_x) * int(height) / int(width)
        distance = radius / math.sin(min(half_x, math.atan(vertical))) * 1.1
        pixel_x, pixel_y = scene.render.pixel_aspect_x, scene.render.pixel_aspect_y
        if pixel_x != pixel_y:
            half_y = math.atan(vertical * pixel_y / pixel_x)
            corrected = radius / math.sin(min(half_x, half_y)) * 1.1
            # Keep automatic framing inside the existing live orbit range.
            if corrected <= radius * 10:
                distance = corrected
        camera.location = center + Vector((1, -1, 0.75)).normalized() * distance
        camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        data.clip_start, data.clip_end = max(radius / 1000, 0.001), radius * 20
        scene.camera, camera_source = camera, "automatic-bounds-v1"
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x, scene.render.resolution_y = int(width), int(height)
    scene.render.resolution_percentage = 100
    scene.render.use_border = False
    scene.render.use_crop_to_border = False
    scene.render.film_transparent = False
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.render.use_multiview = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.background_type = "WORLD"
    return scene, camera_source, center


def render():
    source, root, output, width, height = sys.argv[sys.argv.index("--") + 1:]
    output = Path(output)
    scene, camera_source, _ = prepare(source, root, width, height, render_only_arrays=True)
    scene.render.filepath = str(output / "blender.png")
    bpy.ops.render.render(write_still=True)
    state = {"complete": True, "renderer": "BLENDER_WORKBENCH",
             "cameraSource": camera_source, "camera": scene.camera.name,
             "cameraMatrix": [list(row) for row in scene.camera.matrix_world],
             "frame": scene.frame_current, "autoexec": False}
    (output / "blender.json").write_text(json.dumps(state), encoding="utf-8")


if __name__ == "__main__":
    render()
