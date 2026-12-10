extends RefCounted

# Copy geometry at the rendered frame boundary; never query a later live scene.
const MAX_TRIANGLES := 100000
const CULL_UNKNOWN := -1
var meshes: Array[Dictionary] = []
var transform: Transform3D
var inverse_projection: Projection
var skipped := 0
var triangles := 0
var position_only_format := position_only_surface_format()
var can_measure_visibility_ranges := false


class OversizedMeshObservations:
	const MAX_WATCHES := 64
	var watches: Dictionary = {}
	var topology: Dictionary = {}

	func has_current(mesh: Mesh) -> bool:
		# Don't call a virtual method on an unobserved or authored resource.
		if not topology.has(mesh) or mesh.get_script() != null or mesh.is_blocking_signals():
			return false
		var stamp: PackedInt64Array = topology[mesh]
		var count := mesh.get_surface_count()
		if stamp.size() != count * 4:
			return false # ArrayMesh.clear_surfaces() does not emit changed.
		for surface in count:
			var index := surface * 4
			if (
				stamp[index] != mesh.surface_get_primitive_type(surface)
				or stamp[index + 1] != mesh.surface_get_format(surface)
				or stamp[index + 2] != mesh.surface_get_array_len(surface)
				or stamp[index + 3] != mesh.surface_get_array_index_len(surface)
			):
				return false
		return true

	func invalidate(mesh: Mesh) -> void:
		topology.erase(mesh)

	func remember(mesh: Mesh) -> void:
		if not mesh is ArrayMesh or mesh.get_script() != null or mesh.is_blocking_signals():
			return
		if not watches.has(mesh):
			if watches.size() >= MAX_WATCHES:
				return
			var invalidation := invalidate.bind(mesh)
			if mesh.changed.connect(invalidation) != OK:
				return
			watches[mesh] = invalidation
		var stamp := PackedInt64Array()
		var count := mesh.get_surface_count()
		stamp.resize(count * 4)
		for surface in count:
			var index := surface * 4
			stamp[index] = mesh.surface_get_primitive_type(surface)
			stamp[index + 1] = mesh.surface_get_format(surface)
			stamp[index + 2] = mesh.surface_get_array_len(surface)
			stamp[index + 3] = mesh.surface_get_array_index_len(surface)
		topology[mesh] = stamp

	func release() -> void:
		for mesh in watches:
			var invalidation: Callable = watches[mesh]
			if mesh.changed.is_connected(invalidation):
				mesh.changed.disconnect(invalidation)
		watches.clear()
		topology.clear()

func freeze(root: Node, camera: Camera3D) -> Dictionary:
	meshes.clear()
	skipped = 0
	triangles = 0
	transform = camera.get_camera_transform()
	inverse_projection = camera.get_camera_projection().inverse()
	var viewport := camera.get_viewport()
	var scene_tree := camera.get_tree()
	can_measure_visibility_ranges = (
		not viewport.use_xr
		and scene_tree.has_method(&"is_physics_interpolation_enabled")
		and not bool(scene_tree.call(&"is_physics_interpolation_enabled"))
	)
	var oversized := OversizedMeshObservations.new()
	collect(root, camera.cull_mask, camera.get_world_3d(), oversized)
	oversized.release()
	return {"capability": "frozen-static-mesh-ray", "triangles": triangles, "skipped": skipped}


