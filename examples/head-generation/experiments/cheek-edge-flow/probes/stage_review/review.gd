extends Control

const UI := preload("res://review_ui.gd")
const GEOMETRY := preload("res://review_mesh.gd")
const PANE := preload("res://review_pane.gd")
const EAR := preload("res://review_pinna.gd")
const VIEWS := [
	"四视图", "正面", "左 45°", "右 45°", "左侧", "右侧", "仰视", "底面", "鼻侧", "下颌", "斜仰", "眉上", "侧颊", "唇下", "颏底"
]
const LIP := 13
const SOLE := 14
const FRAMING := {
	LIP: Vector3(0.0241, -0.2977, 2.45),
	SOLE: Vector3(0.0367, -0.0214, 3.48),
}
const ANGLES := [
	Vector2.ZERO,
	Vector2.ZERO,
	Vector2(-45, 0),
	Vector2(45, 0),
	Vector2(-90, 0),
	Vector2(90, 0),
	Vector2(30, -40),
	Vector2(0, -90),
	Vector2(-12, -2),
	Vector2(30, -40),
	Vector2(-53.4, -18.68),
	Vector2(1.96, -0.98),
	Vector2(90, 0),
	Vector2(4.31332, -24.12791),
	Vector2(3.96935, -81.70799),
]
const MODES := ["白模", "四边面", "三角面", "材质", "原法线"]
var overview := [1, 3, 5, 6]
var remeshed := false
var mentum := false
var pinna := false
var ear := EAR.new()
var swap_ear: Button
var names := VIEWS
var entries: Array
var meshes: Array[ArrayMesh] = []
var cards: Array[Dictionary] = []
var angles: Array[Button]
var materials: Array[Button]
var sources: Array[Button]
var peaks: Array
var moved: int
var lobe := false
var caps := false
var taper := false
var contour := false
var hide_ears: Button
var grid := GridContainer.new()
var view := 0
var mode := 1
var other := 2
var rotation_xy := Vector2.ZERO
var pan := Vector2.ZERO
var zoom := 1.0
var blink: HSlider
var mouth: HSlider
var light: HSlider
var sweep: Button
var mark: Button
var note: Label
var hint: Label
var speed := 1.0
var sweep_angle := 32.0
var message_until := 0
var holding := false


func _ready() -> void:
	get_window().title = "Beaver  /  面部阶段审核"
	get_window().min_size = Vector2i(1170, 690)
	Engine.max_fps = 60
	UI.apply(self)
	var background := ColorRect.new()
	background.color = Color("#0e1621")
	add_child(background)
	background.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var info = JSON.parse_string(FileAccess.get_file_as_string("res://faces/review.json"))
	if not (
		info is Dictionary
		and info.get("models", []).size() == 3
		and info.get("peaks") is Array
		and info.get("count", 0) > 0
		and (
			(info.get("comparison", "distance") == "distance" and info.peaks.size() == 101)
			or (info.get("comparison") == "support" and info.peaks.is_empty())
		)
	):
		UI.label(self, "未找到完整的审核数据，请重新生成工作台。", UI.AMBER, 20)
		return
	entries = info.models
	peaks = info.peaks
	remeshed = peaks.is_empty()
	mentum = remeshed and info.get("mentum", false) == true
	pinna = remeshed and info.get("pinna", false) == true
	lobe = pinna and info.get("lobe", false) == true
	caps = pinna and info.get("caps", false) == true
	taper = caps and info.get("taper", false) == true
	contour = taper and info.get("contour", false) == true
	if pinna:
		names = VIEWS.slice(0, EAR.OBLIQUE) + EAR.LABELS
		overview = [1, EAR.OBLIQUE, EAR.SIDE, EAR.BACK]
		mode = 0
		get_window().title = "Beaver  /  双耳阶段审核"
		if caps:
			names += EAR.ENDS
			overview = [EAR.SIDE, EAR.OBLIQUE, EAR.UPPER, EAR.LOWER]
			if taper:
				names.append("下半耳")
				overview = [EAR.SIDE, EAR.TAPER, EAR.LOBE, EAR.LOBE_FRONT]
			mode = 1
			if contour:
				names.append("耳后衔接")
				overview = [1, EAR.REVEAL, EAR.SIDE, EAR.LOBE_FRONT]
				mode = 0
				get_window().title = "Beaver  /  脸廓与双耳审核"
			get_window().title += "  /  " + entries[0].tag
	elif mentum:
		overview = [1, 3, LIP, SOLE]
	elif remeshed:
		overview[3] = 10
	moved = info.count
	for i in 3:
		var mesh := GEOMETRY.from_entry(entries[i])
		if not mesh and i != 2:
			UI.label(self, "审核文件与模型不匹配：" + entries[i].path, UI.AMBER, 20)
			return
		meshes.append(mesh)
	_layout()
	if not meshes[2]:
		sources[0].disabled = true
		other = 1
	get_window().focus_exited.connect(_hold.bind(false))
	_refresh()
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	print("FACE_REVIEW_READY ", get_window().size, " ", entries[0].sha, " reference=", other == 2)
	if OS.get_cmdline_user_args().has("--verify-review"):
		await load("res://verify_review.gd").new().run(self)


