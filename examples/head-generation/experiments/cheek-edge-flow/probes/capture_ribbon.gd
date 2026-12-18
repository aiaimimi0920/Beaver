# Offline GLB audit, not a hand-test scene. Run in an isolated capture project
# with the existing compare bench's opaque_face_wire.gd and .gdshader.
extends SceneTree

const PANEL := 640
const VIEWS := [[0, 0], [45, 0], [90, 0], [115, 0], [0, -90]]
const LABELS := ["Base", "Ribbon", "Reference"]
const WIRE = preload("res://opaque_face_wire.gd")
const SHADER = preload("res://opaque_face_wire.gdshader")

var pivots: Array[Node3D] = []
var models: Array[MeshInstance3D] = []
var solids: Array[Mesh] = []
var overlays: Array[Mesh] = []
var lights: Array[DirectionalLight3D] = []
var cameras: Array[Camera3D] = []
var captions: Array[Label] = []
var neutral_height := 0.0
var clay := StandardMaterial3D.new()
var wire := ShaderMaterial.new()
var fork_review := false
var bands_review := false
var profile_review := false


func _initialize() -> void:
	call_deferred("_capture")


func _pane(path: String, column: int) -> bool:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(path, state) != OK:
		return false
	var scene := doc.generate_scene(state)
	var host := SubViewportContainer.new()
	host.position = Vector2(column * PANEL, 0)
	root.add_child(host)
	var vp := SubViewport.new()
	vp.size = Vector2i(PANEL, PANEL)
	vp.own_world_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	vp.msaa_3d = Viewport.MSAA_4X
	host.add_child(vp)
	var world := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("#181c24")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("#d3ddf1")
	env.ambient_light_energy = 0.42
	world.environment = env
	vp.add_child(world)
	var light := DirectionalLight3D.new()
	light.light_energy = 0.75
	vp.add_child(light)
	lights.append(light)
	var cam := Camera3D.new()
	vp.add_child(cam)
	cam.position = Vector3(0, 0, 3.5)
	cam.set_orthogonal(1.38 / 1.26, 0.02, 10.0)
	cam.make_current()
	cameras.append(cam)
	var pivot := Node3D.new()
	vp.add_child(pivot)
	pivots.append(pivot)
	var adjust := Node3D.new()
	pivot.add_child(adjust)
	adjust.add_child(scene)
	var found = scene.find_children("*", "MeshInstance3D", true, false)
	if found.size() != 1:
		return false
	var model := found[0] as MeshInstance3D
	# get_aabb includes the open mouth. Normalize from neutral vertices only,
	# not from the union of all animation bounds (the reference has no poses).
	if model.mesh.get_surface_count() != 1:
		return false
	var vertices: PackedVector3Array = model.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	var transform := adjust.global_transform.affine_inverse() * model.global_transform
	var box := AABB(transform * vertices[0], Vector3.ZERO)
	for vertex in vertices:
		box = box.expand(transform * vertex)
	if column == 0:
		neutral_height = box.size.y
	if column == 1 and not is_equal_approx(neutral_height, box.size.y):
		push_error("Unexpected neutral head height change")
		return false
	adjust.scale = Vector3.ONE / box.size.y
	adjust.position = -box.get_center() / box.size.y
	models.append(model)
	solids.append(model.mesh)
	overlays.append(WIRE.build(model.mesh))
	var label := Label.new()
	label.text = LABELS[column]
	label.position = Vector2(16, 10)
	label.add_theme_font_size_override("font_size", 18)
	host.add_child(label)
	captions.append(label)
	print("READ ", path, " ", box.size, " ", model.get_blend_shape_count())
	return true


func _view(spec: Array, lines: bool) -> void:
	for i in models.size():
		var title = ["Span", "Fork", "Reference"][i] if fork_review else LABELS[i]
		if profile_review:
			title = ["Bands23", "Profile", "Reference"][i]
		elif bands_review:
			title = ["Fork", "Bands", "Reference"][i]
		captions[i].text = title + ("   /   bottom" if spec[1] else "   /   %d°" % spec[0])
		pivots[i].rotation_degrees = Vector3(spec[1], spec[0], 0)
		models[i].mesh = overlays[i] if lines else solids[i]
		models[i].material_override = wire if lines else clay
		lights[i].rotation_degrees = Vector3(-28, -25, 0)


