extends SceneTree

const MAX_NODES := 16000
const MIN_SIZE := 0.00005
const MAX_COORDINATE := 1000000.0
const CAMERA_ALGORITHM := "projected-visible-bounds-v3"
const OPPOSITE_CAMERA_ALGORITHM := "projected-visible-bounds-opposite-v1"
const FRAME_FORMAT := "rgba8-premultiplied-v1"
var config: Dictionary


func _initialize() -> void:
	call_deferred("capture")


func receipt(status: String, mesh_count := 0, camera_source := CAMERA_ALGORITHM) -> void:
	var file := FileAccess.open(str(config.output) + "/model-render.json", FileAccess.WRITE)
	if file == null:
		quit(2)
		return
	file.store_string(JSON.stringify({
		"status": status,
		"sourceSha256": config.sourceSha256,
		"meshCount": mesh_count,
		"camera": camera_source,
		"frameFormat": FRAME_FORMAT,
	}))
	file.close()
	quit(0 if status == "complete" else 2)


func definitely_transparent(mesh: MeshInstance3D, allow_cutout: bool) -> bool:
	if mesh.material_overlay != null:
		return false
	for index in mesh.mesh.get_surface_count():
		var active := mesh.get_active_material(index)
		if not active is StandardMaterial3D:
			return false
		var material := active as StandardMaterial3D
		var alpha_mix := (
			material.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA
			or material.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS
		)
		# A constant zero-alpha cutout paints no pixels either. Keep texture,
		# vertex, coverage AA, near-zero cutoff and point classification conservative.
		var zero_cutout := (
			allow_cutout
			and material.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
			and material.alpha_antialiasing_mode == BaseMaterial3D.ALPHA_ANTIALIASING_OFF
			and material.alpha_scissor_threshold >= 1.0 / 255.0
		)
		if (
			not (alpha_mix or zero_cutout)
			or material.blend_mode != BaseMaterial3D.BLEND_MODE_MIX
			or material.albedo_color.a != 0.0
			or material.albedo_texture != null
			or material.vertex_color_use_as_albedo
			or material.emission_enabled
			or material.refraction_enabled
			or material.next_pass != null
		):
			return false
	return true



enum AxialKind { NONE, LINES, POINTS }


func axial_surface_kind(mesh: Mesh) -> AxialKind:
	var array_mesh := mesh as ArrayMesh
	if array_mesh == null or array_mesh.get_surface_count() == 0:
		return AxialKind.NONE
	var kind := AxialKind.LINES
	for index in array_mesh.get_surface_count():
		match array_mesh.surface_get_primitive_type(index):
			Mesh.PRIMITIVE_POINTS:
				kind = AxialKind.POINTS
			Mesh.PRIMITIVE_LINES, Mesh.PRIMITIVE_LINE_STRIP:
				pass
			_:
				return AxialKind.NONE
	return kind


func invalid_bounds(bounds: AABB) -> bool:
	return bounds.get_center().abs().length() > MAX_COORDINATE or bounds.size.length() > MAX_COORDINATE


func bounds_for(scene: Node) -> Dictionary:
	var deferred: Array[Node] = [scene]
	var bounds := AABB()
	var count := 0
	var filtering := false
	var framed_bounds := AABB()
	var framed_count := 0
	var visited := 0
	while not deferred.is_empty():
		var node: Node = deferred.pop_back()
		visited += 1
		if visited > MAX_NODES:
			return {"error": "PREVIEW_GLTF_NODE_LIMIT"}
		if node is MeshInstance3D:
			var mesh := node as MeshInstance3D
			if mesh.mesh != null and mesh.mesh.get_surface_count() > 0 and mesh.is_visible_in_tree():
				var box := mesh.global_transform * mesh.get_aabb()
				if not box.position.is_finite() or not box.end.is_finite():
					return {"error": "PREVIEW_GLTF_INVALID_BOUNDS"}
				var axes: Array[float] = [box.size.x, box.size.y, box.size.z]
				axes.sort()
				# Real lines and points only need one span. Triangles still need two.
				var axial := AxialKind.NONE
				if axes[1] <= MIN_SIZE and axes[2] > MIN_SIZE:
					axial = axial_surface_kind(mesh.mesh)
				if axes[1] > MIN_SIZE or axial != AxialKind.NONE:
					var transparent := definitely_transparent(mesh, axial != AxialKind.POINTS)
					# Don't change the empty classification of previously unframed
					# one-axis points that are known to contribute no pixels.
					if axial != AxialKind.POINTS or not transparent:
						if transparent:
							if not filtering:
								filtering = true
								framed_bounds = bounds
								framed_count = count
						elif filtering:
							framed_bounds = box if framed_count == 0 else framed_bounds.merge(box)
							framed_count += 1
						bounds = box if count == 0 else bounds.merge(box)
						count += 1
		for child in node.get_children():
			deferred.push_back(child)
	if count == 0:
		return {"error": "PREVIEW_GLTF_NO_VISIBLE_GEOMETRY"}
	# The original geometry still has to pass every range check.
	if invalid_bounds(bounds):
		return {"error": "PREVIEW_GLTF_INVALID_BOUNDS"}
	if filtering:
		if framed_count == 0:
			return {"error": "PREVIEW_GLTF_EMPTY_FRAME"}
		if not invalid_bounds(framed_bounds):
			return {"bounds": framed_bounds, "meshCount": framed_count}
	return {"bounds": bounds, "meshCount": count}


