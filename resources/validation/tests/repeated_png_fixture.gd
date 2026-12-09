extends SceneTree

# Copy capture.gd into a fresh project's beaver_validation_runtime/ with
# isolated user data; run --headless --script res://repeated_png_fixture.gd.
const Capture = preload("res://beaver_validation_runtime/capture.gd")
const STEP := {"id": "sampled-step"}
const NEXT := {"id": "next-step"}

func _initialize() -> void:
	call_deferred("verify")

func check(ok: bool, message: String) -> bool:
	if not ok:
		printerr(message)
		quit(1)
	return ok

func frame() -> Image:
	var image := Image.create(80, 68, false, Image.FORMAT_RGBA8)
	image.fill(Color8(17, 29, 55, 192))
	image.set_pixel(0, 0, Color8(44, 23, 89, 0))
	return image

func exact_file(path: String, expected: PackedByteArray) -> bool:
	return FileAccess.file_exists(path) and FileAccess.get_file_as_bytes(path) == expected

func verify() -> void:
	var writer := Capture.new(null, {"video": true}, {})
	var expected := frame().save_png_to_buffer()
	if not check(not expected.is_empty(), "expected PNG never produced"):
		return
	var first := frame()
	var independently_captured := frame()
	if not check(
		first.get_instance_id() != independently_captured.get_instance_id()
		and writer.save_frame_png(first, "user://first.png", STEP, "sample-0")
		and writer.sample_png.png.is_empty()
		and writer.save_frame_png(independently_captured, "user://second.png", STEP, "sample-30")
		and not writer.sample_png.png.is_empty()
		and exact_file("user://first.png", expected)
		and exact_file("user://second.png", expected),
		"did not establish exact same-frame cache from independent image inputs"
	):
		return
	# Neither a mutation of the prior Image nor of a saved file can alter a
	# newly written sample or an independently saved earlier pathname.
	first.set_pixel(0, 1, Color.WHITE)
	var old_file := FileAccess.open("user://first.png", FileAccess.WRITE)
	if not check(old_file != null and old_file.store_string("different fixture bytes"), "could not replace isolated first output"):
		return
	old_file.close()
	if not check(
		writer.save_frame_png(frame(), "user://third.png", STEP, "sample-60")
		and exact_file("user://third.png", expected)
		and exact_file("user://second.png", expected),
		"repeat was coupled to old file or Image"
	):
		return
	DirAccess.make_dir_absolute("user://bad-target.png")
	if not check(
		not writer.save_frame_png(frame(), "user://bad-target.png", STEP, "sample-90")
		and writer.sample_png.previous_pixels.is_empty()
		and writer.sample_png.png.is_empty(),
		"cached write falsely succeeded on a directory"
	):
		return
	var changed := frame()
	changed.set_pixel(0, 0, Color8(93, 23, 89, 0))
	var changed_png := changed.save_png_to_buffer()
	if not check(
		changed_png != expected
		and writer.save_frame_png(changed, "user://changed.png", STEP, "sample-90")
		and writer.sample_png.png.is_empty()
		and exact_file("user://changed.png", changed_png),
		"data under zero alpha was treated as equal"
	):
		return
	if not check(
		writer.save_frame_png(changed, "user://next-first.png", NEXT, "waiting-0")
		and writer.sample_png.png.is_empty()
		and writer.save_frame_png(changed, "user://next-second.png", NEXT, "waiting-30")
		and not writer.sample_png.png.is_empty()
		and writer.save_frame_png(changed, "user://keyframe.png", NEXT, "keyframe")
		and writer.sample_png.previous_pixels.is_empty()
		and writer.sample_png.png.is_empty(),
		"sample cache was not scoped to one step and reset on keyframe"
	):
		return
	if not verify_caps(writer, changed):
		return
	print("repeated_png_fixture_ok: independent raw frames, exact bytes, scope, failure and memory caps")
	quit(0)

func verify_caps(writer: Capture, image: Image) -> bool:
	var other := Image.create(961, 540, false, Image.FORMAT_RGBA8)
	other.fill(Color.BISQUE)
	if not check(
		writer.save_frame_png(other, "user://larger.png", STEP, "sample-0")
		and writer.sample_png.previous_pixels.is_empty()
		and writer.save_frame_png(image, "user://small.png", STEP, "sample-0")
		and not writer.sample_png.previous_pixels.is_empty(),
		"dimension gate did not avoid retention above default size"
	):
		return false
	other = Image.create(80, 68, false, Image.FORMAT_RGB8)
	other.fill(Color.BISQUE)
	if not check(
		writer.save_frame_png(other, "user://rgb.png", STEP, "sample-30")
		and writer.sample_png.previous_pixels.is_empty(),
		"non-RGBA format entered cache"
	):
		return false
	var bytes := PackedByteArray()
	bytes.resize(960 * 540 * 4)
	var rng := RandomNumberGenerator.new()
	rng.seed = 125
	for index in bytes.size():
		bytes[index] = rng.randi() & 255
	var large := Image.create_from_data(960, 540, false, Image.FORMAT_RGBA8, bytes)
	var png := large.save_png_to_buffer()
	return check(
		png.size() > 1024 * 1024
		and writer.save_frame_png(large, "user://large-first.png", STEP, "sample-0")
		and writer.save_frame_png(large, "user://large-second.png", STEP, "sample-30")
		and writer.sample_png.disabled
		and writer.sample_png.png.is_empty()
		and writer.sample_png.previous_pixels.is_empty()
		and writer.save_frame_png(large, "user://large-third.png", STEP, "sample-60")
		and exact_file("user://large-first.png", png)
		and exact_file("user://large-second.png", png)
		and exact_file("user://large-third.png", png),
		"oversized encoded result was retained or altered"
	)
