# Isolated three-pane GLB review. Pass baseline, candidate and local reference after --.
extends Control

const WIRE = preload("res://opaque_face_wire.gd")
const SHADER = preload("res://opaque_face_wire.gdshader")
const NAMES := ["旧版 · 下颌定位", "候选 · 前颊支撑", "银狼 · 中性参考"]
const POSES := [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 0.35, 0.85], [1, 1, 1]]
var pivots: Array[Node3D] = []
var cameras: Array[Camera3D] = []
var models: Array[MeshInstance3D] = []
var solids: Array[Mesh] = []
var overlays: Array[Mesh] = []
var suns: Array[DirectionalLight3D] = []
var wire := ShaderMaterial.new()
var clay := StandardMaterial3D.new()
var lines := CheckButton.new()
var sweep := CheckButton.new()
var angle := HSlider.new()
var poses := OptionButton.new()
var yaw := 90.0
var pitch := 0.0
var span := 0.68
var pan := Vector2(0, -0.212)
var direction := 1.0
var span_review := false


func _ready() -> void:
	get_window().title = "Beaver 测试台 | 前颊支撑 · 耳根隔离"
	var args := OS.get_cmdline_user_args()
	span_review = args.size() == 4 and args[3] == "--return-span"
	if span_review:
		args = args.slice(0, 3)
		get_window().title = "Beaver 测试台 | 独立脸 · 下颌与表情"
		yaw = 45.0
		span = 1.38 / 1.26
		pan = Vector2.ZERO
	if args.size() != 3:
		get_tree().quit(1)
		return
	wire.shader = SHADER
	clay.albedo_color = Color("#b0b8c5")
	clay.roughness = 0.88
	clay.cull_mode = BaseMaterial3D.CULL_DISABLED
	var panel := VBoxContainer.new()
	add_child(panel)
	panel.set_anchors_and_offsets_preset(
		Control.PRESET_FULL_RECT, Control.PRESET_MODE_KEEP_SIZE, 12
	)
	var menu := HBoxContainer.new()
	panel.add_child(menu)
	for spec in [
		["正面", 0, 0],
		["45°", 45, 0],
		["左侧", -90, 0],
		["右侧", 90, 0],
		["后侧", 115, 0],
		["底面", 0, -90],
		["前颊近景", 90, 0]
	]:
		var button := Button.new()
		button.text = spec[0]
		button.pressed.connect(_preset.bind(spec[1], spec[2], spec[0] == "前颊近景"))
		menu.add_child(button)
	lines.text = "表面线框"
	lines.toggled.connect(_display)
	menu.add_child(lines)
	for title in ["中性", "张嘴", "左闭眼", "右闭眼", "混合", "张嘴 + 闭眼"]:
		poses.add_item(title)
	poses.item_selected.connect(func(_i): _display(false))
	menu.add_child(poses)
	sweep.text = "移动光源"
	menu.add_child(sweep)
	angle.min_value = -105
	angle.max_value = 105
	angle.step = 0.01
	angle.value = 45.85
	angle.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	angle.value_changed.connect(_light)
	menu.add_child(angle)
	var panes := HBoxContainer.new()
	panes.size_flags_vertical = Control.SIZE_EXPAND_FILL
	panel.add_child(panes)
	for i in 3:
		if not _pane(panes, args[i], i):
			push_error("Cannot load pane " + str(i))
			get_tree().quit(1)
			return
	var hint := Label.new()
	hint.text = "左键旋转  ·  右键平移  ·  滚轮缩放  ·  滑条同步调光  ·  线框仅显示中性脸"
	panel.add_child(hint)
	_sync()
	_light(angle.value)
	_display(false)
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var pic := get_viewport().get_texture().get_image()
	if pic == null or pic.is_empty() or pic.save_png("res://ready.png") != OK:
		get_tree().quit(1)
		return
	print("GUIDED_BENCH_READY ", models.size(), " panes, pid=", OS.get_process_id())