func collect(node: Node, mask: int, world: World3D, oversized: OversizedMeshObservations) -> void:
	# A visible node in a separate SubViewport world is not in this camera's image.
	# A shadow-only mesh affects shadows, not visible selectable surfaces.
	var in_world: bool = (
		node is GeometryInstance3D
		and node.is_visible_in_tree()
		and node.get_world_3d() == world
		and not (
			node is MeshInstance3D
			and (
				node.cast_shadow == GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY
				or outside_visibility_range(node)
			)
		)
	)
	if in_world and node is MeshInstance3D and node.layers & mask:
		var mesh: Mesh = node.mesh
		var supported := mesh != null and node.skin == null and node.material_overlay == null
		if supported and mesh is ArrayMesh:
			supported = mesh.get_blend_shape_count() == 0
		var modes := PackedInt32Array()
		if supported:
			for surface in mesh.get_surface_count():
				var material: Material = node.get_active_material(surface)
				if material is BaseMaterial3D:
					modes.append(material.cull_mode)
				else:
					modes.append(BaseMaterial3D.CULL_BACK if material == null else CULL_UNKNOWN)
				if material != null and material.next_pass != null:
					supported = false
				if material is ShaderMaterial:
					supported = false
				if material is BaseMaterial3D:
					if (
						material.transparency != BaseMaterial3D.TRANSPARENCY_DISABLED
						or material.billboard_mode != BaseMaterial3D.BILLBOARD_DISABLED
						or material.grow
					):
						supported = false
		if (
			supported
			and not oversized.has_current(mesh)
			and not exceeds_verified_unindexed_budget(mesh, MAX_TRIANGLES - triangles)
		):
			var faces := mesh.get_faces()
			if triangles + faces.size() / 3 > MAX_TRIANGLES:
				# Reuse only proof that this mesh could not fit even in an empty walk.
				if faces.size() / 3 > MAX_TRIANGLES:
					oversized.remember(mesh)
				skipped += 1
			else:
				var pose: Transform3D = node.global_transform
				for index in faces.size():
					faces[index] = pose * faces[index]
				triangles += faces.size() / 3
				var determinant := pose.basis.determinant()
				var valid_pose := pose.is_finite() and is_finite(determinant) and determinant != 0.0
				meshes.append({
					"path": str(root_path(node)), "faces": faces,
					"culls": cull_ranges(mesh, modes, int(faces.size() / 3)) if valid_pose else [],
					"orientation": -1.0 if determinant < 0.0 else 1.0
				})
		else:
			skipped += 1
	elif in_world:
		skipped += 1
	# A nested SubViewport can explicitly share the camera's World3D again.
	for child in node.get_children():
		collect(child, mask, world, oversized)



func outside_visibility_range(node: MeshInstance3D) -> bool:
	var begin := node.visibility_range_begin
	var end := node.visibility_range_end
	var mesh := node.mesh
	# Hysteresis, fades, visibility dependencies and interpolated or custom
	# render bounds are not observable here. Keep their existing pick behavior.
	if (
		not can_measure_visibility_ranges
		or (begin <= 0.0 and end <= 0.0)
		or not is_finite(begin) or not is_finite(end)
		or node.visibility_range_begin_margin != 0.0 or node.visibility_range_end_margin != 0.0
		or node.visibility_range_fade_mode != GeometryInstance3D.VISIBILITY_RANGE_FADE_DISABLED
		or not node.visibility_parent.is_empty()
		or node.custom_aabb != AABB() or node.extra_cull_margin != 0.0
		or node.skin != null
		or (not mesh is ArrayMesh and not mesh is PrimitiveMesh)
		or mesh.get_script() != null or mesh.custom_aabb != AABB()
		or mesh.get_blend_shape_count() != 0
	):
		return false
	# The renderer uses the center of the transformed AABB, not the node origin.
	var box: AABB = node.global_transform * mesh.get_aabb()
	var distance := transform.origin.distance_to(box.get_center())
	if not is_finite(distance):
		return false
	return (
		(begin > 0.0 and distance < begin and not is_equal_approx(distance, begin))
		or (end > 0.0 and distance > end and not is_equal_approx(distance, end))
	)


# Match the cap before the engine builds a triangle cache, but only for
# native unindexed triangle surfaces with verified regular geometry.
func exceeds_verified_unindexed_budget(mesh: Mesh, remaining: int) -> bool:
	if not mesh is ArrayMesh or mesh.get_script() != null or position_only_format == 0:
		return false
	var vertices := 0
	for surface in mesh.get_surface_count():
		var format: int = mesh.surface_get_format(surface)
		var count: int = mesh.surface_get_array_len(surface)
		if (
			mesh.surface_get_primitive_type(surface) != Mesh.PRIMITIVE_TRIANGLES
			or format != position_only_format
			or mesh.surface_get_array_index_len(surface) != 0
			or count < 3 or count % 3 != 0 or count > 2147483647 - vertices
		):
			return false
		vertices += count
	if vertices <= remaining * 3:
		return false
	# Incomplete resources still take the original engine path.
	for surface in mesh.get_surface_count():
		var arrays: Array = mesh.surface_get_arrays(surface)
		if (
			arrays.size() != Mesh.ARRAY_MAX
			or not arrays[Mesh.ARRAY_VERTEX] is PackedVector3Array
			or arrays[Mesh.ARRAY_VERTEX].size() != mesh.surface_get_array_len(surface)
		):
			return false
	return true


