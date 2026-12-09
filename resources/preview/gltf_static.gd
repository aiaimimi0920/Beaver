extends SceneTree

const MAX_NODES := 16000
const MIN_SIZE := 0.00005
const MAX_COORDINATE := 1000000.0
const CAMERA_ALGORITHM := "projected-bounds-v2"
var config: Dictionary


func _initialize() -> void:
	call_deferred("capture")


func receipt(status: String, mesh_count := 0) -> void:
	var file := FileAccess.open(str(config.output) + "/model-render.json", FileAccess.WRITE)
	if file == null:
		quit(2)
		return
	file.store_string(JSON.stringify({
		"status": status,
		"sourceSha256": config.sourceSha256,
		"meshCount": mesh_count,
		"camera": CAMERA_ALGORITHM,
	}))
	file.close()
	quit(0 if status == "complete" else 2)


func bounds_for(scene: Node) -> Dictionary:
	var deferred: Array[Node] = [scene]
	var bounds := AABB()
	var count := 0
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
				# Godot's zero-area meshes may have a tiny injected bound on each axis.
				if axes[1] > MIN_SIZE:
					bounds = box if count == 0 else bounds.merge(box)
					count += 1
		for child in node.get_children():
			deferred.push_back(child)
	if count == 0:
		return {"error": "PREVIEW_GLTF_NO_VISIBLE_GEOMETRY"}
	if bounds.get_center().abs().length() > MAX_COORDINATE or bounds.size.length() > MAX_COORDINATE:
		return {"error": "PREVIEW_GLTF_INVALID_BOUNDS"}
	return {"bounds": bounds, "meshCount": count}


func make_camera(view: SubViewport, bounds: AABB) -> Camera3D:
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color(0.12, 0.14, 0.17)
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


func has_foreground(image: Image) -> bool:
	# A small regular sample is enough to detect an all-background capture.
	var back := image.get_pixel(0, 0)
	for y in range(1, 64):
		for x in range(1, 64):
			var color := image.get_pixel(x * image.get_width() / 64, y * image.get_height() / 64)
			if absf(color.r - back.r) + absf(color.g - back.g) + absf(color.b - back.b) > 0.04:
				return true
	return false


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
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(view)
	view.add_child(model)
	var summary := bounds_for(model)
	if summary.has("error"):
		receipt(summary.error)
		return
	make_camera(view, summary.bounds)
	await process_frame
	await RenderingServer.frame_post_draw
	await process_frame
	await RenderingServer.frame_post_draw
	var frame := view.get_texture().get_image()
	if frame == null or frame.is_empty() or not has_foreground(frame):
		receipt("PREVIEW_GLTF_EMPTY_FRAME")
		return
	if frame.save_png(str(config.output) + "/model-render.png") != OK:
		receipt("PREVIEW_GLTF_CAPTURE_WRITE_FAILED")
		return
	receipt("complete", summary.meshCount)