func make_camera(view: SubViewport, bounds: AABB) -> Camera3D:
	var environment := Environment.new()
	environment.background_mode = Environment.BG_CLEAR_COLOR
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color.WHITE
	environment.ambient_light_energy = 0.95
	var camera := Camera3D.new()
	camera.environment = environment
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.keep_aspect = Camera3D.KEEP_HEIGHT
	var diameter := maxf(bounds.size.length(), 0.0001)
	camera.near = maxf(0.00001, diameter * 0.01)
	camera.far = maxf(1.0, diameter * 6.0)
	view.add_child(camera)
	var center := bounds.get_center()
	camera.position = center + Vector3(0.18, 0.12, 1.0).normalized() * diameter * 2.4
	camera.look_at(center, Vector3.UP)
	# The AABB's projected spans leave the same margin in either viewing axis.
	# Orthographic size is height; convert the horizontal requirement to height.
	var basis := camera.global_transform.basis
	var horizontal := basis.x.abs().dot(bounds.size)
	var vertical := basis.y.abs().dot(bounds.size)
	var aspect := float(view.size.x) / float(view.size.y)
	camera.size = maxf(0.0001, maxf(vertical, horizontal / aspect) * 1.18)
	camera.make_current()
	var key := DirectionalLight3D.new()
	key.light_energy = 0.7
	key.rotation_degrees = Vector3(-36.0, 25.0, 0.0)
	view.add_child(key)
	return camera


func draw_frame(view: SubViewport) -> Image:
	view.render_target_update_mode = SubViewport.UPDATE_ONCE
	await process_frame
	await RenderingServer.frame_post_draw
	return view.get_texture().get_image()


func has_no_pixels(frame: Image) -> bool:
	return frame == null or frame.is_empty() or frame.is_invisible()


func apply_authored_static_morphs(state: GLTFState, model: Node) -> void:
	# Older importers may not expose the generated NodePath. Do not guess from author names.
	if not ClassDB.class_has_method(&"GLTFNode", &"get_scene_node_path"):
		return
	var document := state.get_json()
	var declared_nodes: Variant = document.get("nodes", [])
	var animations: Variant = document.get("animations", [])
	if not declared_nodes is Array or not animations is Array or not animations.is_empty():
		return
	var nodes := state.get_nodes()
	var meshes := state.get_meshes()
	if nodes.size() != declared_nodes.size() or nodes.size() > MAX_NODES:
		return
	var seen := {}
	var pending := []
	for index in nodes.size():
		var imported := nodes[index]
		var source_node: Variant = declared_nodes[index]
		if imported == null or not source_node is Dictionary or imported.skin >= 0:
			continue
		var mesh_index := imported.mesh
		if mesh_index < 0 or mesh_index >= meshes.size() or source_node.get("mesh", -1) != mesh_index:
			continue
		var gltf_mesh := meshes[mesh_index]
		if gltf_mesh == null:
			continue
		var source_mesh := gltf_mesh.get_mesh()
		if source_mesh == null:
			continue
		var count := source_mesh.get_blend_shape_count()
		if count <= 0 or count > 128:
			continue
		var node_path: NodePath = imported.call(&"get_scene_node_path", state, false)
		if not safe_morph_path(node_path):
			continue
		var instance := model.get_node_or_null(node_path) as MeshInstance3D
		if instance == null or (instance != model and not model.is_ancestor_of(instance)):
			continue
		if instance.mesh != source_mesh.get_mesh() or instance.get_blend_shape_count() != count:
			continue
		var identity := instance.get_instance_id()
		if seen.has(identity):
			# Don't apply either declaration to an ambiguously addressed instance.
			return
		seen[identity] = true
		var weights: Variant = source_node.get("weights") if source_node.has("weights") else gltf_mesh.get_blend_weights()
		if bounded_morph_weights(weights, count):
			pending.append([instance, weights])
	for entry in pending:
		var instance: MeshInstance3D = entry[0]
		var weights: Variant = entry[1]
		for shape in weights.size():
			var weight := float(weights[shape])
			if instance.get_blend_shape_value(shape) != weight:
				instance.set_blend_shape_value(shape, weight)


