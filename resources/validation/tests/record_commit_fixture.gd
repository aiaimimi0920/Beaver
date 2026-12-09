extends SceneTree

# Windows headless CPU fixture. Use an empty temporary Godot project with the
# actual driver.gd and capture.gd under res://beaver_validation_runtime/.
# Run --headless --path <temporary> --script res://record_commit_fixture.gd.
const Driver = preload("res://beaver_validation_runtime/driver.gd")
const Capture = preload("res://beaver_validation_runtime/capture.gd")


class FixtureDriver extends Driver:
	var attempts: Array = []

	func _enter_tree() -> void:
		pass

	func _ready() -> void:
		pass

	func execute_step(step: Dictionary) -> String:
		if step.kind == "capture":
			return await captures.capture(step, "capture")
		if step.id == "retry":
			return await captures.capture(step, "sample-0")
		return ""

	func write_record() -> bool:
		var published := super.write_record()
		attempts.append([record.completedSteps, record.evidence.size(), record.complete, published])
		return published


class FixtureCapture extends Capture:
	var prior_unchanged_on_failure := false
	var restored_writable_target := false

	func _init(node: Node, config: Dictionary, result: Dictionary) -> void:
		super(node, config, result)

	func seconds() -> float:
		return float(record.evidence.size()) / 30.0

	func capture(step: Dictionary, suffix: String) -> String:
		last_record_committed = false
		var needs_retry: bool = step.id == "retry" and suffix == "keyframe"
		var path: String = spec.output + "/record.json"
		var prior := PackedByteArray()
		if needs_retry:
			prior = FileAccess.get_file_as_bytes(path)
			if prior.is_empty() or FileAccess.set_read_only_attribute(path, true) != OK:
				return "Cannot protect fixture's last record"
		var index: int = record.evidence.size()
		record.evidence.append({
			"file": "frame-%05d.png" % index,
			"point": str(step.id) + ":" + suffix,
			"start": seconds(), "end": seconds(), "references": [],
			"state": {"scene": "res://fixture.tscn", "step": step.id, "frame": index},
		})
		last_record_committed = owner_node.write_record()
		if needs_retry:
			prior_unchanged_on_failure = not last_record_committed and FileAccess.get_file_as_bytes(path) == prior
			restored_writable_target = FileAccess.set_read_only_attribute(path, false) == OK
		return ""


func _initialize() -> void:
	call_deferred("verify")


func verify() -> void:
	if OS.get_name() != "Windows":
		printerr("The fixture uses Windows read-only rename behavior")
		quit(2)
		return
	var output := ProjectSettings.globalize_path("res://").path_join("record-commit-fixture")
	if DirAccess.dir_exists_absolute(output) or DirAccess.make_dir_absolute(output) != OK:
		printerr("Expected a fresh fixture output directory")
		quit(1)
		return
	var driver := FixtureDriver.new()
	driver.spec = {
		"output": output, "video": true,
		"steps": [
			{"id": "first", "kind": "wait"},
			{"id": "explicit", "kind": "capture"},
			{"id": "retry", "kind": "wait"},
		],
	}
	var capture := FixtureCapture.new(driver, driver.spec, driver.record)
	driver.captures = capture
	root.add_child(driver)
	await driver.run_flow()
	var expected := [
		[1, 1, false, true], # first keyframe: only one successful publication
		[1, 2, false, true], [2, 2, false, true], # explicit capture, then new step progress
		[2, 3, false, true], # waiting sample still published immediately
		[3, 4, false, false], [3, 4, false, true], # same keyframe retries after rename conflict
		[3, 4, true, true], # final record is never suppressed
	]
	var actual := FileAccess.get_file_as_string(output.path_join("record.json"))
	if (
		driver.attempts != expected
		or not capture.prior_unchanged_on_failure
		or not capture.restored_writable_target
		or actual != JSON.stringify(driver.record)
		or not driver.record.complete
		or driver.record.events.size() != 3
	):
		printerr("Unexpected record commit behavior: ", driver.attempts)
		quit(1)
		return
	print("record_commit_fixture_ok: " + JSON.stringify(driver.attempts))
	quit(0)