func _save(path: String) -> void:
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var pic := root.get_texture().get_image()
	if pic == null or pic.get_size() != Vector2i(PANEL * 3, PANEL) or pic.save_png(path) != OK:
		push_error("Failed capture " + path)
		quit(1)


func _sweep(dst: String, start: int, prefix: String) -> void:
	for frame in 72:
		for light in lights:
			light.rotation_degrees = Vector3(-20, -105.0 + 210.0 * frame / 71, 0)
		await _save(dst.path_join(prefix + "%03d.png" % (start + frame)))


func _speech(dst: String) -> void:
	# All three panes are generated heads with the same expression channels.
	# Use neutral bounds once so the chin cannot move the camera as it opens.
	var labels := ["Base", "Profile", "Roll"]
	var indices: Array[int] = []
	for model in models:
		var idx := model.find_blend_shape_by_name("MouthOpen")
		if idx < 0:
			push_error("Missing MouthOpen")
			quit(1)
			return
		indices.append(idx)
	for view in 2:
		_view(VIEWS[view], false)
		for i in models.size():
			cameras[i].size = 0.34
			cameras[i].position.y = -0.365
			cameras[i].position.x = 0.19 if view else 0.0
		for step in 17:
			for i in models.size():
				models[i].set_blend_shape_value(indices[i], step / 16.0)
				captions[i].text = labels[i] + " / %d° / %d:16" % [VIEWS[view][0], step]
			await _save(dst.path_join("open%d_%02d.png" % [view, step]))
		await _sweep(dst, 72 * view, "speech")
	print("SPEECH_CAPTURE_DONE")
	quit()


func _capture() -> void:
	var args := OS.get_cmdline_user_args()
	var speech := args.size() == 5 and args[4] == "--speech"
	profile_review = args.size() == 5 and args[4] == "--profile"
	bands_review = profile_review or (args.size() == 5 and args[4] == "--surface-bands")
	fork_review = bands_review or (args.size() == 5 and args[4] == "--chin-fork")
	if args.size() != 4 and not speech and not fork_review:
		quit(1)
		return
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_DISABLED
	clay.albedo_color = Color("#b0b8c5")
	clay.roughness = 0.88
	clay.cull_mode = BaseMaterial3D.CULL_DISABLED
	wire.shader = SHADER
	for i in 3:
		if not _pane(args[i], i):
			push_error("Could not load single Face primitive")
			quit(1)
			return
	var dst := args[3]
	if speech:
		await _speech(dst)
		return
	for j in VIEWS.size():
		for lines in [false, true]:
			_view(VIEWS[j], lines)
			await _save(dst.path_join(("wire" if lines else "clay") + str(j) + ".png"))
		_view(VIEWS[j], false)
		await _sweep(dst, j * 72, "sweep")
	_view(VIEWS[2], false)
	for cam in cameras:
		cam.size = 0.68
		cam.position.y = -0.212
	await _sweep(dst, 0, "sun")
	if fork_review:
		for lines in [false, true]:
			_view([30, -40], lines)
			for i in models.size():
				cameras[i].size = 0.30
				cameras[i].position = Vector3(0.14, -0.29, 3.5)
			await _save(dst.path_join("chin_wire.png" if lines else "chin_clay.png"))
		_view([30, -40], false)
		await _sweep(dst, 0, "chin")
	for cam in cameras:
		cam.size = 1.38 / 1.26
		cam.position.y = 0
		cam.position.x = 0
	_view(VIEWS[0], false)
	var poses := [[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 0.35, 0.85], [1, 1, 1]]
	var labels := ["MouthOpen", "blink.L", "blink.R", "1 + 0.35 + 0.85", "1 + 1 + 1"]
	captions[2].text = "Reference   /   neutral"
	for j in poses.size():
		for i in 2:
			var title = ["Span", "Fork"][i] if fork_review else LABELS[i]
			if profile_review:
				title = ["Bands23", "Profile"][i]
			elif bands_review:
				title = ["Fork", "Bands"][i]
			captions[i].text = title + "   /   " + labels[j]
			var names := ["MouthOpen", "blink.L", "blink.R"]
			for k in 3:
				var index := models[i].find_blend_shape_by_name(names[k])
				if index == -1:
					push_error("Missing " + names[k])
					quit(1)
					return
				models[i].set_blend_shape_value(index, poses[j][k])
		await _save(dst.path_join("pose%d.png" % j))
	print("RIBBON_CAPTURE_DONE")
	quit()