func _layout() -> void:
	var layout := VBoxContainer.new()
	add_child(layout)
	layout.set_anchors_and_offsets_preset(
		Control.PRESET_FULL_RECT, Control.PRESET_MODE_KEEP_SIZE, 16
	)
	layout.add_theme_constant_override("separation", 11)
	var bar := UI.row(layout, 7)
	UI.label(bar, "BEAVER", UI.MINT, 21)
	UI.spacer(bar, 5)
	var heading := "双耳审核台" if pinna else "面部审核台"
	UI.label(bar, "脸廓与双耳" if contour else heading, UI.LIGHT, 22)
	UI.spacer(bar, 10)
	UI.label(bar, " /  " + entries[0].tag, UI.MUTED)
	UI.spacer(bar)
	UI.label(bar, "右侧对照", UI.MUTED)
	sources = UI.tabs(bar, ["银狼", "上一版  " + entries[1].tag], _change_source)
	UI.spacer(bar, 12)
	if pinna:
		swap_ear = UI.button(bar, "换到左耳", _swap_ear)
		swap_ear.tooltip_text = "按正视画面区分左右，同步切换新版和对照的耳部视角"
	UI.detail_button(bar, self)
	UI.button(bar, "复位", _reset)
	UI.button(bar, "保存对比图", _capture)
	# Keep each selector intact. The nine ear views and six materials
	# no longer fit on one line at the minimum window width.
	var toolbar := HFlowContainer.new()
	layout.add_child(toolbar)
	var row := UI.row(toolbar, 2 if taper else 4)
	row.size_flags_horizontal = SIZE_EXPAND_FILL
	angles = UI.tabs(row, names if mentum or pinna else names.slice(0, LIP), _preset)
	if contour:
		hide_ears = UI.contour_tabs(toolbar, row, angles, EAR.OBLIQUE, _visibility_changed)
	materials = UI.tabs(UI.row(toolbar, 4), MODES + ["带发"] if pinna else MODES, _mode)
	if pinna:
		materials[5].tooltip_text = "使用装配头发和实时材质；切回「材质」隐藏头发"
	materials[0].tooltip_text = "按几何表面统一计算白模光照，不修改源文件"
	materials[4].tooltip_text = "使用 GLB 原始法线查看分缝和自定义明暗"
	grid.columns = 2
	grid.size_flags_vertical = SIZE_EXPAND_FILL
	grid.add_theme_constant_override("h_separation", 11)
	grid.add_theme_constant_override("v_separation", 11)
	layout.add_child(grid)
	for i in 4:
		cards.append(UI.comparison(grid, i, PANE, _gesture, taper))
		cards[i].panes[0].resized.connect(_aim)
	var controls := UI.row(layout, 8)
	blink = UI.slider(controls, "闭眼")
	UI.button(controls, "睁眼", func(): blink.value = 0)
	UI.button(controls, "半闭", func(): blink.value = 50)
	UI.button(controls, "全闭", func(): blink.value = 100)
	UI.spacer(controls, 12)
	mouth = UI.slider(controls, "张嘴")
	UI.spacer(controls, 12)
	light = UI.slider(controls, "灯位", true)
	sweep = UI.button(controls, "扫光", func(): sweep_angle = light.value)
	sweep.toggle_mode = true
	mark = UI.button(controls, "标出改动", _refresh)
	mark.toggle_mode = true
	mark.tooltip_text = "在新版上标出与上一版的实际位移，颜色越红位移越大"
	if remeshed:
		mark.text = "标出范围"
		mark.tooltip_text = "黄色标示新版重排和轮廓调整的范围，非逐点位移"
	for slider in [blink, mouth, light]:
		slider.value_changed.connect(_pose)
	var status := UI.row(layout)
	hint = UI.label(status, "", UI.MUTED, 14)
	UI.spacer(status)
	note = UI.label(status, "", UI.MUTED, 14)


