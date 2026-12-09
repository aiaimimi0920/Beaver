extends SceneTree

# Copy actual capture.gd and this fixture into a fresh temporary project.
# Run --headless --path <temporary> --script res://capture_layout_fixture.gd.
const Capture = preload("res://capture.gd")


func _initialize() -> void:
	call_deferred("verify")


func content() -> Rect2i:
	return Capture.window_content(root, Vector2i(root.get_texture().get_size()))


func verify() -> void:
	var setups: Array[Array] = [
		[Vector2i(960, 720), Vector2i(1280, 720), Rect2i(0, 90, 960, 540)],
		[Vector2i(960, 540), Vector2i(640, 480), Rect2i(120, 0, 720, 540)],
		[Vector2i(1280, 720), Vector2i(1280, 720), Rect2i(0, 0, 1280, 720)],
		[Vector2i(961, 721), Vector2i(1280, 720), Rect2i(0, 91, 961, 540)],
	]
	var transforms: Array[Transform2D] = [
		Transform2D.IDENTITY,
		Transform2D(0.0, Vector2(123.2, -76.9)),
		Transform2D(0.0, Vector2(0.97, 0.97), 0.0, Vector2(96.1, 109.7)),
		Transform2D(0.2, Vector2(0.75, 1.25), 0.0, Vector2(96.1, 109.7)),
		Transform2D(0.07, Vector2(1.25, 1.0), 0.01, Vector2(4096.0, 1342.77)),
		Transform2D(0.43, Vector2(1.1, 0.78), 0.0, Vector2(-30.0, 147.2)),
		Transform2D(0.0, Vector2(1.13, 0.93), 0.0, Vector2(2222.0, 3333.0)),
	]
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	var seen := 0
	var failed := false
	for mode in [Window.CONTENT_SCALE_MODE_VIEWPORT, Window.CONTENT_SCALE_MODE_CANVAS_ITEMS]:
		root.content_scale_mode = mode
		for setup in setups:
			root.global_canvas_transform = Transform2D.IDENTITY
			root.content_scale_size = setup[1]
			root.size = setup[0]
			await process_frame
			var baseline_texture := root.get_texture().get_size()
			# Headless canvas-items reports texture sizes differently. Test its
			# actual identity baseline for invariance, not framebuffer equality.
			var expected: Rect2i = setup[2] if mode == Window.CONTENT_SCALE_MODE_VIEWPORT else content()
			for view in transforms:
				root.global_canvas_transform = view
				await process_frame
				seen += 1
				if content() != expected or baseline_texture != root.get_texture().get_size():
					failed = true
					printerr("Layout shifted without changing the window: ", mode, ", ", setup[0], ", ", content())
	root.global_canvas_transform = Transform2D.IDENTITY
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	root.size = Vector2i(960, 720)
	root.content_scale_size = Vector2i(1280, 720)
	await process_frame
	var original := content()
	root.content_scale_size = Vector2i(1280, 722)
	await process_frame
	var changed := content()
	if original != Rect2i(0, 90, 960, 540) or changed != Rect2i(0, 90, 960, 541):
		failed = true
		printerr("A real one-pixel change was not preserved: ", original, " -> ", changed)
	if Capture.presentation_pixel(539.8) != 539 or Capture.presentation_pixel(89.995) != 89:
		failed = true
		printerr("An ordinary fraction was rounded instead of truncated")
	if not failed:
		print("capture_layout_fixture_ok: ", seen, " layouts and real one-pixel change")
	quit(1 if failed else 0)
