extends SceneTree

# Use a fresh graphical Godot project containing the actual driver.gd and
# capture.gd in beaver_validation_runtime/. Run with --script res://embedded_control_click_fixture.gd.
const Driver = preload("res://beaver_validation_runtime/driver.gd")


class FixtureDriver extends Driver:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass


class ClickScene extends Node2D:
	var target_presses := 0
	var decoy_presses := 0
	var overlay_presses := 0

	func add_embedded(parent: Node, place: Vector2, size: Vector2, shrink: int) -> SubViewport:
		var container := SubViewportContainer.new()
		container.position = place
		container.size = size
		container.stretch = true
		container.stretch_shrink = shrink
		parent.add_child(container)
		var viewport := SubViewport.new()
		viewport.size = Vector2i(size) / shrink
		viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		container.add_child(viewport)
		return viewport

	func setup(mode: String) -> Button:
		var host: Node = self
		if mode in ["embedded", "blocked", "shrink"]:
			var shrink := 2 if mode == "shrink" else 1
			host = add_embedded(self, Vector2(170, 75), Vector2(170, 90), shrink)
		if mode == "deep":
			var outer := add_embedded(self, Vector2(130, 55), Vector2(230, 140), 1)
			host = add_embedded(outer, Vector2(46, 21), Vector2(114, 80), 2)
		if mode != "root":
			var decoy := Button.new()
			decoy.text = "Decoy"
			decoy.size = Vector2(90, 65)
			decoy.pressed.connect(func() -> void: decoy_presses += 1)
			add_child(decoy)
		var target := Button.new()
		target.text = "Target"
		target.position = Vector2(8, 8)
		target.size = Vector2(42, 22)
		target.pressed.connect(func() -> void: target_presses += 1)
		host.add_child(target)
		if mode == "blocked":
			var overlay := Button.new()
			overlay.text = "Overlay"
			overlay.position = Vector2(170, 75)
			overlay.size = Vector2(170, 90)
			overlay.pressed.connect(func() -> void: overlay_presses += 1)
			add_child(overlay)
		return target


func _initialize() -> void:
	call_deferred("verify")


func verify() -> void:
	root.size = Vector2i(480, 280)
	root.content_scale_size = Vector2i(400, 220)
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	var driver := FixtureDriver.new()
	root.add_child(driver)
	var failures := 0
	for mode in ["root", "embedded", "shrink", "deep", "blocked"]:
		var scene := ClickScene.new()
		root.add_child(scene)
		var target := scene.setup(mode)
		# The fixture affords the real viewport time to settle independently
		# of the click path. Production does not add a frame or emit a signal.
		for _index in 4:
			await process_frame
		var error := await driver.execute_step({"kind": "click", "node": str(target.get_path())})
		var expected_target := 0 if mode == "blocked" else 1
		var expected_overlay := 1 if mode == "blocked" else 0
		if (
			not error.is_empty()
			or scene.target_presses != expected_target
			or scene.overlay_presses != expected_overlay
			or scene.decoy_presses != 0
		):
			failures += 1
			printerr(
				"Incorrect click routing: ", mode, " ",
				[scene.target_presses, scene.overlay_presses, scene.decoy_presses], " ", error
			)
		scene.free()
	if failures == 0:
		print("embedded_control_click_fixture_ok: 5 graphical cases")
	quit(1 if failures > 0 else 0)
