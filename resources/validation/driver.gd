extends Node

const Capture = preload("res://beaver_validation_runtime/capture.gd")
var spec: Dictionary
var record := {"complete": false, "completedSteps": 0, "evidence": [], "events": [], "error": ""}
var captures: RefCounted
var held_actions: Array[String] = []
var held_keys: Array[int] = []
static var staged_initial_saves: Dictionary = {}


func _enter_tree() -> void:
	spec = JSON.parse_string(
		FileAccess.get_file_as_string("res://beaver_validation_runtime/run.json")
	)
	seed(int(spec.config.seed))
	TranslationServer.set_locale(spec.config.locale)
	Engine.max_fps = int(spec.config.fps)
	var viewport_size := Vector2i(spec.config.width, spec.config.height)
	var window := get_tree().root
	# Resize the output window without replacing the game's logical design canvas.
	window.size = viewport_size
	if not spec.config.saves.is_empty():
		if staged_initial_saves.get("declarations", []) != spec.config.saves:
			record.error = "Initial saves were not staged before game startup"
			return
		record.error = staged_initial_saves.error


static func stage_initial_saves(declarations: Array) -> void:
	var error := ""
	for declaration in declarations:
		error = prepare_initial_save(str(declaration))
		if not error.is_empty():
			break
	staged_initial_saves = {"declarations": declarations.duplicate(), "error": error}


static func prepare_initial_save(declaration: String) -> String:
	# Match the host's project-relative path contract; strip only an optional res://.
	var path := declaration.trim_prefix("res://")
	if "\\" in path or ":" in path or path.to_utf8_buffer().has(0):
		return "Invalid initial save path: " + declaration
	for part in path.split("/", true):
		if part in ["", ".", ".."]:
			return "Invalid initial save path: " + declaration
	var source_path := "res://" + path
	if not FileAccess.file_exists(source_path):
		return "Cannot read initial save: " + path
	var source := FileAccess.open(source_path, FileAccess.READ)
	if source == null:
		return "Cannot read initial save: " + path
	var destination := "user://" + path
	var directory := destination.get_base_dir()
	var failure := "Cannot prepare isolated save: " + destination
	if DirAccess.make_dir_recursive_absolute(directory) != OK:
		return failure
	# Publish only a complete copy. A failed seed must not replace old data
	# or create a misleading empty target. Do not consume the game's seeded RNG.
	var token := Crypto.new().generate_random_bytes(16).hex_encode()
	if token.is_empty():
		return failure
	var staged := directory.path_join(".beaver-save-" + token + ".tmp")
	var output := FileAccess.open(staged, FileAccess.WRITE)
	if output == null:
		return failure
	var result := copy_initial_save(source, output)
	output.close()
	source.close()
	if result == OK and DirAccess.rename_absolute(staged, destination) == OK:
		return ""
	if result == ERR_FILE_CANT_READ:
		failure = "Cannot read initial save: " + path
	if DirAccess.remove_absolute(staged) != OK and FileAccess.file_exists(staged):
		failure += " (could not remove staged file)"
	return failure


static func copy_initial_save(source: FileAccess, output: FileAccess) -> Error:
	var length := source.get_length()
	var remaining := length
	while remaining > 0:
		var count := mini(remaining, 64 * 1024)
		var bytes := source.get_buffer(count)
		if bytes.size() != count:
			return ERR_FILE_CANT_READ
		if not output.store_buffer(bytes):
			return ERR_FILE_CANT_WRITE
		remaining -= count
	if source.get_length() != length:
		return ERR_FILE_CANT_READ
	output.flush()
	return output.get_error()


func _ready() -> void:
	captures = Capture.new(self, spec, record)
	call_deferred("run_flow")


func write_record() -> bool:
	var temporary: String = spec.output + "/record.tmp"
	var file := FileAccess.open(temporary, FileAccess.WRITE)
	if file == null:
		get_tree().quit(3)
		return false
	var written := file.store_string(JSON.stringify(record))
	file.close()
	return written and DirAccess.rename_absolute(temporary, spec.output + "/record.json") == OK


func run_flow() -> void:
	await get_tree().process_frame
	if not record.error.is_empty():
		finish(false)
		return
	record.userData = OS.get_user_data_dir()
	for step in spec.steps:
		record.events.append({"step": step.id, "time": captures.seconds(), "action": step})
		var error: String = await execute_step(step)
		if not error.is_empty():
			record.error = "Step " + str(step.id) + ": " + error
			finish(false)
			return
		record.completedSteps += 1
		if spec.video and step.kind != "capture":
			error = await captures.capture(step, "keyframe")
			if not error.is_empty():
				record.error = "Step " + str(step.id) + ": " + error
				finish(false)
				return
			# The keyframe already published this exact completed-step record.
			# Keep our second attempt if the write or atomic rename failed.
			if captures.last_record_committed:
				continue
		write_record()
	finish(true)


