extends RefCounted

const MINT := Color("#73ebcc")
const MUTED := Color("#9bafc5")
const AMBER := Color("#ffc18c")
const LIGHT := Color("#e8f0f9")
const FILL := Control.SIZE_EXPAND_FILL


static func box(color: Color, radius: int, x := 0, y := 0) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = color
	style.set_corner_radius_all(radius)
	style.content_margin_left = x
	style.content_margin_right = x
	style.content_margin_top = y
	style.content_margin_bottom = y
	return style


static func apply(owner: Control) -> void:
	var theme := Theme.new()
	var font := SystemFont.new()
	font.font_names = PackedStringArray(["Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei"])
	theme.default_font = font
	theme.default_font_size = 16
	for key in ["normal", "hover", "pressed", "hover_pressed", "disabled"]:
		var active: bool = key in ["pressed", "hover_pressed"]
		var bg := Color("#233246") if key == "hover" else Color("#182333")
		var fg := LIGHT if key != "disabled" else MUTED.darkened(0.35)
		theme.set_stylebox(key, "Button", box(Color("#214a48") if active else bg, 7, 7, 7))
		var field: String = "font_color" if key == "normal" else "font_" + key + "_color"
		theme.set_color(field, "Button", MINT if active else fg)
	theme.set_stylebox("focus", "Button", StyleBoxEmpty.new())
	var rail := box(Color("#344459"), 2)
	rail.content_margin_top = 4
	theme.set_stylebox("slider", "HSlider", rail)
	theme.set_stylebox("grabber_area", "HSlider", box(MINT.darkened(0.2), 2))
	theme.set_stylebox("grabber_area_highlight", "HSlider", box(MINT, 2))
	owner.theme = theme


static func row(parent: Control, gap := 6) -> HBoxContainer:
	var host := HBoxContainer.new()
	host.add_theme_constant_override("separation", gap)
	parent.add_child(host)
	return host


static func spacer(parent: Control, width := 0) -> void:
	var gap := Control.new()
	if width == 0:
		gap.size_flags_horizontal = FILL
	gap.custom_minimum_size.x = width
	parent.add_child(gap)


static func label(parent: Control, text: String, color := LIGHT, size := 16) -> Label:
	var item := Label.new()
	item.text = text
	item.add_theme_color_override("font_color", color)
	item.add_theme_font_size_override("font_size", size)
	item.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(item)
	return item


static func button(parent: Control, text: String, action: Callable) -> Button:
	var item := Button.new()
	item.text = text
	item.focus_mode = Control.FOCUS_NONE
	item.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	item.pressed.connect(action)
	parent.add_child(item)
	return item


static func detail_button(parent: Control, app: Control) -> void:
	var detail := button(parent, "本轮特写", app._detail)
	detail.add_theme_color_override("font_color", AMBER)
	if app.contour:
		detail.tooltip_text = "按截图角度比较两版耳后接缝；按住空格原位查看旧版"
	elif app.taper:
		detail.tooltip_text = "正侧白模对比下半耳；切到四边面查看纵横面带，按住空格原位看上一版"
	elif app.caps:
		detail.tooltip_text = "同机位对比两版耳侧布线；点「上耳根」「下耳根」放大，按住空格原位查看旧版"
	elif app.lobe:
		detail.tooltip_text = "左右同机位比较 135° 耳垂下沿，按住空格原位切换到上一版"
	elif app.pinna:
		detail.tooltip_text = "对比两版耳廓；用「俯耳」「仰耳」看厚度，「后耳根」看耳背下端"
	elif app.mentum:
		detail.tooltip_text = "同步比较下唇到下巴的面带；点「颏底」看同一组纵列如何转到底面"
	elif app.remeshed:
		detail.tooltip_text = "按截图的斜仰角比较眉骨和上额轮廓，再切到眉上或侧颊看面带"
	else:
		detail.tooltip_text = "切到上一版，放大鼻侧，比较全闭姿态与本轮改动范围"


static func contour_tabs(
	toolbar: Control, first: Control, views: Array[Button], start: int, toggle: Callable
) -> Button:
	# Wrap at a group boundary without changing preset indices or mutual exclusion.
	var ear_views := row(toolbar, 2)
	for i in range(start, views.size() - 1):
		views[i].reparent(ear_views)
	first.move_child(views[-1], 2)
	views[-1].tooltip_text = "后斜 123° / -9° · 1.8×，比较耳垂与侧脸的前后关系"
	var hide_ears := button(first, "隐藏双耳", toggle)
	hide_ears.toggle_mode = true
	hide_ears.tooltip_text = "H  ·  两边只隐藏耳朵，保留真实脸廓。实时材质下自动切回白模。"
	first.move_child(hide_ears, 2)
	return hide_ears


