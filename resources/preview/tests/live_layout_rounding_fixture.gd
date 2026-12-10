extends SceneTree

# Fresh graphical project: exact preview driver and its dependencies under
# beaver_live_preview/, saved validation capture.gd alongside this script.
# Run with --rendering-method gl_compatibility --script res://live_layout_rounding_fixture.gd.

const Saved = preload("res://capture.gd")
const Live = preload("res://beaver_live_preview/driver.gd")

class FixtureLive extends Live:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass

class Marker extends Node2D:
	func _draw() -> void:
		draw_rect(Rect2(24, 24, 110, 55), Color.LIME_GREEN)
		draw_rect(Rect2(29, 91, 75, 34), Color.DEEP_PINK)

func _initialize() -> void:
	call_deferred("verify")

func verify() -> void:
	var live := FixtureLive.new()
	root.add_child(live)
	root.add_child(Marker.new())
	var setups: Array[Array] = [
		[Vector2i(960, 720), Vector2i(1280, 720)],
		[Vector2i(960, 540), Vector2i(640, 480)],
		[Vector2i(1280, 720), Vector2i(1280, 720)],
		[Vector2i(961, 721), Vector2i(1280, 720)],
	]
	var views := [
		Transform2D.IDENTITY,
		Transform2D(0.0, Vector2(123.2, -76.9)),
		Transform2D(0.0, Vector2(0.97, 0.97), 0.0, Vector2(96.1, 109.7)),
		Transform2D(0.2, Vector2(0.75, 1.25), 0.0, Vector2(96.1, 109.7)),
		Transform2D(0.07, Vector2(1.25, 1.0), 0.01, Vector2(4096.0, 1342.77)),
		Transform2D(0.43, Vector2(1.1, 0.78), 0.0, Vector2(-30.0, 147.2)),
		Transform2D(0.0, Vector2(1.13, 0.93), 0.0, Vector2(2222.0, 3333.0)),
	]
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	root.transparent_bg = false
	RenderingServer.set_default_clear_color(Color8(36, 74, 130))
	var same := 0
	var differs := 0
	var seen := 0
	for mode in [Window.CONTENT_SCALE_MODE_VIEWPORT, Window.CONTENT_SCALE_MODE_CANVAS_ITEMS]:
		root.content_scale_mode = mode
		for setup in setups:
			root.global_canvas_transform = Transform2D.IDENTITY
			root.content_scale_size = setup[1]
			root.size = setup[0]
			await process_frame
			await RenderingServer.frame_post_draw
			for index in views.size():
				root.global_canvas_transform = views[index]
				await process_frame
				await RenderingServer.frame_post_draw
				var source := root.get_texture().get_image()
				if source == null or source.is_empty():
					print("no GPU frame")
					quit(2)
					return
				var saved_rect := Saved.window_content(root, source.get_size())
				var live_rect := live.presentation(root, source.get_size())
				seen += 1
				if not live_rect.has_area() or not saved_rect.has_area():
					print("invalid rectangle in ordinary fixture: ", live_rect, " vs ", saved_rect)
					quit(2)
					return
				var reference := source.duplicate()
				reference.convert(Image.FORMAT_RGBA8)
				if reference.get_size() != saved_rect.size:
					reference.resize(saved_rect.size.x, saved_rect.size.y, Image.INTERPOLATE_BILINEAR)
				reference = Saved.compose_window(reference, saved_rect, root.size)
				var observed := live.present(source.duplicate(), live_rect, root)
				observed.convert(Image.FORMAT_RGBA8)
				if observed.get_data() == reference.get_data() and live_rect == saved_rect:
					same += 1
				else:
					differs += 1
					print("live_layout_mismatch: mode=", mode, " output=", setup[0], " design=", setup[1], " view=", index, " old live=", live_rect, " saved=", saved_rect)
					if differs == 1:
						observed.save_png("user://old-live-mismatch.png")
						reference.save_png("user://saved-reference.png")
	print("live_exact_layout_receipt: total=", seen, " identical=", same, " different=", differs)
	root.global_canvas_transform = Transform2D.IDENTITY
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	root.content_scale_size = Vector2i(1280, 720)
	root.size = Vector2i(960, 720)
	await process_frame
	await RenderingServer.frame_post_draw
	var normal := live.presentation(root, root.get_texture().get_image().get_size())
	root.content_scale_size = Vector2i(1280, 722)
	await process_frame
	await RenderingServer.frame_post_draw
	var changed := live.presentation(root, root.get_texture().get_image().get_size())
	if normal != Rect2i(0, 90, 960, 540) or changed != Rect2i(0, 90, 960, 541):
		differs += 1
		printerr("real layout change lost: ", normal, " -> ", changed)
	if live.presentation(root, Vector2i(50_000, 50_000)).has_area():
		differs += 1
		printerr("off-window presentation accepted")
	root.global_canvas_transform = Transform2D(0.0, Vector2(1.0, 0.000001), 0.0, Vector2.ZERO)
	if live.presentation(root, Vector2i(960, 541)).has_area():
		differs += 1
		printerr("near-singular canvas presentation accepted")
	if Live.presentation_pixel(89.995) != 89 or Live.presentation_pixel(539.8) != 539:
		differs += 1
		printerr("genuine fraction was rounded")
	if differs == 0:
		print("live_layout_rounding_fixture_ok: ", seen, " real draws, ordinary fractions and strict bounds")
	quit(0 if differs == 0 else 1)
