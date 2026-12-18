extends RefCounted

# Make a single drawing surface for clay, quad lines and raw triangles.
# The same indexed corners expand all three native blend shapes as well.
const KEYS := ["MouthOpen", "blink.L", "blink.R"]
const BARY := [Vector2.RIGHT, Vector2.DOWN, Vector2.ZERO]


static func from_entry(entry: Dictionary) -> ArrayMesh:
	var path := ProjectSettings.globalize_path(entry.path)
	if not FileAccess.file_exists(path) or FileAccess.get_sha256(path) != entry.sha:
		push_error("Missing or changed face: " + path)
		return null
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(path, state) != OK:
		return null
	var scene := doc.generate_scene(state)
	if scene == null:
		return null
	var found := scene.find_children("*", "MeshInstance3D", true, false)
	var source: ArrayMesh = found[0].mesh if found.size() == 1 else null
	scene.free()
	if source == null or source.get_surface_count() != 1:
		return null
	var shapes := source.surface_get_blend_shape_arrays(0)
	if (
		shapes.size() != (3 if entry.has("definition") else 0)
		or source.blend_shape_mode != Mesh.BLEND_SHAPE_MODE_NORMALIZED
	):
		return null
	var base := source.surface_get_arrays(0)
	var index: PackedInt32Array = base[Mesh.ARRAY_INDEX]
	var digest := HashingContext.new()
	digest.start(HashingContext.HASH_SHA256)
	digest.update(index.to_byte_array())
	var mask := Marshalls.base64_to_raw(entry.mask)
	if digest.finish().hex_encode() != entry.index_sha or index.size() != mask.size() * 3:
		push_error("Wrong triangle order for wire overlay: " + path)
		return null

	var result := ArrayMesh.new()
	result.blend_shape_mode = source.blend_shape_mode
	var targets: Array[Array] = []
	for k in shapes.size():
		if source.get_blend_shape_name(k) != KEYS[k]:
			return null
		result.add_blend_shape(KEYS[k])
		targets.append(_expand(shapes[k], index))
	var data := _expand(base, index)
	var uv := PackedVector2Array()
	var colors := PackedColorArray()
	var field := Marshalls.base64_to_raw(entry.get("field", "")).to_float32_array()
	var weights := PackedFloat32Array()
	weights.resize(index.size() * 4)
	var offset := 0
	uv.resize(index.size())
	colors.resize(index.size())
	for i in mask.size():
		var flags := int(mask[i])
		var edges := Color(flags & 1, (flags >> 1) & 1, (flags >> 2) & 1)
		for j in 3:
			uv[3 * i + j] = BARY[j]
			edges.a = (flags >> (3 + j)) & 1
			colors[3 * i + j] = edges
			# Whole triangles only. A shared heel vertex also belongs to skin.
			var start := 4 * (3 * i + j)
			weights[start + 3] = float((flags >> 6) & 1)
			if edges.a > 0.0 and entry.has("field"):
				if offset + 3 > field.size():
					return null
				for k in 3:
					weights[start + k] = field[offset + k]
				offset += 3
	if offset != field.size():
		return null
	data[Mesh.ARRAY_TEX_UV] = uv
	data[Mesh.ARRAY_COLOR] = colors
	data[Mesh.ARRAY_CUSTOM0] = weights
	var format := Mesh.ARRAY_CUSTOM_RGBA_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT
	result.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, data, targets, {}, format)
	# Keep the original custom normals independently inspectable. For geometry
	# inspection only, integrate triangle areas over exact neutral positions.
	var studio := ArrayMesh.new()
	studio.blend_shape_mode = result.blend_shape_mode
	var neutral: PackedVector3Array = data[Mesh.ARRAY_VERTEX]
	_smooth(data, neutral)
	for k in targets.size():
		studio.add_blend_shape(KEYS[k])
		_smooth(targets[k], neutral)
	studio.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, data, targets, {}, format)
	studio.set_meta("export", result)
	return studio


static func _smooth(data: Array, neutral: PackedVector3Array) -> void:
	var points: PackedVector3Array = data[Mesh.ARRAY_VERTEX]
	var sum: Dictionary[Vector3, Vector3] = {}
	for i in range(0, points.size(), 3):
		var normal := (points[i + 2] - points[i]).cross(points[i + 1] - points[i])
		for j in 3:
			var key := neutral[i + j]
			sum[key] = sum.get(key, Vector3.ZERO) + normal
	var normals: PackedVector3Array = data[Mesh.ARRAY_NORMAL]
	for i in points.size():
		var n := sum[neutral[i]]
		if n.length_squared() > 0.0:
			normals[i] = n.normalized()
	data[Mesh.ARRAY_NORMAL] = normals


static func _expand(source: Array, index: PackedInt32Array) -> Array:
	var result := []
	result.resize(Mesh.ARRAY_MAX)
	for slot in [Mesh.ARRAY_VERTEX, Mesh.ARRAY_NORMAL]:
		var origin: PackedVector3Array = source[slot]
		var values := PackedVector3Array()
		values.resize(index.size())
		for j in index.size():
			values[j] = origin[index[j]]
		result[slot] = values
	return result


static func fit(mesh: MeshInstance3D, parent: Node3D, align_nose := false) -> void:
	# Use the actual neutral vertices, never a union of animated bounds.
	var transform := parent.global_transform.affine_inverse() * mesh.global_transform
	var points: PackedVector3Array = mesh.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	var box := AABB(transform * points[0], Vector3.ZERO)
	for v in points:
		box = box.expand(transform * v)
	parent.scale = Vector3.ONE / box.size.y
	var origin := box.get_center()
	if align_nose:
		# The rearmost point is on the ear itself. Align by the unchanged
		# sagittal plane and nose instead of panning both sides by half the edit.
		origin.x = 0.0
		origin.z = box.end.z - 0.30 * box.size.y
	parent.position = -origin / box.size.y