func execute_step(step: Dictionary) -> String:
	var error := ""
	match step.kind:
		"wait":
			for index in int(step.frames):
				await get_tree().process_frame
				if spec.video and index % int(spec.config.fps) == 0:
					var capture_error: String = await captures.capture(step, "sample-" + str(index))
					if not capture_error.is_empty():
						return capture_error
		"action":
			if not InputMap.has_action(step.name):
				return "Unknown input action: " + str(step.name)
			var event := InputEventAction.new()
			event.action = step.name
			event.pressed = step.pressed
			event.strength = 1.0 if step.pressed else 0.0
			# Let the event change held state and its input edge in the same dispatch.
			Input.parse_input_event(event)
			if step.pressed:
				held_actions.append(step.name)
			else:
				held_actions.erase(step.name)
			await get_tree().process_frame
		"key":
			send_replay_key(int(step.code), step.pressed)
			await get_tree().process_frame
		"click":
			var node := get_node_or_null(NodePath(step.node))
			if not node is Control or not node.is_visible_in_tree():
				return "Click requires a visible Control: " + str(step.node)
			var location := click_location(node)
			var motion := InputEventMouseMotion.new()
			motion.position = location
			apply_replay_modifiers(motion)
			Input.parse_input_event(motion)
			for pressed in [true, false]:
				var event := InputEventMouseButton.new()
				event.position = location
				event.button_index = MOUSE_BUTTON_LEFT
				event.pressed = pressed
				apply_replay_modifiers(event)
				Input.parse_input_event(event)
				await get_tree().process_frame
		"waitFor":
			var timeout := int(step.timeout)
			for index in timeout + 1:
				var node := get_node_or_null(NodePath(step.node))
				if node != null and node.get_indexed(NodePath(step.property)) == step.equals:
					return ""
				# Observe the last allowed frame without waiting or sampling again.
				if index == timeout:
					break
				await get_tree().process_frame
				if spec.video and index % int(spec.config.fps) == 0:
					var capture_error: String = await captures.capture(step, "waiting-" + str(index))
					if not capture_error.is_empty():
						return capture_error
			return "State wait timed out: " + str(step.node) + ":" + str(step.property)
		"capture":
			error = await captures.capture(step, "capture")
		_:
			error = "Unknown flow step"
	return error


func send_replay_key(code: int, pressed: bool) -> void:
	# The replay owns these pressed keys. Repeated presses still emit events,
	# but one release clears the held state for subsequent shortcut events.
	if pressed:
		if not held_keys.has(code):
			held_keys.append(code)
	else:
		held_keys.erase(code)
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = pressed
	apply_replay_modifiers(event)
	Input.parse_input_event(event)


func apply_replay_modifiers(event: InputEventWithModifiers) -> void:
	event.ctrl_pressed = held_keys.has(KEY_CTRL)
	event.shift_pressed = held_keys.has(KEY_SHIFT)
	event.alt_pressed = held_keys.has(KEY_ALT)
	event.meta_pressed = held_keys.has(KEY_META)


func axis_aligned_clip_rect(control: Control) -> Rect2:
	var transform := control.get_global_transform_with_canvas()
	if (
		not transform.is_finite()
		or transform.x.y != 0.0
		or transform.y.x != 0.0
		or transform.x.x == 0.0
		or transform.y.y == 0.0
	):
		return Rect2()
	return Rect2(transform.origin, Vector2(transform.x.x, transform.y.y) * control.size).abs()


func visible_clipped_center(node: Control, original: Vector2) -> Vector2:
	# Keep existing positioning for unsupported canvases or transformed clips.
	if node.is_set_as_top_level() or node.mouse_filter == Control.MOUSE_FILTER_IGNORE:
		return original
	var visible := axis_aligned_clip_rect(node)
	if not visible.has_area():
		return original
	var ancestor := node.get_parent()
	while ancestor is CanvasItem:
		if (
			ancestor.get_viewport() != node.get_viewport()
			or ancestor.get_canvas() != node.get_canvas()
			or ancestor.is_set_as_top_level()
		):
			return original
		if ancestor is Control and ancestor.clip_contents:
			var rect := axis_aligned_clip_rect(ancestor)
			if not rect.has_area():
				return original
			visible = visible.intersection(rect)
			if not visible.has_area():
				return original
		ancestor = ancestor.get_parent()
	# Do not move existing clicks if their center already lies in the visible region.
	return original if visible.has_point(original) else visible.get_center()


func click_location(node: Control) -> Vector2:
	var canvas_position: Vector2 = node.get_global_transform_with_canvas() * (node.size / 2)
	var root_viewport := get_viewport()
	var target := node.get_viewport()
	var embedded := target != root_viewport and is_embedded_in(target, root_viewport)
	if target == root_viewport or embedded:
		canvas_position = visible_clipped_center(node, canvas_position)
	if embedded:
		# Normalize into the validation viewport before its existing input
		# transform. Let Godot route the event through visible UI and overlays.
		var screen_position := target.get_screen_transform() * canvas_position
		canvas_position = root_viewport.get_screen_transform().affine_inverse() * screen_position
	return root_viewport.get_final_transform() * canvas_position


func is_embedded_in(view: Viewport, root_viewport: Viewport) -> bool:
	var viewport := view
	while viewport is SubViewport:
		var container := viewport.get_parent()
		if not container is SubViewportContainer or not container.is_visible_in_tree():
			return false
		viewport = container.get_viewport()
	return viewport == root_viewport


func finish(success: bool) -> void:
	for action in held_actions:
		Input.action_release(action)
	for code in held_keys.duplicate():
		send_replay_key(code, false)
	record.complete = success and record.error.is_empty()
	record.duration = captures.seconds()
	write_record()
	get_tree().quit(0 if record.complete else 2)
