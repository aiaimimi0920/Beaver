extends SceneTree

# Empty temp project; copy actual driver.gd and capture.gd beneath
# beaver_validation_runtime/. Use --headless --script res://keyboard_chord_fixture.gd.
const Driver = preload("res://beaver_validation_runtime/driver.gd")


class FixtureDriver extends Driver:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass

	func write_record() -> bool:
		return true


class Clock extends RefCounted:
	func seconds() -> float:
		return 0.0


class KeyProbe extends Node:
	var events: Array = []

	func _input(event: InputEvent) -> void:
		if not event is InputEventKey:
			return
		var mask := (
			int(event.ctrl_pressed)
			| int(event.shift_pressed) << 1
			| int(event.alt_pressed) << 2
			| int(event.meta_pressed) << 3
		)
		events.append([
			event.keycode, event.physical_keycode, event.pressed, mask,
			event.is_action_pressed("fixture.logical_save", false, true),
			event.is_action_pressed("fixture.physical_save", false, true),
			event.is_action_pressed("fixture.all_modifiers", false, true),
		])


var failures := 0


func _initialize() -> void:
	call_deferred("verify")


func add_shortcut(name: String, physical: bool, mask: int) -> void:
	var event := InputEventKey.new()
	if physical:
		event.physical_keycode = KEY_S
	else:
		event.keycode = KEY_S
	event.ctrl_pressed = bool(mask & 1)
	event.shift_pressed = bool(mask & 2)
	event.alt_pressed = bool(mask & 4)
	event.meta_pressed = bool(mask & 8)
	InputMap.add_action(name)
	InputMap.action_add_event(name, event)


func key(driver: FixtureDriver, code: int, pressed: bool) -> void:
	await driver.execute_step({"kind": "key", "code": code, "pressed": pressed})


func key_only(probe: KeyProbe, code: int) -> Array:
	return probe.events.filter(func(event: Array) -> bool: return event[0] == code)


func check(condition: bool, label: String) -> void:
	if not condition:
		failures += 1
		printerr("Unexpected keyboard replay: ", label)


func verify() -> void:
	add_shortcut("fixture.logical_save", false, 1)
	add_shortcut("fixture.physical_save", true, 1)
	add_shortcut("fixture.all_modifiers", false, 15)
	var driver := FixtureDriver.new()
	var probe := KeyProbe.new()
	root.add_child(driver)
	root.add_child(probe)
	await process_frame

	await key(driver, KEY_S, true)
	await key(driver, KEY_S, false)
	check(key_only(probe, KEY_S) == [
		[KEY_S, KEY_S, true, 0, false, false, false],
		[KEY_S, KEY_S, false, 0, false, false, false],
	], "plain logical/physical key")
	probe.events.clear()

	for repeated in [false, true]:
		await key(driver, KEY_CTRL, true)
		if repeated:
			await key(driver, KEY_CTRL, true)
		await key(driver, KEY_S, true)
		await key(driver, KEY_S, false)
		await key(driver, KEY_CTRL, false)
		await key(driver, KEY_S, true)
		await key(driver, KEY_S, false)
		check(key_only(probe, KEY_S) == [
			[KEY_S, KEY_S, true, 1, true, true, false],
			[KEY_S, KEY_S, false, 1, false, false, false],
			[KEY_S, KEY_S, true, 0, false, false, false],
			[KEY_S, KEY_S, false, 0, false, false, false],
		], "Ctrl+S, S release, and plain S after Ctrl release; repeated = " + str(repeated))
		var ctrl := key_only(probe, KEY_CTRL)
		check(ctrl.size() == (3 if repeated else 2)
			and ctrl[0].slice(0, 4) == [KEY_CTRL, KEY_CTRL, true, 1]
			and ctrl[-1].slice(0, 4) == [KEY_CTRL, KEY_CTRL, false, 0],
			"Ctrl press/release flags and retained original repeat events")
		probe.events.clear()

	for modifier in [KEY_CTRL, KEY_SHIFT, KEY_ALT, KEY_META]:
		await key(driver, modifier, true)
	await key(driver, KEY_S, true)
	await key(driver, KEY_S, false)
	for modifier in [KEY_META, KEY_ALT, KEY_SHIFT, KEY_CTRL]:
		await key(driver, modifier, false)
	check(key_only(probe, KEY_S) == [
		[KEY_S, KEY_S, true, 15, false, false, true],
		[KEY_S, KEY_S, false, 15, false, false, false],
	], "all four modifiers")
	probe.events.clear()

	await key(driver, KEY_CTRL, true)
	await key(driver, KEY_S, true)
	probe.events.clear()
	driver.captures = Clock.new()
	driver.finish(true)
	Input.flush_buffered_events()
	check(driver.held_keys.is_empty() and probe.events == [
		[KEY_CTRL, KEY_CTRL, false, 0, false, false, false],
		[KEY_S, KEY_S, false, 0, false, false, false],
	], "finish restores both logical and physical held keys")
	if failures == 0:
		print("keyboard_chord_fixture_ok: 5 cases")
	quit(1 if failures > 0 else 0)
