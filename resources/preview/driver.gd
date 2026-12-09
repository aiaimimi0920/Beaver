extends Node

const CameraController = preload("res://beaver_live_preview/camera.gd")
const Picking = preload("res://beaver_live_preview/picking.gd")
const MAX_CAPTURE_SIDE := 8192
const MAX_CAPTURE_PIXELS := 3840 * 2160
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


func _enter_tree() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	config = JSON.parse_string(
		FileAccess.get_file_as_string("res://beaver_live_preview/config.json")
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
				if not resize_viewport():
					return
				controller.apply_view(command.camera)
				await get_tree().process_frame
				await RenderingServer.frame_pre_draw
				pick_metadata = (
					picking.freeze(get_tree().current_scene, controller.camera) if frozen else {}
				)
				last_pick = ""
				await RenderingServer.frame_post_draw
				if not capture():
					return
				captured_revision = revision
		await get_tree().create_timer(0.25).timeout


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
	var content := Rect2i(bounds)
	if not window_bounds.encloses(content) or not bounded_size(content.size):
		return Rect2i()
	return content


func present(image: Image, content: Rect2i, window: Window) -> Image:
	if window.use_hdr_2d:
		image.convert(Image.FORMAT_RGBA8)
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


func capture() -> bool:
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
			"camera": controller.metadata(),
			"picking": pick_metadata,
			"engine": Engine.get_version_info().string
		}
	)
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
	if request.is_empty() or str(request.requestId) == last_pick:
		return
	if int(request.sequence) != sequence or int(request.revision) != revision:
		return
	var result := mapped_pick(request)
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
		last_pick = str(request.requestId)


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