func _pane(host: Control, path: String, i: int) -> bool:
	var gltf := GLTFDocument.new()
	var state := GLTFState.new()
	if gltf.append_from_file(path, state) != OK:
		return false
	var scene := gltf.generate_scene(state)
	var pane := VBoxContainer.new()
	pane.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	host.add_child(pane)
	var label := Label.new()
	label.text = "新版 · 独立脸" if span_review and i == 1 else NAMES[i]
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label.add_theme_font_size_override("font_size", 19)
	pane.add_child(label)
	var container := SubViewportContainer.new()
	container.size_flags_vertical = Control.SIZE_EXPAND_FILL
	container.stretch = true
	container.gui_input.connect(_gesture)
	pane.add_child(container)
	var vp := SubViewport.new()
	vp.own_world_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	vp.msaa_3d = Viewport.MSAA_4X
	container.add_child(vp)
	var world := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("#181c24")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("#d3ddf1")
	env.ambient_light_energy = 0.42
	world.environment = env
	vp.add_child(world)
	var sun := DirectionalLight3D.new()
	sun.light_energy = 0.75
	vp.add_child(sun)
	suns.append(sun)
	var cam := Camera3D.new()
	vp.add_child(cam)
	cam.set_orthogonal(1.0, 0.02, 10.0)
	cam.make_current()
	cameras.append(cam)
	var pivot := Node3D.new()
	vp.add_child(pivot)
	pivots.append(pivot)
	var adjust := Node3D.new()
	pivot.add_child(adjust)
	adjust.add_child(scene)
	var found := scene.find_children("*", "MeshInstance3D", true, false)
	if found.size() != 1:
		return false
	var model := found[0] as MeshInstance3D
	if model.mesh.get_surface_count() != 1:
		return false
	var vertices: PackedVector3Array = model.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	var tf := adjust.global_transform.affine_inverse() * model.global_transform
	var box := AABB(tf * vertices[0], Vector3.ZERO)
	for v in vertices:
		box = box.expand(tf * v)
	adjust.scale = Vector3.ONE / box.size.y
	adjust.position = -box.get_center() / box.size.y
	models.append(model)
	solids.append(model.mesh)
	overlays.append(WIRE.build(model.mesh))
	return true


func _display(on: bool) -> void:
	lines.set_pressed_no_signal(on)
	poses.disabled = on
	for i in models.size():
		var m := models[i]
		m.mesh = overlays[i] if on else solids[i]
		m.material_override = wire if on else clay
		if not on and i < 2:
			for k in 3:
				var key := m.find_blend_shape_by_name(["MouthOpen", "blink.L", "blink.R"][k])
				m.set_blend_shape_value(key, POSES[poses.selected][k])


func _process(delta: float) -> void:
	if sweep.button_pressed:
		angle.value += direction * delta * 40
		if absf(angle.value) >= 105:
			direction *= -1


func _light(value: float) -> void:
	for sun in suns:
		sun.rotation_degrees = Vector3(-20, value, 0)


func _preset(y: float, p: float, close: bool) -> void:
	yaw = y
	pitch = p
	span = 0.68 if close else 1.38 / 1.26
	pan = Vector2(0, -0.212) if close else Vector2.ZERO
	_sync()


func _sync() -> void:
	for i in pivots.size():
		pivots[i].rotation_degrees = Vector3(pitch, yaw, 0)
		cameras[i].size = span
		cameras[i].position = Vector3(pan.x, pan.y, 3.5)


func _gesture(event: InputEvent) -> void:
	if event is InputEventMouseMotion:
		if event.button_mask & MOUSE_BUTTON_MASK_LEFT:
			yaw += event.relative.x * 0.45
			pitch = clampf(pitch + event.relative.y * 0.45, -90, 90)
		elif event.button_mask & MOUSE_BUTTON_MASK_RIGHT:
			pan += (
				Vector2(-event.relative.x, event.relative.y)
				* span
				/ cameras[0].get_viewport().size.y
			)
	elif event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			span = maxf(0.25, span / 1.1)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			span = minf(2.2, span * 1.1)
	_sync()
