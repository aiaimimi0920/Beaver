extends SceneTree

# Empty temporary project with the actual runtime files under beaver_validation_runtime/.
# Run --headless --path <temporary> --script res://capture_error_stop_fixture.gd.
const Driver = preload("res://beaver_validation_runtime/driver.gd")


class FixtureDriver extends Driver:
	var finished: Array[bool] = []

	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass

	func write_record() -> bool:
		return true

	func finish(success: bool) -> void:
		# Observe the actual run_flow decision without quitting between cases.
		finished.append(success)


class Actor extends Node:
	var reads := 0
	var ready_value := 1
	var eventual: int:
		get:
			reads += 1
			return 1 if reads >= 3 else 0


class FixtureCapture extends RefCounted:
	var driver: Node
	var failing_point: String
	var last_record_committed := false
	var attempts: Array[String] = []

	func _init(owner: Node, failure: String) -> void:
		driver = owner
		failing_point = failure

	func seconds() -> float:
		return float(Engine.get_process_frames()) / 30.0

	func capture(step: Dictionary, suffix: String) -> String:
		var point := str(step.id) + ":" + suffix
		attempts.append(point)
		last_record_committed = false
		if point == failing_point:
			driver.record.error = "first capture failed"
			return driver.record.error
		if point == "last:capture" and not failing_point.is_empty():
			driver.record.error = "later failure replaced first cause"
			return driver.record.error
		driver.record.evidence.append(point)
		last_record_committed = driver.write_record()
		return ""


func _initialize() -> void:
	call_deferred("verify")


func verify() -> void:
	var until_ready := {
		"id": "broken", "kind": "waitFor", "node": "/root/CaptureActor",
		"property": "ready_value", "equals": 1, "timeout": 4,
	}
	var until_eventual := until_ready.duplicate()
	until_eventual.property = "eventual"
	var pause := {"id": "broken", "kind": "wait", "frames": 3}
	var direct := {"id": "broken", "kind": "capture"}
	var cases: Array[Array] = [
		# label, failure point, input step, count finished before the failure
		["keyframe", "broken:keyframe", until_ready, 2],
		["wait sample", "broken:sample-0", pause, 1],
		["waitFor sample", "broken:waiting-0", until_eventual, 1],
		["direct", "broken:capture", direct, 1],
		["success", "", pause, 4],
	]
	var failures := 0
	for scenario in cases:
		var actor := Actor.new()
		actor.name = "CaptureActor"
		root.add_child(actor)
		var driver := FixtureDriver.new()
		var capture := FixtureCapture.new(driver, scenario[1])
		driver.captures = capture
		driver.spec = {
			"video": true, "config": {"fps": 30},
			"steps": [
				{"id": "first", "kind": "capture"}, scenario[2],
				{"id": "tail", "kind": "wait", "frames": 2}, {"id": "last", "kind": "capture"},
			],
		}
		root.add_child(driver)
		await driver.run_flow()
		var success: bool = scenario[1].is_empty()
		var points := ["first:capture", scenario[1]]
		var captured := ["first:capture"]
		var events := ["first", "broken"]
		var error := "Step broken: first capture failed"
		if success:
			points = [
				"first:capture", "broken:sample-0", "broken:keyframe",
				"tail:sample-0", "tail:keyframe", "last:capture",
			]
			captured = points
			events = ["first", "broken", "tail", "last"]
			error = ""
		if (
			driver.finished != [success]
			or driver.record.completedSteps != scenario[3]
			or driver.record.error != error
			or capture.attempts != points
			or driver.record.evidence != captured
			or driver.record.events.map(func(event: Dictionary) -> String: return event.step) != events
		):
			failures += 1
			printerr("Unexpected ", scenario[0], ": ", capture.attempts, " / ", driver.record.error)
		driver.free()
		actor.free()
	if failures == 0:
		print("capture_error_stop_fixture_ok: ", cases.size(), " cases")
	quit(1 if failures > 0 else 0)
