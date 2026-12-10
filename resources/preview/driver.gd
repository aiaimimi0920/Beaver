extends Node

const CameraController = preload("res://beaver_live_preview/camera.gd")
const Picking = preload("res://beaver_live_preview/picking.gd")
const MAX_CAPTURE_SIDE := 8192
const MAX_CAPTURE_PIXELS := 3840 * 2160
const DEDUP_SIZE := Vector2i(960, 540)
const MAX_RETAINED_BYTES := 2073600
var picking = Picking.new()
var pick_metadata: Dictionary = {}
var last_pick := ""
var config: Dictionary
var controller: RefCounted
var sequence := 0
var revision := 0
var frozen := false
var captured_revision := -1
var captured_content := Rect2i()
var captured_size := Vector2i()
var valid_viewport := false
var hdr_readback_is_linear := true
var published_pixels := PackedByteArray()
var published_descriptor: Dictionary = {}


func _enter_tree() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	config = JSON.parse_string(
		FileAccess.get_file_as_string("res://beaver_live_preview/config.json")
	)
	# Compatibility readback can already be display encoded even with HDR 2D.
	# Detect the real renderer once; preserve the previous path when unavailable.
	if RenderingServer.has_method(&"get_current_rendering_method"):
		hdr_readback_is_linear = (
			RenderingServer.call(&"get_current_rendering_method") != "gl_compatibility"
		)
	valid_viewport = resize_viewport()
	Engine.max_fps = 30


func _ready() -> void:
	if valid_viewport:
		call_deferred("run_preview")


func bounded_size(size: Vector2i) -> bool:
	return (
		size.x > 0 and size.y > 0
		and size.x <= MAX_CAPTURE_SIDE and size.y <= MAX_CAPTURE_SIDE
		and size.x * size.y <= MAX_CAPTURE_PIXELS
	)


func resize_viewport() -> bool:
	var viewport_size := Vector2i(int(config.width), int(config.height))
	if not bounded_size(viewport_size):
		return fail_frame("PREVIEW_VIEWPORT_SIZE_LIMIT")
	var window := get_tree().root
	var design := window.content_scale_size
	if (
		window.content_scale_mode == Window.CONTENT_SCALE_MODE_VIEWPORT
		and design.x > 0 and design.y > 0
		and not bounded_size(design)
	):
		return fail_frame("PREVIEW_VIEWPORT_SIZE_LIMIT")
	# The viewer sets the output size, not the scene's authored design canvas.
	if window.size != viewport_size:
		window.size = viewport_size
	return true


func run_preview() -> void:
	for index in 30:
		await get_tree().process_frame
	controller = CameraController.new()
	var error: String = controller.initialize(self)
	if not error.is_empty():
		write_record({"sessionId": config.sessionId, "error": error})
		push_error(error)
		get_tree().quit(3)
		return
	while true:
		var path: String = config.output + "/command.json"
		if FileAccess.file_exists(path):
			var command: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
			if command is Dictionary and command.get("active", false):
				if frozen and int(command.revision) == captured_revision:
					process_pick(command.get("pick", {}))
					await get_tree().create_timer(0.25).timeout
					continue
				frozen = bool(command.get("frozen", false))
				get_tree().paused = frozen
				revision = int(command.revision)
				config.width = int(command.width)
				config.height = int(command.height)
				if frozen or Vector2i(config.width, config.height) != DEDUP_SIZE:
					forget_payload()
				if not resize_viewport():
					return
				await get_tree().process_frame
				await RenderingServer.frame_pre_draw
				var frame_camera: Camera3D = controller.apply_view(command.camera)
				if not is_instance_valid(frame_camera):
					fail_frame("PREVIEW_REQUIRES_ACTIVE_CAMERA3D")
					return
				var camera: Dictionary = controller.metadata(frame_camera)
				pick_metadata = (
					picking.freeze(get_tree().current_scene, frame_camera) if frozen else {}
				)
				last_pick = ""
				await RenderingServer.frame_post_draw
				if not is_instance_valid(frame_camera) or get_viewport().get_camera_3d() != frame_camera:
					# A late authored camera cut cannot share the previous camera's evidence.
					await get_tree().create_timer(0.25).timeout
					continue
				if not capture(command.get("acceptedSequence"), camera):
					return
				captured_revision = revision
			else:
				forget_payload()
		else:
			forget_payload()
		await get_tree().create_timer(0.25).timeout


