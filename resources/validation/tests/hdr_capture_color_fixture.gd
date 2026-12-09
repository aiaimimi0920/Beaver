extends SceneTree

# In a scratch Godot project, copy this fixture and capture.gd to the root.
# Run it with a real graphical driver, --resolution 384x216, and -- hdr or -- sdr.
const Capture = preload("res://capture.gd")
const SIZE := Vector2i(384, 216)
const COLORS: Array[Color] = [
	Color(0.18, 0.42, 0.75), Color(0.03, 0.08, 0.25), Color(0.65, 0.34, 0.10),
]
const POINTS: Array[Vector2i] = [
	Vector2i(60, 54), Vector2i(192, 54), Vector2i(320, 54),
	Vector2i(60, 160), Vector2i(178, 128), Vector2i(318, 163), Vector2i(60, 205),
]


class Owner extends Node:
	func write_record() -> bool:
		return true


func _initialize() -> void:
	call_deferred("verify")


func add_colors(parent: Node) -> void:
	for index in COLORS.size():
		var solid := ColorRect.new()
		solid.position = Vector2(index * 128, 0)
		solid.size = Vector2(128, 108)
		solid.color = COLORS[index]
		parent.add_child(solid)

	var gray := ColorRect.new()
	gray.position = Vector2(0, 108)
	gray.size = Vector2(128, 75)
	gray.color = Color(0.2, 0.2, 0.2, 0.5)
	parent.add_child(gray)

	var pixels := Image.create_empty(16, 8, false, Image.FORMAT_RGB8)
	pixels.fill_rect(Rect2i(0, 0, 8, 8), Color8(70, 119, 153))
	pixels.fill_rect(Rect2i(8, 0, 8, 8), Color8(222, 53, 138))
	var texture := TextureRect.new()
	texture.position = Vector2(128, 108)
	texture.size = Vector2(256, 108)
	texture.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	texture.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	texture.texture = ImageTexture.create_from_image(pixels)
	parent.add_child(texture)


func channels_match(left: Color, right: Color, tolerance: int) -> bool:
	return (
		absi(left.r8 - right.r8) <= tolerance
		and absi(left.g8 - right.g8) <= tolerance
		and absi(left.b8 - right.b8) <= tolerance
		and absi(left.a8 - right.a8) <= 1
	)


func fail(reason: String) -> void:
	printerr("hdr_capture_color_fixture: ", reason)
	quit(1)


func verify() -> void:
	if DisplayServer.get_name() == "headless" or not RenderingServer.has_method(
		&"get_current_rendering_method"
	):
		fail("requires a graphics-backed Godot with the renderer probe")
		return
	var renderer: String = RenderingServer.call(&"get_current_rendering_method")
	var args := OS.get_cmdline_user_args()
	if renderer not in ["gl_compatibility", "mobile"] or args.size() != 1 or args[0] not in [
		"hdr", "sdr"
	]:
		fail("use the Compatibility or Mobile renderer and pass hdr or sdr")
		return

	var owner_node := Owner.new()
	root.add_child(owner_node)
	add_colors(owner_node)
	var hdr := args[0] == "hdr"
	root.use_hdr_2d = hdr
	root.transparent_bg = true
	for frame in range(3):
		await process_frame
	await RenderingServer.frame_post_draw
	var raw := root.get_texture().get_image()
	if root.size != SIZE or raw == null or raw.is_empty() or raw.get_size() != SIZE:
		fail("expected a real 384×216 renderer image")
		return

	var record := {"evidence": []}
	var capture := Capture.new(owner_node, {
		"output": ProjectSettings.globalize_path("res://"),
		"config": {"fps": 30, "width": SIZE.x, "height": SIZE.y},
		"video": true,
		"references": [],
	}, record)
	for i in range(3):
		var problem := await capture.capture({"id": "palette"}, "sample-" + str(i))
		if not problem.is_empty():
			fail(problem)
			return
	var cached := not capture.sample_png.png.is_empty()
	capture.spec.video = false
	var failure := await capture.capture({"id": "palette"}, "capture")
	if not failure.is_empty():
		fail(failure)
		return
	var png := FileAccess.get_file_as_bytes("res://frame-00003.png")
	if not cached or png.is_empty() or record.evidence.size() != 4:
		fail("repeated PNG cache or capture is missing")
		return
	for i in range(3):
		if png != FileAccess.get_file_as_bytes("res://frame-%05d.png" % i):
			fail("cached and uncached captures differ")
			return
	if record.presentation != {"window": [384, 216], "viewport": [384, 216], "content": [0, 0, 384, 216]}:
		fail("presentation changed")
		return

	var captured := Image.new()
	if captured.load_png_from_buffer(png) != OK:
		fail("invalid PNG")
		return
	var expected := raw.duplicate() as Image
	expected.convert(Image.FORMAT_RGBA8)
	if renderer == "mobile" and hdr:
		# This branch still receives a linear HDR buffer in the Mobile renderer.
		expected.linear_to_srgb()
	for point in POINTS:
		if not channels_match(captured.get_pixelv(point), expected.get_pixelv(point), 1):
			fail("capture differs from the renderer color at " + str(point))
			return
	# Independently check two authored swatches so a duplicated transform can't
	# satisfy the test by applying the same incorrect assumption twice.
	if (
		not channels_match(captured.get_pixelv(POINTS[0]), COLORS[0], 6)
		or not channels_match(captured.get_pixelv(POINTS[4]), Color8(70, 119, 153), 6)
	):
		fail("capture distorted authored colors")
		return
	var gray := captured.get_pixelv(POINTS[3])
	if gray.r8 != gray.g8 or gray.g8 != gray.b8 or gray.a8 < 126 or gray.a8 > 129:
		fail("gray translucency changed")
		return
	if captured.get_pixelv(POINTS[-1]).a8 != 0:
		fail("transparent background became opaque")
		return
	print("hdr_capture_color_fixture_ok:", renderer, " ", args[0], " 7 pixels, cache parity")
	quit()
