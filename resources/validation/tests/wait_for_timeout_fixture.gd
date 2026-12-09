extends SceneTree

# Empty temporary project, actual driver/capture under beaver_validation_runtime/.
# Run --headless --path <temporary> --script res://wait_for_timeout_fixture.gd.
const Driver = preload("res://beaver_validation_runtime/driver.gd")
const TIMEOUT := "State wait timed out: /root/FixtureState:value"


class FixtureDriver extends Driver:
	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass # The fixture directly exercises the actual execute_step.


class Actor extends Node:
	var age := 0
	var changes_at := 0
	var stored := 0
	var observed := 0

	var value: int:
		get:
			observed += 1
			return stored

	func advance() -> void:
		age += 1
		if age == changes_at:
			stored = 9


class CountCapture extends RefCounted:
	var samples: Array[String] = []

	func capture(_step: Dictionary, suffix: String) -> String:
		samples.append(suffix)
		return ""


func _initialize() -> void:
	call_deferred("verify")


func verify() -> void:
	var driver := FixtureDriver.new()
	var actor := Actor.new()
	actor.name = "FixtureState"
	root.add_child(actor)
	root.add_child(driver)
	# label, frame budget, target update frame, video, elapsed frames, error, samples
	var cases: Array[Array] = [
		["already-ready", 3, 0, false, 0, "", []],
		["early-video", 3, 1, true, 1, "", ["waiting-0"]],
		["last-exact", 3, 3, false, 3, "", []],
		["one-frame-exact", 1, 1, false, 1, "", []],
		["last-exact-video", 3, 3, true, 3, "", ["waiting-0", "waiting-2"]],
		["one-frame-late", 3, 4, true, 3, TIMEOUT, ["waiting-0", "waiting-2"]],
		["unreached", 3, -1, false, 3, TIMEOUT, []],
	]
	var failed := false
	for scenario in cases:
		var capture := CountCapture.new()
		driver.spec = {"video": scenario[3], "config": {"fps": 2}}
		driver.captures = capture
		actor.age = 0
		actor.changes_at = scenario[2]
		actor.stored = 9 if actor.changes_at == 0 else 0
		actor.observed = 0
		# This listener runs before the driver's waiter on each real process frame.
		process_frame.connect(actor.advance)
		var error := await driver.execute_step({
			"kind": "waitFor", "node": "/root/FixtureState",
			"property": "value", "equals": 9, "timeout": scenario[1],
		})
		process_frame.disconnect(actor.advance)
		if (
			actor.age != scenario[4]
			or actor.observed != actor.age + 1
			or error != scenario[5]
			or capture.samples != scenario[6]
		):
			failed = true
			printerr("Unexpected waitFor outcome: ", scenario[0], ", frames=", actor.age,
				", observations=", actor.observed, ", error=", error, ", samples=", capture.samples)
	if not failed:
		print("wait_for_timeout_fixture_ok: ", cases.size(), " scopes")
	quit(1 if failed else 0)
