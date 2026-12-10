extends SceneTree

# Fresh graphical project with the actual validation runtime. This only routes
# programmatic input within the isolated Godot fixture, not the host desktop.
const Driver = preload("res://beaver_validation_runtime/driver.gd")

class FixtureDriver extends Driver:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass


class Surface extends Panel:
	var buttons: Array = []

	func _gui_input(event: InputEvent) -> void:
		if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
			buttons.append([event.pressed, event.position, event.ctrl_pressed])


var failures := 0


func _initialize() -> void:
	call_deferred("verify")


func check(condition: bool, label: String) -> void:
	if not condition:
		failures += 1
		printerr("Clipped replay geometry: ", label)


func surface(parent: Node, label: String, where: Vector2, dimensions: Vector2) -> Surface:
	var panel := Surface.new()
	panel.name = label
	panel.position = where
	panel.size = dimensions
	panel.mouse_filter = Control.MOUSE_FILTER_STOP
	parent.add_child(panel)
	return panel


func original_center(target: Control) -> Vector2:
	var root_point: Vector2 = target.get_global_transform_with_canvas() * (target.size / 2)
	return root.get_final_transform() * root_point


func click_receipt(
	driver: FixtureDriver, target: Surface, expected: Surface, point: Vector2
) -> void:
	target.buttons.clear()
	expected.buttons.clear()
	var result := await driver.execute_step({"kind": "click", "node": str(target.get_path())})
	check(result.is_empty(), result)
	var delivered := expected.buttons
	check(delivered.size() == 2, str(expected.name) + " expected press/release: " + str(delivered))
	if delivered.size() == 2:
		check(delivered[0][0] and not delivered[1][0], "pressed/released order")
		for event in delivered:
			check(event[2] and point.is_equal_approx(event[1]), "local coordinate or Ctrl: " + str(event))
	if target != expected:
		check(target.buttons.is_empty(), "overlay must intercept the ordinary replay click")


func verify() -> void:
	root.size = Vector2i(480, 280)
	root.content_scale_size = Vector2i(400, 220)
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	var driver := FixtureDriver.new()
	root.add_child(driver)
	var scene := Node2D.new()
	root.add_child(scene)

	var frame := surface(scene, "Frame", Vector2(40, 30), Vector2(80, 50))
	frame.clip_contents = true
	var partial := surface(frame, "Partial", Vector2(60, 5), Vector2(100, 35))
	var full := surface(frame, "Full", Vector2(12, 8), Vector2(20, 22))
	var outside := surface(frame, "Outside", Vector2(100, 2), Vector2(30, 25))
	var ignored := surface(frame, "Ignored", Vector2(60, 5), Vector2(100, 35))
	ignored.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var outer := surface(scene, "Outer", Vector2(40, 120), Vector2(80, 60))
	outer.clip_contents = true
	var inner := surface(outer, "Inner", Vector2(50, 10), Vector2(50, 30))
	inner.clip_contents = true
	var nested := surface(inner, "Nested", Vector2(18, 0), Vector2(60, 20))
	var rotated := surface(frame, "Rotated", Vector2(0, 45), Vector2(24, 50))
	rotated.rotation = 0.15

	# Mirroring a target or a clipping parent changes the sign, not the visible area.
	var ordinary_clip := surface(scene, "MirroredTargetFrame", Vector2(150, 105), Vector2(80, 50))
	ordinary_clip.clip_contents = true
	var mirrored_target := surface(ordinary_clip, "MirroredTarget", Vector2(140, 5), Vector2(100, 35))
	mirrored_target.scale = Vector2(-1, 1)
	var mirrored_clip := surface(scene, "MirroredFrame", Vector2(370, 105), Vector2(80, 50))
	mirrored_clip.scale = Vector2(-1, 1)
	mirrored_clip.clip_contents = true
	var mirrored_parent := surface(mirrored_clip, "UnderMirroredParent", Vector2(60, 5), Vector2(100, 35))
	var mirrored_fully_visible := surface(mirrored_clip, "FullUnderMirror", Vector2(10, 3), Vector2(20, 22))
	var mirrored_outside := surface(mirrored_clip, "OutsideUnderMirror", Vector2(100, 2), Vector2(30, 25))

	var scroller := ScrollContainer.new()
	scroller.position = Vector2(245, 30)
	scroller.size = Vector2(115, 50)
	scroller.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scene.add_child(scroller)
	var content := Control.new()
	content.custom_minimum_size = Vector2(80, 160)
	content.mouse_filter = Control.MOUSE_FILTER_IGNORE
	scroller.add_child(content)
	var scrolling := surface(content, "ScrollItem", Vector2(12, 34), Vector2(68, 60))
	for i in 8:
		await process_frame

	driver.send_replay_key(KEY_CTRL, true)
	await process_frame
	check(driver.click_location(partial) != original_center(partial), "partially clipped center must move")
	await click_receipt(driver, partial, partial, Vector2(10, 17.5))
	check(driver.click_location(full) == original_center(full), "untouched fully visible center")
	await click_receipt(driver, full, full, Vector2(10, 11))
	await click_receipt(driver, nested, nested, Vector2(6, 10))
	await click_receipt(driver, scrolling, scrolling, Vector2(34, 8))
	check(driver.click_location(ignored) == original_center(ignored), "ignored Control unchanged")
	check(driver.click_location(rotated).is_equal_approx(original_center(rotated)), "rotated fallback")
	check(driver.click_location(outside) == original_center(outside), "fully clipped fallback")
	var absent := await driver.execute_step({"kind":"click","node":str(outside.get_path())})
	check(absent.is_empty() and outside.buttons.is_empty(), "fully outside old no-event behavior")

	check(driver.click_location(mirrored_target) != original_center(mirrored_target), "mirrored target center must move")
	await click_receipt(driver, mirrored_target, mirrored_target, Vector2(80, 17.5))
	check(driver.click_location(mirrored_parent) != original_center(mirrored_parent), "mirrored parent center must move")
	await click_receipt(driver, mirrored_parent, mirrored_parent, Vector2(10, 17.5))
	check(driver.click_location(mirrored_fully_visible) == original_center(mirrored_fully_visible), "fully visible mirrored center unchanged")
	await click_receipt(driver, mirrored_fully_visible, mirrored_fully_visible, Vector2(10, 11))
	check(driver.click_location(mirrored_outside) == original_center(mirrored_outside), "fully clipped mirrored fallback")
	var mirrored_missing := await driver.execute_step({"kind":"click","node":str(mirrored_outside.get_path())})
	check(mirrored_missing.is_empty() and mirrored_outside.buttons.is_empty(), "fully clipped mirrored old no-event behavior")

	var cover := surface(scene, "Cover", Vector2(100, 30), Vector2(20, 50))
	await process_frame
	await click_receipt(driver, partial, cover, Vector2(10, 22.5))
	driver.send_replay_key(KEY_CTRL, false)
	if failures == 0:
		print("clipped_control_click_fixture_ok: partial, nested, scrolling, overlay, and parity")
		print("clipped_control_mirrored_geometry_fixture_ok: reflected target and ancestor")
	quit(1 if failures > 0 else 0)