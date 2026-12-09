extends SceneTree

# Fresh graphical project with actual driver.gd and capture.gd under
# beaver_validation_runtime/. Run with --script res://click_modifiers_fixture.gd.
const Driver = preload("res://beaver_validation_runtime/driver.gd")
const CHORD := "fixture.ctrl_shift_click"


class FixtureDriver extends Driver:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass


class Surface extends Panel:
	var input_events: Array = []
	var matched := 0

	func _gui_input(event: InputEvent) -> void:
		if not event is InputEventMouse:
			return
		var mask := (
			int(event.ctrl_pressed)
			| int(event.shift_pressed) << 1
			| int(event.alt_pressed) << 2
			| int(event.meta_pressed) << 3
		)
		if event is InputEventMouseMotion:
			input_events.append(["motion", mask, event.position])
		elif event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
			input_events.append(["press" if event.pressed else "release", mask, event.position])
			if event.is_action_pressed(CHORD, false, true):
				matched += 1


var failures := 0


func _initialize() -> void:
	call_deferred("verify")


func check(condition: bool, label: String) -> void:
	if not condition:
		failures += 1
		printerr("Incorrect modified click: ", label)


func make_surface(parent: Node, where: Vector2, bounds: Vector2) -> Surface:
	var surface := Surface.new()
	surface.position = where
	surface.size = bounds
	surface.mouse_filter = Control.MOUSE_FILTER_STOP
	parent.add_child(surface)
	return surface


func key(driver: FixtureDriver, code: int, pressed: bool) -> void:
	var error := await driver.execute_step({"kind": "key", "code": code, "pressed": pressed})
	check(error.is_empty(), error)


func click(
	driver: FixtureDriver, target: Surface, delivered: Surface, mask: int, expected_point: Vector2
) -> void:
	delivered.input_events.clear()
	var previous := delivered.matched
	var error := await driver.execute_step({"kind": "click", "node": str(target.get_path())})
	check(error.is_empty(), error)
	var ordered := delivered.input_events.size() == 3
	if ordered:
		for i in 3:
			var row: Array = delivered.input_events[i]
			ordered = ordered and row[0] == ["motion", "press", "release"][i] and row[1] == mask
			ordered = ordered and expected_point.is_equal_approx(row[2])
	check(ordered, str(delivered.input_events) + " expected mod " + str(mask) + " at " + str(expected_point))
	check(delivered.matched - previous == int(mask == 3), "exact Ctrl+Shift click binding")


func verify() -> void:
	root.size = Vector2i(480, 280)
	root.content_scale_size = Vector2i(400, 220)
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	InputMap.add_action(CHORD)
	var binding := InputEventMouseButton.new()
	binding.button_index = MOUSE_BUTTON_LEFT
	binding.ctrl_pressed = true
	binding.shift_pressed = true
	InputMap.action_add_event(CHORD, binding)
	var driver := FixtureDriver.new()
	root.add_child(driver)
	var scene := Node2D.new()
	root.add_child(scene)
	var plain := make_surface(scene, Vector2(24, 20), Vector2(100, 50))
	var container := SubViewportContainer.new()
	container.stretch = true
	container.stretch_shrink = 2
	container.position = Vector2(170, 75)
	container.size = Vector2(170, 90)
	scene.add_child(container)
	var view := SubViewport.new()
	view.size = Vector2i(85, 45)
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	container.add_child(view)
	var embedded := make_surface(view, Vector2(8, 8), Vector2(42, 22))
	for _i in 8:
		await process_frame

	await click(driver, plain, plain, 0, Vector2(50, 25))
	await key(driver, KEY_CTRL, true)
	await key(driver, KEY_SHIFT, true)
	await click(driver, plain, plain, 3, Vector2(50, 25))
	await click(driver, embedded, embedded, 3, Vector2(21, 11))
	await key(driver, KEY_ALT, true)
	await key(driver, KEY_META, true)
	await click(driver, plain, plain, 15, Vector2(50, 25))
	await key(driver, KEY_META, false)
	await key(driver, KEY_ALT, false)

	# Clicking the embedded target through an ordinary overlay must still
	# reach that overlay, not bypass it to dispatch directly to the target.
	var overlay := make_surface(scene, Vector2(170, 75), Vector2(170, 90))
	await process_frame
	embedded.input_events.clear()
	await click(driver, embedded, overlay, 3, Vector2(58, 38))
	check(embedded.input_events.is_empty(), "overlay did not pass through to embedded target")
	await key(driver, KEY_CTRL, false)
	await click(driver, plain, plain, 2, Vector2(50, 25))
	await key(driver, KEY_SHIFT, false)
	await click(driver, plain, plain, 0, Vector2(50, 25))
	if failures == 0:
		print("click_modifiers_fixture_ok: 7 graphical cases")
	quit(1 if failures > 0 else 0)