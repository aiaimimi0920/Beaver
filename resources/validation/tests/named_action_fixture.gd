extends SceneTree

# Fresh temporary Godot project with the actual driver.gd and capture.gd
# beneath beaver_validation_runtime/. Run headless with --fixed-fps 30.
const Driver = preload("res://beaver_validation_runtime/driver.gd")
const ACTION := "fixture.named"
const BOUND := "fixture.bound"
const NEIGHBOR := "fixture.neighbor"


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


class Probe extends Node:
	var action_events: Array = []

	func _input(event: InputEvent) -> void:
		if not event is InputEventAction:
			return
		var transition := false
		if Input.has_method("is_action_just_pressed_by_event"):
			var edge := "is_action_just_pressed_by_event"
			if not event.pressed:
				edge = "is_action_just_released_by_event"
			transition = Input.call(edge, event.action, event)
		else:
			transition = (Input.is_action_just_pressed(event.action) if event.pressed
				else Input.is_action_just_released(event.action))
		action_events.append([
			str(event.action), event.pressed, transition, Input.is_action_pressed(event.action),
			Input.get_action_strength(event.action),
		])


var failures := 0


func _initialize() -> void:
	call_deferred("verify")


func check(condition: bool, label: String) -> void:
	if not condition:
		failures += 1
		printerr("Incorrect named replay: ", label)


func action(driver: FixtureDriver, name: String, pressed: bool) -> void:
	var error := await driver.execute_step({"kind": "action", "name": name, "pressed": pressed})
	check(error.is_empty(), error)


func key(driver: FixtureDriver, code: int, pressed: bool) -> void:
	var error := await driver.execute_step({"kind": "key", "code": code, "pressed": pressed})
	check(error.is_empty(), error)


func add_binding(name: String, code: int) -> void:
	InputMap.add_action(name)
	var binding := InputEventKey.new()
	binding.physical_keycode = code
	InputMap.action_add_event(name, binding)


func verify() -> void:
	var buffered := not OS.get_cmdline_user_args().has("unbuffered")
	Input.use_accumulated_input = buffered
	InputMap.add_action(ACTION)
	add_binding(BOUND, KEY_J)
	add_binding(NEIGHBOR, KEY_K)
	var driver := FixtureDriver.new()
	var probe := Probe.new()
	root.add_child(driver)
	root.add_child(probe)
	await process_frame

	await action(driver, ACTION, true)
	check(Input.is_action_pressed(ACTION), "held after named press")
	for _i in 3:
		await process_frame
	check(Input.is_action_pressed(ACTION) and not Input.is_action_just_pressed(ACTION),
		"holds beyond the edge frame")
	await action(driver, ACTION, true)
	await action(driver, ACTION, false)
	check(not Input.is_action_pressed(ACTION), "released after named release")
	await action(driver, ACTION, false)
	check(probe.action_events == [
		[ACTION, true, true, true, 1.0],
		[ACTION, true, false, true, 1.0],
		[ACTION, false, true, false, 0.0],
		[ACTION, false, false, false, 0.0],
	], "event attribution and state agree for both no-op repeats: " + str(probe.action_events))
	probe.action_events.clear()

	await key(driver, KEY_J, true)
	await key(driver, KEY_K, true)
	await action(driver, BOUND, true)
	await action(driver, BOUND, false)
	check(Input.is_action_pressed(BOUND) and Input.is_physical_key_pressed(KEY_J)
		and Input.is_action_pressed(NEIGHBOR), "named release leaves other binding/device states intact")
	check(probe.action_events == [
		[BOUND, true, false, true, 1.0],
		[BOUND, false, false, true, 1.0],
	], "held binding must not synthesize named edges: " + str(probe.action_events))
	await key(driver, KEY_J, false)
	await key(driver, KEY_K, false)
	check(not Input.is_action_pressed(BOUND) and not Input.is_action_pressed(NEIGHBOR),
		"normal key release still ends both holds")
	probe.action_events.clear()

	var missing := await driver.execute_step(
		{"kind": "action", "name": "fixture.missing", "pressed": true}
	)
	check(missing == "Unknown input action: fixture.missing" and probe.action_events.is_empty(),
		"unknown action stays a step error without input")
	await action(driver, ACTION, true)
	probe.action_events.clear()
	driver.captures = Clock.new()
	driver.finish(true)
	Input.flush_buffered_events()
	check(not Input.is_action_pressed(ACTION) and probe.action_events.is_empty(),
		"finish drops the remaining named state without a gameplay event")

	if failures == 0:
		print("named_action_fixture_ok: " + ("buffered" if buffered else "unbuffered"))
	quit(1 if failures > 0 else 0)