func _swap_ear() -> void:
	ear.sign_x *= -1
	swap_ear.text = "换到左耳" if ear.sign_x > 0 else "换到右耳"
	if view and view < EAR.OBLIQUE:
		_preset(EAR.OBLIQUE)
		return
	rotation_xy.x *= -1
	pan.x *= -1
	_refresh()


func _angle(slot: int) -> Vector2:
	return ear.angle(slot) if pinna and slot >= EAR.OBLIQUE else ANGLES[slot]


func _preset(index: int) -> void:
	holding = false
	view = index
	rotation_xy = _angle(index)
	pan = Vector2.ZERO
	zoom = 1.0
	if pinna and view >= EAR.OBLIQUE:
		zoom = ear.zoom(view)
	elif view == 8:
		pan = Vector2(0.10, -0.126)
		zoom = 6.0
	elif view == 9:
		pan = Vector2(0.105, -0.254)
		zoom = 3.25
	elif view == 11:
		pan = Vector2(0.0, 0.165)
		zoom = 1.28
	elif view == 12:
		pan = Vector2(-0.063, -0.124)
		zoom = 1.38
	elif FRAMING.has(view):
		var focus: Vector3 = FRAMING[view]
		pan = Vector2(focus.x, focus.y)
		zoom = focus.z
	_refresh()


func _detail() -> void:
	other = 1
	mode = 3 if remeshed and not mentum else 1
	mark.set_pressed_no_signal(not remeshed)
	mouth.value = 0
	blink.value = 0 if remeshed else 100
	if contour:
		hide_ears.set_pressed_no_signal(false)
		mode = 2
		_preset(EAR.REVEAL)
	elif taper:
		mode = 0
		_preset(EAR.TAPER)
	elif caps:
		mode = 1
		_preset(EAR.SIDE)
	elif pinna:
		mode = 0
		_preset(EAR.RETURN if lobe else EAR.OBLIQUE)
	else:
		_preset(LIP if mentum else (10 if remeshed else 8))


func _reset() -> void:
	other = 2 if meshes[2] else 1
	mode = 0 if contour or (pinna and not caps) else 1
	if contour:
		hide_ears.set_pressed_no_signal(false)
	if pinna:
		ear.sign_x = 1
		swap_ear.text = "换到左耳"
	sweep.set_pressed_no_signal(false)
	mark.set_pressed_no_signal(false)
	blink.value = 0
	mouth.value = 0
	light.value = 32
	_preset(0)


func _change_source(index: int) -> void:
	holding = false
	other = 2 - index
	_refresh()


func _mode(index: int) -> void:
	mode = index
	if contour and mode in [3, 5]:
		hide_ears.set_pressed_no_signal(false)
	_refresh()


func _visibility_changed() -> void:
	if hide_ears.button_pressed and mode in [3, 5]:
		mode = 0
	_refresh()