static func position_only_surface_format() -> int:
	var version := &"ARRAY_FLAG_FORMAT_CURRENT_VERSION"
	if not ClassDB.class_has_integer_constant(&"RenderingServer", version):
		return 0
	return ClassDB.class_get_integer_constant(&"RenderingServer", version) | Mesh.ARRAY_FORMAT_VERTEX


func cull_ranges(mesh: Mesh, modes: PackedInt32Array, total: int) -> Array[Vector2i]:
	if modes.is_empty() or total == 0:
		return []
	var uniform := true
	for mode in modes:
		if mode != modes[0]:
			uniform = false
			break
	if uniform:
		return [Vector2i(total, modes[0])]
	if not mesh is ArrayMesh:
		return []
	# ArrayMesh.get_faces() flattens triangle surfaces in order. Store only
	# exclusive ends so per-frame geometry and triangle indices stay intact.
	var ranges: Array[Vector2i] = []
	var end := 0
	for surface in modes.size():
		var topology: int = mesh.surface_get_primitive_type(surface)
		if topology not in [Mesh.PRIMITIVE_TRIANGLES, Mesh.PRIMITIVE_TRIANGLE_STRIP]:
			continue
		var count: int = mesh.surface_get_array_index_len(surface)
		if count == 0:
			count = mesh.surface_get_array_len(surface)
		if count < 3 or (topology == Mesh.PRIMITIVE_TRIANGLES and count % 3 != 0):
			return []
		end += int(count / 3) if topology == Mesh.PRIMITIVE_TRIANGLES else count - 2
		ranges.append(Vector2i(end, modes[surface]))
	return ranges if end == total else []


func face_cull(ranges: Array, triangle: int) -> int:
	var low := 0
	var high := ranges.size()
	while low < high:
		var mid := (low + high) >> 1
		if triangle < ranges[mid].x:
			high = mid
		else:
			low = mid + 1
	return ranges[low].y if low < ranges.size() else CULL_UNKNOWN


func root_path(node: Node) -> NodePath:
	return node.get_tree().current_scene.get_path_to(node)


func unproject(point: Dictionary, depth: float) -> Vector3:
	var clip := inverse_projection * Vector4(2.0 * point.x - 1.0, 1.0 - 2.0 * point.y, depth, 1.0)
	return transform * (Vector3(clip.x, clip.y, clip.z) / clip.w)


func pick(point: Dictionary) -> Dictionary:
	var start := unproject(point, -1.0)
	var end := unproject(point, 1.0)
	var nearest := INF
	var hit: Variant = null
	for item in meshes:
		var faces: PackedVector3Array = item.faces
		for index in range(0, faces.size(), 3):
			var position: Variant = Geometry3D.segment_intersects_triangle(
				start, end, faces[index], faces[index + 1], faces[index + 2]
			)
			if position == null:
				continue
			var distance: float = start.distance_to(position)
			if distance < nearest:
				var normal := (
					(faces[index + 2] - faces[index])
					. cross(faces[index + 1] - faces[index])
					. normalized()
				)
				var mode := face_cull(item.culls, int(index / 3))
				# Godot flips face culling for mirrored mesh instances. Keep the
				# receipt's world-space normal, correcting only the facing test.
				var facing: float = normal.dot(end - start) * item.orientation
				if (
					(mode == BaseMaterial3D.CULL_BACK and facing >= 0.0)
					or (mode == BaseMaterial3D.CULL_FRONT and facing <= 0.0)
				):
					continue
				nearest = distance
				hit = {
					"nodePath": item.path,
					"triangle": index / 3,
					"position": vector(position),
					"normal": vector(normal),
					"distance": distance
				}
	return {
		"capability": "frozen-static-mesh-ray",
		"hit": hit,
		"skipped": skipped,
		"triangles": triangles
	}


func vector(value: Vector3) -> Array:
	return [value.x, value.y, value.z]


func pick_box(rectangle: Dictionary) -> Dictionary:
	var matrix := inverse_projection.inverse() * Projection(transform.affine_inverse())
	var result: Dictionary = preload("res://beaver_live_preview/box_picking.gd").select(
		meshes, matrix, rectangle
	)
	result.skipped = skipped
	result.triangles = triangles
	return result