static func presentation_pixel(coordinate: float) -> int:
	var nearest := roundf(coordinate)
	# Match saved captures: cancel only near-integer transform noise.
	return int(nearest) if absf(coordinate - nearest) <= 1.0 / 256.0 else int(coordinate)


func presentation(window: Window, render_size: Vector2i) -> Rect2i:
	# Like saved validation captures: remove logical canvas transforms from the
	# texture-to-window presentation, keeping the engine's actual margins.
	var canvas := window.get_stretch_transform() * window.global_canvas_transform
	if not canvas.is_finite() or is_zero_approx(canvas.determinant()):
		return Rect2i()
	var transform := window.get_final_transform() * canvas.affine_inverse()
	var bounds := transform * Rect2(Vector2.ZERO, Vector2(render_size))
	var window_bounds := Rect2i(Vector2i.ZERO, window.size)
	if not bounds.position.is_finite() or not bounds.end.is_finite():
		return Rect2i()
	# Admit subpixel rounding before snapping; never resize off-window content.
	if not Rect2(window_bounds).grow(1.0).encloses(bounds):
		return Rect2i()
	var content := Rect2i(
		presentation_pixel(bounds.position.x),
		presentation_pixel(bounds.position.y),
		presentation_pixel(bounds.size.x),
		presentation_pixel(bounds.size.y)
	)
	if not window_bounds.encloses(content) or not bounded_size(content.size):
		return Rect2i()
	return content


func present(image: Image, content: Rect2i, window: Window) -> Image:
	if window.use_hdr_2d:
		image.convert(Image.FORMAT_RGBA8)
		if hdr_readback_is_linear:
			image.linear_to_srgb()
	if content == Rect2i(Vector2i.ZERO, window.size) and image.get_size() == window.size:
		return image
	image.convert(Image.FORMAT_RGBA8)
	if image.get_size() != content.size:
		image.resize(content.size.x, content.size.y, Image.INTERPOLATE_BILINEAR)
	var output := Image.create_empty(window.size.x, window.size.y, false, Image.FORMAT_RGBA8)
	output.fill(Color.BLACK)
	output.blit_rect(image, Rect2i(Vector2i.ZERO, image.get_size()), content.position)
	return output


func fail_frame(error: String) -> bool:
	write_record({"sessionId": config.sessionId, "error": error})
	push_error(error)
	get_tree().quit(3)
	return false


func forget_payload() -> void:
	if not published_pixels.is_empty():
		published_pixels = PackedByteArray()
		published_descriptor.clear()


func capture(observed_sequence: Variant, camera: Dictionary) -> bool:
	var window := get_window()
	var size := Vector2i(int(config.width), int(config.height))
	if window.size != size:
		return fail_frame("PREVIEW_VIEWPORT_SIZE_CHANGED")
	var texture := window.get_texture()
	if texture == null:
		return fail_frame("PREVIEW_VIEWPORT_SIZE_CHANGED")
	if not bounded_size(Vector2i(texture.get_size())):
		return fail_frame("PREVIEW_VIEWPORT_SIZE_LIMIT")
	var image := texture.get_image()
	if image == null or image.is_empty():
		return fail_frame("PREVIEW_VIEWPORT_SIZE_CHANGED")
	# Canvas-item stretch can crop the readback without changing the texture's
	# advertised size. Use the pixels we will actually present for the layout.
	var render_size := image.get_size()
	if not bounded_size(render_size):
		return fail_frame("PREVIEW_VIEWPORT_SIZE_LIMIT")
	var content := presentation(window, render_size)
	if not content.has_area():
		return fail_frame("PREVIEW_VIEWPORT_LAYOUT_INVALID")
	image = present(image, content, window)
	var pixels := PackedByteArray()
	var descriptor: Dictionary = {}
	if (
		not frozen and size == DEDUP_SIZE and image.get_size() == DEDUP_SIZE
		and not image.has_mipmaps() and image.get_format() in [Image.FORMAT_RGBA8, Image.FORMAT_RGB8]
	):
		pixels = image.get_data()
		if pixels.size() > MAX_RETAINED_BYTES:
			pixels = PackedByteArray()
		descriptor = {
			"revision": revision,
			"size": image.get_size(),
			"format": image.get_format(),
			"content": content,
			"camera": camera
		}
		# Only the host acknowledges the previous verified payload. Always
		# publish a changed view or a first frozen frame.
		if (
			observed_sequence == sequence
			and not pixels.is_empty()
			and descriptor == published_descriptor
			and pixels == published_pixels
		):
			return true
	sequence += 1
	var path: String = config.output + "/frame-" + str(sequence) + ".png"
	if image.save_png(path) != OK:
		return fail_frame("PREVIEW_FRAME_WRITE_FAILED")
	captured_content = content
	captured_size = size
	write_record(
		{
			"sessionId": config.sessionId,
			"sequence": sequence,
			"revision": revision,
			"frozen": frozen,
			"width": image.get_width(),
			"height": image.get_height(),
			"camera": camera,
			"picking": pick_metadata,
			"engine": Engine.get_version_info().string
		}
	)
	published_pixels = pixels
	published_descriptor = descriptor
	if sequence > 3:
		DirAccess.remove_absolute(config.output + "/frame-" + str(sequence - 3) + ".png")
	return true