func safe_morph_path(path: NodePath) -> bool:
	if path.is_empty() or path.is_absolute() or path.get_subname_count() != 0:
		return false
	if path == NodePath("."):
		return true
	for index in path.get_name_count():
		if path.get_name(index) in [&"", &".", &".."]:
			return false
	return true


func bounded_morph_weights(weights: Variant, count: int) -> bool:
	if (not weights is Array and not weights is PackedFloat32Array) or weights.size() != count:
		return false
	var total := 0.0
	for weight in weights:
		if (not weight is int and not weight is float) or not is_finite(float(weight)) or float(weight) < 0.0:
			return false
		total += float(weight)
	# The existing imported box encloses the base and individual morph targets.
	# Convex poses stay in that envelope without a new bounds calculation.
	return total <= 1.0


func capture() -> void:
	config = JSON.parse_string(FileAccess.get_file_as_string("res://preview.json"))
	if DisplayServer.get_name() == "headless":
		receipt("PREVIEW_GLTF_GRAPHICS_REQUIRED")
		return
	var document := GLTFDocument.new()
	var state := GLTFState.new()
	if document.append_from_file(str(config.source), state) != OK:
		receipt("PREVIEW_GLTF_IMPORT_FAILED")
		return
	var model := document.generate_scene(state)
	if model == null:
		receipt("PREVIEW_GLTF_IMPORT_FAILED")
		return
	var view := SubViewport.new()
	view.size = Vector2i(int(config.width), int(config.height))
	view.own_world_3d = true
	view.transparent_bg = true
	view.render_target_update_mode = SubViewport.UPDATE_DISABLED
	root.add_child(view)
	view.add_child(model)
	apply_authored_static_morphs(state, model)
	var summary := bounds_for(model)
	if summary.has("error"):
		receipt(summary.error)
		return
	var camera := make_camera(view, summary.bounds)
	var camera_source := CAMERA_ALGORITHM
	var frame := await draw_frame(view)
	var empty_frame := has_no_pixels(frame)
	if empty_frame and frame != null and not frame.is_empty() and frame.get_size() == view.size:
		# A front-facing, one-sided surface may be on the other side.
		# Reuse the orthographic size: mirroring the view leaves the projected spans equal.
		var center: Vector3 = summary.bounds.get_center()
		camera.position = center * 2.0 - camera.position
		camera.look_at(center, Vector3.UP)
		camera_source = OPPOSITE_CAMERA_ALGORITHM
		frame = await draw_frame(view)
		empty_frame = has_no_pixels(frame)
	if empty_frame:
		receipt("PREVIEW_GLTF_EMPTY_FRAME")
		return
	if frame.get_size() != view.size:
		receipt("PREVIEW_GLTF_FRAME_SIZE_MISMATCH")
		return
	frame.convert(Image.FORMAT_RGBA8)
	var raw := FileAccess.open("res://capture.rgba", FileAccess.WRITE)
	if raw == null:
		receipt("PREVIEW_GLTF_CAPTURE_WRITE_FAILED")
		return
	raw.store_buffer(frame.get_data())
	var written := raw.get_error() == OK
	raw.close()
	if not written:
		receipt("PREVIEW_GLTF_CAPTURE_WRITE_FAILED")
		return
	receipt("complete", summary.meshCount, camera_source)
