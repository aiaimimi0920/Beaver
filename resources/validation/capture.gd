extends RefCounted

var owner_node: Node
var spec: Dictionary
var record: Dictionary
var last_record_committed := false
var _hdr_readback_is_linear := true

const MAX_REPEAT_WIDTH := 960
const MAX_REPEAT_HEIGHT := 540
const MAX_RETAINED_PNG_BYTES := 1024 * 1024
var sample_png := SamplePng.new()


func _init(node: Node, config: Dictionary, result: Dictionary) -> void:
	owner_node = node
	spec = config
	record = result
	# Compatibility can return display-encoded pixels even with HDR 2D enabled.
	# The renderer is fixed for this process; preserve the old path if unavailable.
	if RenderingServer.has_method(&"get_current_rendering_method"):
		_hdr_readback_is_linear = (
			RenderingServer.call(&"get_current_rendering_method") != "gl_compatibility"
		)


func seconds() -> float:
	return float(Engine.get_process_frames()) / float(spec.config.fps)


func references(step: Dictionary) -> Array:
	const MAX_RUNTIME_REFERENCE_NODES := 500
	var result: Array = spec.references.duplicate(true)
	result.append_array(step.get("references", []))
	var scene := owner_node.get_tree().current_scene
	if scene == null:
		return result
	if not scene.scene_file_path.is_empty():
		result.append(
			{
				"path": scene.scene_file_path,
				"node": str(scene.get_path()),
				"symbol": "",
				"source": "runtime"
			}
		)
	var queue: Array[Node] = [scene]
	var cursor := 0
	while cursor < queue.size():
		var node: Node = queue[cursor]
		cursor += 1
		var script: Script = node.get_script()
		if script != null and not script.resource_path.is_empty():
			result.append(runtime_script_reference(node, script))
		# Keep just the reachable prefix of the old breadth-first order. The
		# remaining children could not be visited before the same node limit.
		var slots := MAX_RUNTIME_REFERENCE_NODES - queue.size()
		if slots > 0:
			for child_index in mini(slots, node.get_child_count(false)):
				queue.append(node.get_child(child_index, false))
	return result


static func runtime_script_reference(node: Node, script: Script) -> Dictionary:
	var path := script.resource_path
	var symbol := ""
	if script is GDScript and script.is_built_in():
		var id := script.resource_scene_unique_id
		var suffix := "::" + id
		if not id.is_empty() and ("_" + id).is_valid_ascii_identifier() and path.ends_with(suffix):
			var scene_path := path.trim_suffix(suffix)
			if is_text_scene_owner(node, scene_path):
				# The frozen source viewer opens text files, not engine subresource URIs.
				path = scene_path
				symbol = id
	return {"path": path, "node": str(node.get_path()), "symbol": symbol, "source": "runtime"}


static func is_text_scene_owner(node: Node, path: String) -> bool:
	if not path.begins_with("res://") or not path.ends_with(".tscn"):
		return false
	# An instanced scene root identifies itself; its authored children identify
	# their scene via owner. Do not infer a file from an arbitrary subresource URI.
	if node.scene_file_path != path and (node.owner == null or node.owner.scene_file_path != path):
		return false
	var relative := path.trim_prefix("res://")
	if "\\" in relative or ":" in relative or relative.to_utf8_buffer().has(0):
		return false
	for part in relative.split("/", true):
		if part in ["", ".", ".."]:
			return false
	return true

static func compose_window(image: Image, content: Rect2i, window_size: Vector2i) -> Image:
	if (
		content == Rect2i(Vector2i.ZERO, window_size)
		and image.get_size() == window_size
		and image.get_format() == Image.FORMAT_RGBA8
		and not image.has_mipmaps()
	):
		# Every output pixel is already present, including RGB under zero alpha.
		return image
	var output := Image.create(window_size.x, window_size.y, false, Image.FORMAT_RGBA8)
	output.fill(Color.BLACK)
	output.blit_rect(image, Rect2i(Vector2i.ZERO, image.get_size()), content.position)
	return output


static func presentation_pixel(coordinate: float) -> int:
	var nearest := roundf(coordinate)
	# Godot attaches an integer-pixel rectangle; remove only the tiny noise
	# from cancelling the canvas transforms, not real layout differences.
	return int(nearest) if absf(coordinate - nearest) <= 1.0 / 256.0 else int(coordinate)


static func window_content(window: Window, texture_size: Vector2i) -> Rect2i:
	# Viewport textures omit window letterboxing (and may use a design resolution).
	# Remove canvas transforms to recover the actual texture-to-window presentation.
	var canvas := window.get_stretch_transform() * window.global_canvas_transform
	var presentation := window.get_final_transform() * canvas.affine_inverse()
	var rect := presentation * Rect2(Vector2.ZERO, Vector2(texture_size))
	return Rect2i(
		presentation_pixel(rect.position.x),
		presentation_pixel(rect.position.y),
		presentation_pixel(rect.size.x),
		presentation_pixel(rect.size.y)
	)


