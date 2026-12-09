extends SceneTree

# Copy this script and the actual capture.gd to a temporary Godot project.
# Run --headless --path <temporary> --script res://capture_composition_fixture.gd.
# An optional user argument -- --bench measures CPU composition and PNG encoding.
const Capture = preload("res://capture.gd")


func prepare(image: Image, content: Rect2i, hdr: bool) -> void:
	image.convert(Image.FORMAT_RGBA8)
	if hdr:
		image.linear_to_srgb()
	if image.get_size() != content.size:
		image.resize(content.size.x, content.size.y, Image.INTERPOLATE_BILINEAR)


func original_composition(image: Image, content: Rect2i, window_size: Vector2i) -> Image:
	var output := Image.create(window_size.x, window_size.y, false, Image.FORMAT_RGBA8)
	output.fill(Color.BLACK)
	output.blit_rect(image, Rect2i(Vector2i.ZERO, image.get_size()), content.position)
	return output


func source_image(size: Vector2i) -> Image:
	var bytes := PackedByteArray()
	bytes.resize(size.x * size.y * 4)
	for i in range(size.x * size.y):
		bytes[i * 4] = (17 + i * 13) % 256
		bytes[i * 4 + 1] = (41 + i * 7) % 256
		bytes[i * 4 + 2] = (83 + i * 11) % 256
		bytes[i * 4 + 3] = [0, 128, 255][i % 3]
	return Image.create_from_data(size.x, size.y, false, Image.FORMAT_RGBA8, bytes)


func check_case(
	label: String, source: Vector2i, window: Vector2i, content: Rect2i, mip: bool, hdr: bool, reused: bool
) -> bool:
	var original := source_image(source)
	if hdr:
		original.convert(Image.FORMAT_RGBAF)
	if mip:
		original.generate_mipmaps()
	var left: Image = original.duplicate()
	var right: Image = original.duplicate()
	prepare(left, content, hdr)
	prepare(right, content, hdr)
	var baseline := original_composition(left, content, window)
	var candidate := Capture.compose_window(right, content, window)
	var before_pixels := baseline.get_data()
	var after_pixels := candidate.get_data()
	var before_png := baseline.save_png_to_buffer()
	var after_png := candidate.save_png_to_buffer()
	var decoded := Image.new()
	if (
		(candidate == right) != reused
		or baseline.get_size() != candidate.get_size()
		or before_pixels != after_pixels
		or before_png.is_empty()
		or before_png != after_png
		or decoded.load_png_from_buffer(after_png) != OK
		or decoded.get_data() != before_pixels
	):
		printerr("Capture pixel or PNG parity failed: ", label)
		return false
	if label == "alpha_identity":
		if after_pixels.slice(0, 8) != PackedByteArray([17, 41, 83, 0, 30, 48, 94, 128]):
			printerr("Capture lost RGB under zero or partial alpha")
			return false
		if not files_match(baseline, candidate):
			printerr("Capture save_png byte parity failed")
			return false
	print(JSON.stringify({"case": label, "reused_image": reused, "png_bytes": before_png.size()}))
	return true


func files_match(baseline: Image, candidate: Image) -> bool:
	var old_path := "res://beaver-fixture-before.png"
	var new_path := "res://beaver-fixture-after.png"
	if FileAccess.file_exists(old_path) or FileAccess.file_exists(new_path):
		return false
	if baseline.save_png(old_path) != OK or candidate.save_png(new_path) != OK:
		return false
	var before := FileAccess.get_file_as_bytes(old_path)
	return not before.is_empty() and before == FileAccess.get_file_as_bytes(new_path)


func median(values: Array[int]) -> int:
	values.sort()
	@warning_ignore("integer_division")
	var middle := values.size() / 2
	return int((values[middle - 1] + values[middle]) / 2.0)


func benchmark(size: Vector2i, reps: int, encode: bool) -> void:
	var original := Image.create(size.x, size.y, false, Image.FORMAT_RGBA8)
	original.fill(Color(0.32, 0.17, 0.79, 0.5))
	var content := Rect2i(Vector2i.ZERO, size)
	var old_times: Array[int] = []
	var new_times: Array[int] = []
	for i in range(reps + 2):
		for variant in ([0, 1] if i % 2 == 0 else [1, 0]):
			var start := Time.get_ticks_usec()
			var output := (
				original_composition(original, content, size) if variant == 0
				else Capture.compose_window(original, content, size)
			)
			if encode:
				output.save_png_to_buffer()
			var elapsed := Time.get_ticks_usec() - start
			if i >= 2:
				if variant == 0:
					old_times.append(elapsed)
				else:
					new_times.append(elapsed)
	print(JSON.stringify({
		"size": [size.x, size.y], "composition_plus_png": encode,
		"destination_bytes_avoided": size.x * size.y * 4,
		"before_median_us": median(old_times), "after_median_us": median(new_times), "samples": reps,
	}))


func _initialize() -> void:
	var w := Vector2i(35, 27)
	var full := Rect2i(Vector2i.ZERO, w)
	var cases := [
		["alpha_identity", w, w, full, false, false, true],
		["resize_up_full", Vector2i(13, 9), w, full, false, false, true],
		["resize_down_full", Vector2i(71, 45), w, full, false, false, true],
		["resize_hdr_full", Vector2i(13, 9), w, full, false, true, true],
		["top_bottom_bars", Vector2i(13, 9), w, Rect2i(0, 5, 35, 17), false, false, false],
		["left_right_bars", Vector2i(13, 9), w, Rect2i(8, 0, 19, 27), false, false, false],
		["negative_offset_crop", Vector2i(40, 30), w, Rect2i(-3, -2, 40, 30), false, false, false],
		["shifted_same_extent", w, w, Rect2i(2, 3, 35, 27), false, false, false],
		["mipmaps", Vector2i(16, 16), Vector2i(16, 16), Rect2i(0, 0, 16, 16), true, false, false],
	]
	for item in cases:
		if not check_case(item[0], item[1], item[2], item[3], item[4], item[5], item[6]):
			quit(1)
			return
	if "--bench" in OS.get_cmdline_user_args():
		benchmark(Vector2i(1920, 1080), 20, false)
		benchmark(Vector2i(3840, 2160), 10, false)
		benchmark(Vector2i(1920, 1080), 10, true)
	quit(0)
