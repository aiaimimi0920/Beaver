extends SceneTree

# Isolated graphical replay only. Stage driver.gd and capture.gd under beaver_validation_runtime/.
const Driver = preload("res://beaver_validation_runtime/driver.gd")

class FixtureDriver extends Driver:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass


class TargetButton extends Button:
	var clicks := 0
	var presses: Array[Vector2] = []

	func _ready() -> void:
		pressed.connect(func() -> void: clicks += 1)
		gui_input.connect(record_input)

	func record_input(event: InputEvent) -> void:
		if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
			if not event.ctrl_pressed:
				presses.append(Vector2.INF)
			else:
				presses.append(event.position)


func _initialize() -> void:
	call_deferred("verify")

func subviewport(parent: Node, position: Vector2, size: Vector2, shrink: int) -> SubViewport:
	var container := SubViewportContainer.new()
	container.position = position
	container.size = size
	container.stretch = true
	container.stretch_shrink = shrink
	parent.add_child(container)
	var view := SubViewport.new()
	view.disable_3d = true
	view.size = Vector2i(size) / shrink
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	container.add_child(view)
	return view

func button(parent: Node, name: String, position: Vector2, size: Vector2, color: Color) -> TargetButton:
	var control := TargetButton.new()
	control.name = name
	control.position = position
	control.size = size
	var style := StyleBoxFlat.new()
	style.bg_color = color
	for state in [&"normal", &"pressed", &"hover", &"hover_pressed"]:
		control.add_theme_stylebox_override(state, style)
	control.focus_mode = Control.FOCUS_NONE
	parent.add_child(control)
	return control

func scenario(owner: Node2D, case: String) -> Dictionary:
	var shrink := 2 if case == "shrink" else 1
	var view := subviewport(owner, Vector2(130, 53), Vector2(170, 120), shrink)
	if case == "nested":
		view = subviewport(view, Vector2(23, 19), Vector2(130, 80), 2)
	if case == "transformed":
		(view.get_parent() as SubViewportContainer).scale = Vector2(1.125, 1.125)
		view.canvas_transform = Transform2D(Vector2(1.0, 0), Vector2(0, 1.125), Vector2(3.0, 4.0))
	var overlay: TargetButton
	if case == "overlay":
		overlay = button(owner, "Overlay", Vector2(130, 53), Vector2(170, 120), Color.RED)
	if case == "scroll_item":
		var scroll := ScrollContainer.new()
		scroll.position = Vector2(4, 3)
		scroll.size = Vector2(58, 32)
		scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
		owner.name = "ScrollCase"
		view.add_child(scroll)
		var content := Control.new()
		content.custom_minimum_size = Vector2(40, 100)
		content.mouse_filter = Control.MOUSE_FILTER_IGNORE
		scroll.add_child(content)
		var row := button(content, "ScrollItem", Vector2(4, 23), Vector2(38, 50), Color.LIME)
		return {"target":row, "local":Vector2(19, 4.5), "overlay":overlay}
	var clip := Panel.new()
	clip.position = Vector2(4, 3)
	clip.size = Vector2(42, 32)
	clip.clip_contents = true
	clip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	view.add_child(clip)
	var location := Vector2(34, 4)
	var size := Vector2(72, 20)
	var point := Vector2(4, 10)
	if case == "full":
		location.x = 8
		size.x = 24
		point.x = 12
	if case == "outside":
		location.x = 45
		point.x = 36
	if case == "ignored" or case == "rotated":
		point.x = 36
	var target := button(clip, "Target", location, size, Color.LIME)
	if case == "ignored":
		target.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if case == "rotated":
		target.rotation = 0.17
	if case == "hidden":
		(view.get_parent() as SubViewportContainer).hide()
	return {"target":target, "local":point, "overlay":overlay, "view":view}

func projected(target: Control, point: Vector2) -> Vector2:
	var canvas := target.get_global_transform_with_canvas() * point
	var screen := target.get_viewport().get_screen_transform() * canvas
	return root.get_screen_transform().affine_inverse() * screen

func verify() -> void:
	root.size = Vector2i(480, 280)
	root.content_scale_size = Vector2i(400, 220)
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	var runner := FixtureDriver.new()
	root.add_child(runner)
	runner.send_replay_key(KEY_CTRL, true)
	await process_frame
	var failures := 0
	for test in ["partial", "shrink", "nested", "transformed", "scroll_item", "overlay", "full", "outside", "ignored", "rotated", "hidden", "reparent"]:
		var owner := Node2D.new()
		root.add_child(owner)
		var case := scenario(owner, test)
		var target: TargetButton = case.target
		var overlay: TargetButton = case.overlay
		for frames in 5:
			await process_frame
		await RenderingServer.frame_post_draw
		var expected := str(test) not in ["overlay", "outside", "ignored", "rotated", "hidden"]
		var visually_relevant: bool = expected or test == "overlay"
		var point: Vector2 = case.local
		if test == "reparent":
			var destination := subviewport(owner, Vector2(50, 80), Vector2(130, 90), 1)
			target.reparent(destination, false)
			point = Vector2(36, 10)
			for frames in 4:
				await process_frame
			await RenderingServer.frame_post_draw
		var projected_point := projected(target, point)
		if test == "hidden":
			projected_point = target.get_global_transform_with_canvas() * (target.size / 2)
		# The logical VIEWPORT raw texture uses the canvas, not window bars.
		var image := root.get_texture().get_image()
		var sample := Color()
		var pixel := Vector2i(projected_point)
		if Rect2i(Vector2i.ZERO, image.get_size()).has_point(pixel):
			sample = image.get_pixelv(pixel)
		var real_color := sample.r > 0.9 and sample.g < 0.1 if test == "overlay" else sample.g > 0.9 and sample.r < 0.1
		var geometry := runner.click_location(target).is_equal_approx(root.get_final_transform() * projected_point)
		var error := ""
		if test not in ["rotated", "hidden"]:
			error = await runner.execute_step({"kind": "click", "node": str(target.get_path())})
		var events_equal := target.presses.size() == 2 if expected else target.presses.is_empty()
		for delivered in target.presses:
			events_equal = events_equal and is_equal_approx(delivered.x, point.x) and is_equal_approx(delivered.y, point.y)
		var overlay_count := overlay.clicks if is_instance_valid(overlay) else 0
		var overlay_events := overlay.presses.size() == 2 and (not Vector2.INF in overlay.presses) if is_instance_valid(overlay) else true
		var ok: bool = (
			geometry and (not visually_relevant or real_color) and error.is_empty()
			and target.clicks == int(expected) and events_equal
			and overlay_count == int(test == "overlay") and overlay_events
			and (test != "hidden" or not runner.is_embedded_in(target.get_viewport(), root))
		)
		print("embedded_clip_receipt: ", test, " draw=", sample, " px=", projected_point, "/", image.get_size(),
			" expected=", point, " coord=", geometry, " clicks=", target.clicks, " presses=", target.presses,
			" overlay=", overlay_count, " error=", error)
		if not ok:
			failures += 1
			printerr("Embedded clipped replay mismatch: ", test)
		owner.free()
	runner.send_replay_key(KEY_CTRL, false)
	if failures == 0:
		print("embedded_clipped_click_fixture_ok: 12 graphical cases, scroll, transforms, overlay and parity")
	quit(1 if failures else 0)