class SamplePng:
	var step_id := ""
	var previous_size := Vector2i.ZERO
	var previous_pixels := PackedByteArray()
	var png := PackedByteArray()
	var disabled := false

	func reset() -> void:
		step_id = ""
		previous_size = Vector2i.ZERO
		previous_pixels = PackedByteArray()
		png = PackedByteArray()
		disabled = false

	func write(image: Image, path: String, step: String) -> bool:
		if step_id != step or previous_size != image.get_size():
			reset()
			step_id = step
			previous_size = image.get_size()
		if disabled:
			return image.save_png(path) == OK
		var pixels := image.get_data()
		if previous_pixels.is_empty() or previous_pixels != pixels:
			if image.save_png(path) != OK:
				reset()
				return false
			previous_pixels = pixels
			png = PackedByteArray()
			return true
		# The new capture still came from the actual viewport. Only reuse the
		# encoding after exact RGBA equality, including RGB under zero alpha.
		if not png.is_empty():
			if write_bytes(path, png):
				return true
			reset()
			return false
		var encoded := image.save_png_to_buffer()
		if encoded.is_empty():
			disabled = true
			previous_pixels = PackedByteArray()
			return image.save_png(path) == OK
		if not write_bytes(path, encoded):
			reset()
			return false
		if encoded.size() <= MAX_RETAINED_PNG_BYTES:
			png = encoded
		else:
			# Do not retain an oversized encoding; use normal saves for this step.
			disabled = true
			previous_pixels = PackedByteArray()
		return true

	static func write_bytes(path: String, bytes: PackedByteArray) -> bool:
		var file := FileAccess.open(path, FileAccess.WRITE)
		if file == null:
			return false
		var written := file.store_buffer(bytes)
		if written:
			file.flush()
		var complete := written and file.get_error() == OK
		file.close()
		return complete


func save_frame_png(image: Image, path: String, step: Dictionary, suffix: String) -> bool:
	var size := image.get_size()
	if (
		spec.video
		and (suffix.begins_with("sample-") or suffix.begins_with("waiting-"))
		and size.x <= MAX_REPEAT_WIDTH
		and size.y <= MAX_REPEAT_HEIGHT
		and image.get_format() == Image.FORMAT_RGBA8
		and not image.has_mipmaps()
	):
		return sample_png.write(image, path, str(step.id))
	sample_png.reset()
	return image.save_png(path) == OK

static func root_has_native_modal(window: Window) -> bool:
	var ids := DisplayServer.get_window_list()
	# With additional native windows a transient may follow focus rather than
	# its scene-tree parent. Do not guess which window owns that dialog.
	if ids.size() != 2:
		return false
	var root_id := window.get_window_id()
	if (
		not ids.has(root_id)
		or instance_from_id(DisplayServer.window_get_attached_instance_id(root_id)) != window
	):
		return false
	var modal_id := ids[1] if ids[0] == root_id else ids[0]
	if modal_id == root_id:
		return false
	var modal := instance_from_id(DisplayServer.window_get_attached_instance_id(modal_id)) as Window
	if (
		modal == null
		or modal.get_window_id() != modal_id
		or not modal.is_inside_tree()
		or not modal.visible
		or modal.mode == Window.MODE_MINIMIZED
		or modal.is_embedded()
		or not modal.exclusive
		or not modal.transient
		or modal.transient_to_focused
	):
		return false
	var parent := modal.get_parent()
	return parent != null and parent.get_window() == window

func capture(step: Dictionary, suffix: String) -> String:
	last_record_committed = false
	await RenderingServer.frame_post_draw
	var window := owner_node.get_window()
	# The root texture includes embedded windows, not separate native dialogs.
	# Do not produce incomplete evidence for a visible root-owned modal.
	if root_has_native_modal(window):
		record.error = "主窗口的独立模态对话框不在截图中，请改用内嵌对话框后重试"
		return record.error
	var image := window.get_texture().get_image()
	if image == null or image.is_empty():
		record.error = "Renderer returned an empty image"
		return record.error
	var content := window_content(window, image.get_size())
	var layout := {
		"window": [window.size.x, window.size.y],
		"viewport": [image.get_width(), image.get_height()],
		"content": [content.position.x, content.position.y, content.size.x, content.size.y]
	}
	if window.size != Vector2i(spec.config.width, spec.config.height):
		record.error = "Window size changed during capture"
		return record.error
	if record.has("presentation") and record.presentation != layout:
		record.error = "Window presentation changed during capture"
		return record.error
	record.presentation = layout
	image.convert(Image.FORMAT_RGBA8)
	if window.use_hdr_2d and _hdr_readback_is_linear:
		image.linear_to_srgb()
	if image.get_size() != content.size:
		image.resize(content.size.x, content.size.y, Image.INTERPOLATE_BILINEAR)
	var output := compose_window(image, content, window.size)
	var index: int = record.evidence.size()
	var file := "frame-%05d.png" % index
	if not save_frame_png(output, spec.output + "/" + file, step, suffix):
		record.error = "Cannot save captured frame"
		return record.error
	var state := {"scene": "", "step": step.id, "frame": Engine.get_process_frames()}
	if owner_node.get_tree().current_scene != null:
		state.scene = owner_node.get_tree().current_scene.scene_file_path
	record.evidence.append(
		{
			"file": file,
			"point": str(step.id) + ":" + suffix,
			"start": seconds(),
			"end": seconds(),
			"references": references(step),
			"state": state
		}
	)
	last_record_committed = owner_node.write_record()
	return ""