static func tabs(parent: Control, names: Array, action: Callable) -> Array[Button]:
	var group := ButtonGroup.new()
	var controls: Array[Button] = []
	for i in names.size():
		var tab := button(parent, names[i], action.bind(i))
		tab.toggle_mode = true
		tab.button_group = group
		controls.append(tab)
	controls[0].set_pressed_no_signal(true)
	return controls


static func select(controls: Array[Button], index: int) -> void:
	for i in controls.size():
		controls[i].set_pressed_no_signal(i == index)


static func slider(parent: Control, title: String, degrees := false) -> HSlider:
	label(parent, title, MUTED)
	var track := HSlider.new()
	if degrees:
		track.min_value = -150
		track.max_value = 150
		track.value = 32
	track.size_flags_horizontal = FILL
	track.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	track.custom_minimum_size = Vector2(90, 24)
	track.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	parent.add_child(track)
	var value := label(parent, "32°" if degrees else "0%")
	value.custom_minimum_size.x = 53
	value.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	track.value_changed.connect(func(v): value.text = str(int(v)) + ("°" if degrees else "%"))
	return track


static func comparison(
	parent: GridContainer, i: int, pane_script: Script, gesture: Callable, paired_pixels := false
) -> Dictionary:
	var frame := PanelContainer.new()
	frame.size_flags_horizontal = FILL
	frame.size_flags_vertical = FILL
	var style := box(Color("#192433"), 11, 1, 1)
	style.border_color = Color("#2a394b")
	style.set_border_width_all(1)
	frame.add_theme_stylebox_override("panel", style)
	parent.add_child(frame)
	var stack := VBoxContainer.new()
	stack.add_theme_constant_override("separation", 0)
	frame.add_child(stack)
	var header := row(stack, 0)
	header.custom_minimum_size.y = 36
	spacer(header, 15)
	var left := label(header, "", MINT, 15)
	left.size_flags_horizontal = FILL
	var angle := label(header, "", LIGHT, 16)
	angle.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	var right := label(header, "", AMBER, 15)
	right.size_flags_horizontal = FILL
	right.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	spacer(header, 15)
	var panes := row(stack, 0)
	panes.size_flags_vertical = FILL
	if paired_pixels:
		# Spend only the odd spare pixel on spacing. A permanent 1 px
		# divider offsets the two projections by half a pixel at even widths.
		panes.resized.connect(
			func(): panes.add_theme_constant_override("separation", int(panes.size.x) % 2)
		)
	var cameras := []
	for side in 2:
		if side == 1 and not paired_pixels:
			var divider := ColorRect.new()
			divider.color = Color("#354253")
			divider.custom_minimum_size.x = 1
			panes.add_child(divider)
		var stage := Control.new()
		stage.size_flags_horizontal = FILL
		panes.add_child(stage)
		var grad := GradientTexture2D.new()
		grad.gradient = Gradient.new()
		grad.gradient.colors = PackedColorArray([Color("#354559"), Color("#192433")])
		grad.fill = GradientTexture2D.FILL_RADIAL
		grad.fill_from = Vector2(0.5, 0.43)
		grad.fill_to = Vector2(1.0, 0.8)
		var backdrop := TextureRect.new()
		backdrop.texture = grad
		backdrop.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		backdrop.mouse_filter = Control.MOUSE_FILTER_IGNORE
		stage.add_child(backdrop)
		backdrop.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		var pane: SubViewportContainer = pane_script.new()
		stage.add_child(pane)
		pane.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		pane.gui_input.connect(gesture.bind(i, pane))
		if paired_pixels and side == 0:
			var rule := ColorRect.new()
			rule.color = Color("#354253")
			rule.mouse_filter = Control.MOUSE_FILTER_IGNORE
			stage.add_child(rule)
			rule.set_anchors_and_offsets_preset(Control.PRESET_RIGHT_WIDE)
			rule.offset_left = -1
		cameras.append(pane)
	return {"frame": frame, "left": left, "right": right, "angle": angle, "panes": cameras}