func _refresh() -> void:
	UI.select(angles, view if rotation_xy == _angle(view) else -1)
	UI.select(materials, mode)
	UI.select(sources, 2 - other)
	mark.disabled = mode in [3, 5]
	grid.columns = 2 if not view else 1
	for i in cards.size():
		var card := cards[i]
		card.frame.visible = not view or i == 0
		if not card.frame.visible:
			for pane in card.panes:
				pane.release_render()
			continue
		card.left.text = "A   /   Beaver   " + entries[0].tag
		if holding:
			card.left.text = "原位对照   /   " + entries[1].tag
		card.right.text = (
			"B   /   银狼   ·   静态参考" if other == 2 else "B   /   Beaver   " + entries[1].tag
		)
		for side in 2:
			var pane = card.panes[side]
			pane.surface_material.set_shader_parameter(
				"hide_ears", contour and hide_ears.button_pressed
			)
			pane.mouse_default_cursor_shape = CURSOR_DRAG if view else CURSOR_POINTING_HAND
			var index := other if side or holding else 0
			if not pane.show_face(
				index, meshes[index], entries[index], mode, mark.button_pressed, pinna
			):
				notice("材质或 SDF 加载失败，已切回白模")
				_mode(0)
				return
	hint.text = "点击任一画面放大   /   同脸高 · 正交相机 · 同步灯光"
	if pinna:
		hint.text = "点击放大   /   同脸高 · 鼻尖对齐 · 近耳特写"
	if contour:
		hint.text = "点击放大   /   H 隐藏双耳   /   同脸高 · 鼻尖对齐"
	if view:
		hint.text = "左键旋转   /   右键平移   /   滚轮缩放   /   双击回总览"
		if other == 1:
			hint.text += "   /   按住空格原位看旧版"
	_aim()
	_pose(0.0)


func _pose(_value: float) -> void:
	for card in cards:
		if card.frame.visible:
			for pane in card.panes:
				pane.pose(blink.value * 0.01, mouth.value * 0.01, light.value)
	_caption()


func _caption() -> void:
	if Time.get_ticks_msec() < message_until:
		return
	var text := "银狼仅作静态白模参考" if other == 2 else "两版表情同步"
	if mode == 1:
		text = "Beaver %d 个来源格" % entries[0].quads
		if other == 2:
			text += "   /   银狼 %d 个推断格，未配对处留空" % entries[2].quads
		elif pinna:
			if entries[1].ear_edges == "quads":
				text += "   /   双耳按各自来源格显示"
			else:
				text += "   /   上版耳区显示实际三角面"
		elif remeshed:
			text += "   /   上一版 %d 个来源格 · 拓扑不同" % entries[1].quads
		else:
			text += "   /   两版共用相同拓扑"
	elif mode == 2:
		text = "实际导出三角网 · 包含切分线"
	elif mode == 3:
		text = "Beaver · 实时 NPR + SDF    /    " + text
	elif mode == 4:
		text = "原始导出法线 · 含自定义明暗及分缝"
	elif mode == 5:
		text = "Beaver · 原装头发 + 实时材质   /   " + text
	else:
		text = "白模 · 按几何计算光照   /   " + text
	if mark.button_pressed and not mark.disabled:
		if contour:
			text = "黄色 · 脸廓与双耳调整范围（%d 点）   /   非逐点位移" % moved
		elif pinna:
			text = "黄色 · 新版双耳调整范围（%d 点）   /   非逐点位移" % moved
		elif remeshed:
			text = "黄色 · 新版重排及轮廓调整范围（%d 点）   /   非逐点位移" % moved
		else:
			text = "左侧由黄到红 · %d 点   /   相对上一版最大位移 %.3f mm" % [moved, peaks[int(blink.value)]]
	if holding:
		text = "松开空格恢复新版"
	if not meshes[2]:
		text = "银狼文件缺失或有变更，右侧改用上一版"
	if contour and hide_ears.button_pressed:
		text = "已隐藏双耳   /   " + text
	note.text = text