func write_record(record: Dictionary) -> void:
	var path: String = config.output + "/frame.tmp"
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		get_tree().quit(3)
		return
	file.store_string(JSON.stringify(record))
	file.close()
	if DirAccess.rename_absolute(path, config.output + "/frame.json") != OK:
		get_tree().quit(3)


func process_pick(request: Dictionary) -> void:
	var request_id := str(request.get("requestId", ""))
	if request_id.is_empty() or request_id == last_pick:
		return
	if int(request.get("sequence", -1)) != sequence or int(request.get("revision", -1)) != revision:
		return
	var geometry := exact_geometry(request)
	if geometry.is_empty():
		return
	var result := mapped_pick(geometry)
	# Echo the canonical input text unchanged. Its original numbers are not
	# representable in every Godot JSON parse/write round trip.
	result.merge(request)
	# JSON.parse_string reads request numbers as floats. Keep receipt IDs integral.
	result.revision = revision
	result.sequence = sequence
	var path: String = config.output + "/pick.tmp"
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return
	file.store_string(JSON.stringify(result))
	file.close()
	if DirAccess.rename_absolute(path, config.output + "/pick.json") == OK:
		last_pick = request_id


func normalized_number(value: Variant) -> bool:
	return (value is float or value is int) and is_finite(float(value)) and value >= 0 and value <= 1


func exact_geometry(request: Dictionary) -> Dictionary:
	var wire: Variant = request.get("exactInput")
	if not wire is String or request.has("point") or request.has("rectangle"):
		return {}
	var project := str(config.get("projectId", ""))
	if project.is_empty():
		return {}
	var envelope: Variant = JSON.parse_string(wire)
	if not envelope is Dictionary or envelope.get("projectId") != project:
		return {}
	var pick: Variant = envelope.get("pick")
	if not pick is Dictionary:
		return {}
	for key in ["requestId", "sessionId", "revision", "sequence", "sha256"]:
		if not pick.has(key) or pick[key] != request.get(key):
			return {}
	if pick.sessionId != config.sessionId:
		return {}
	var point: Variant = pick.get("point")
	if (
		not point is Dictionary
		or not normalized_number(point.get("x"))
		or not normalized_number(point.get("y"))
	):
		return {}
	if pick.has("rectangle"):
		var box: Variant = pick.rectangle
		if not box is Dictionary:
			return {}
		for coordinate in ["x", "y", "width", "height"]:
			if not normalized_number(box.get(coordinate)):
				return {}
		if box.width <= 0 or box.height <= 0:
			return {}
	return pick


func mapped_pick(request: Dictionary) -> Dictionary:
	# Requests and receipts stay in whole-image coordinates. Map only the
	# private geometry query, using the rectangle from this captured frame.
	var pixels := Vector2(captured_size)
	var area := Rect2(captured_content)
	if request.has("rectangle"):
		var r: Dictionary = request.rectangle
		var selected := Rect2(Vector2(r.x, r.y) * pixels, Vector2(r.width, r.height) * pixels)
		var clipped := area.intersection(selected)
		if not clipped.has_area():
			return {
				"capability": "frozen-static-mesh-frustum",
				"hit": null,
				"nodePaths": [],
				"truncated": false,
				"triangles": picking.triangles,
				"skipped": picking.skipped
			}
		var upper := (clipped.position - area.position) / area.size
		var span := clipped.size / area.size
		return picking.pick_box({"x": upper.x, "y": upper.y, "width": span.x, "height": span.y})
	var point := Vector2(request.point.x, request.point.y) * pixels
	if not area.has_point(point):
		return {
			"capability": "frozen-static-mesh-ray",
			"hit": null,
			"triangles": picking.triangles,
			"skipped": picking.skipped
		}
	var relative := (point - area.position) / area.size
	return picking.pick({"x": relative.x, "y": relative.y})