func _aim() -> void:
	for i in cards.size():
		var card := cards[i]
		if not card.frame.visible:
			continue
		var place: int = view if view else overview[i]
		var degrees: Vector2 = rotation_xy if view else _angle(place)
		var title: String = names[place] if degrees == _angle(place) else "自由视角"
		if pinna and place >= EAR.OBLIQUE:
			title += " · " + ("右" if ear.sign_x > 0 else "左")
		card.angle.text = title
		if view:
			card.angle.text += (
				"   ·   %d° / %d°   ·   %.1f×" % [roundi(degrees.x), roundi(degrees.y), zoom]
			)
		var extent: Vector2 = card.panes[0].size
		var span := 1.12 * maxf(1, extent.y / maxf(extent.x, 1))
		var center := pan
		var scale_factor := zoom
		var far_plane := 50.0
		if pinna and place >= EAR.OBLIQUE:
			var focus := ear.center(place, degrees)
			center += Vector2(focus.x, focus.y)
			if not view:
				scale_factor = ear.zoom(place)
			# Do not show the other ear through the open rear of the face
			# during a profile close-up. Whole-face presets remain unclipped.
			far_plane = 3.24 - focus.z
		elif not view and FRAMING.has(place):
			var focus: Vector3 = FRAMING[place]
			center = Vector2(focus.x, focus.y)
			scale_factor = focus.z * 0.85
		for pane in card.panes:
			pane.aim(degrees, center, span / scale_factor, far_plane)


func _input(event: InputEvent) -> void:
	if (
		contour
		and event is InputEventKey
		and event.keycode == KEY_H
		and event.pressed
		and not event.echo
	):
		hide_ears.set_pressed_no_signal(not hide_ears.button_pressed)
		_visibility_changed()
		get_viewport().set_input_as_handled()
	if event is InputEventKey and event.keycode == KEY_SPACE and not event.echo:
		if view and other == 1:
			_hold(event.pressed)
			get_viewport().set_input_as_handled()


func _hold(on: bool) -> void:
	if holding != on:
		holding = on
		_refresh()


func _gesture(event: InputEvent, i: int, pane: Control) -> void:
	if event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_LEFT:
			if not view:
				_preset(overview[i])
			elif event.double_click:
				_preset(0)
		elif view and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
			var factor := 1.14 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / 1.14
			var next := clampf(zoom * factor, 0.55, 18)
			var offset: Vector2 = (event.position - pane.size / 2) * Vector2(1, -1)
			pan += offset * pane.camera.size * (1.0 - zoom / next) / pane.size.y
			zoom = next
			_aim()
	elif event is InputEventMouseMotion and view:
		if event.button_mask & MOUSE_BUTTON_MASK_LEFT:
			rotation_xy.x = wrapf(rotation_xy.x + event.relative.x * 0.36, -180, 180)
			rotation_xy.y = clampf(rotation_xy.y + event.relative.y * 0.36, -90, 90)
			UI.select(angles, -1)
		elif event.button_mask & (MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE):
			pan += event.relative * Vector2(-1, 1) * pane.camera.size / pane.size.y
		else:
			return
		_aim()


func _process(delta: float) -> void:
	if sweep and sweep.button_pressed:
		sweep_angle += speed * 44.0 * delta
		if absf(sweep_angle) >= 150:
			speed *= -1
			sweep_angle = clampf(sweep_angle, -150, 150)
		light.value = sweep_angle
	if note and message_until > 0 and Time.get_ticks_msec() >= message_until:
		message_until = 0
		_caption()


func notice(text: String) -> void:
	note.text = text
	message_until = Time.get_ticks_msec() + 4000


func _capture() -> void:
	await RenderingServer.frame_post_draw
	var folder := ProjectSettings.globalize_path("res://../审核截图").simplify_path()
	var stamp := Time.get_datetime_string_from_system().replace(":", "-")
	var file := folder.path_join("%s-%d.png" % [stamp, Time.get_ticks_msec()])
	if (
		DirAccess.make_dir_recursive_absolute(folder) != OK
		or FileAccess.file_exists(file)
		or get_viewport().get_texture().get_image().save_png(file) != OK
	):
		notice("保存失败，请检查审核截图目录")
		return
	notice("已保存至「审核截图」  /  " + file.get_file())
