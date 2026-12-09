extends SceneTree

# Use a fresh temporary Godot project with isolated user data. Copy the actual
# driver and capture scripts beneath res://beaver_validation_runtime/.
# Run --headless --path <temporary> --script res://initial_saves_fixture.gd -- <case>.
# Valid cases exit 0. Rejected cases retain the actual visual runner's exit 2.
const Driver = preload("res://beaver_validation_runtime/driver.gd")
const Capture = preload("res://beaver_validation_runtime/capture.gd")
const PREFIX := "initial-save-fixture/"
const VALID := ["zero", "relative", "prefixed"]
const REJECTED := ["missing", "directory", "missing-prior", "invalid", "failed-publish"]


class FixtureDriver extends Driver:
	var executed := false

	func _ready() -> void:
		pass # Test the actual inherited _enter_tree without requiring a display.

	func execute_step(_step: Dictionary) -> String:
		executed = true
		return "Unexpected fixture replay"


func _initialize() -> void:
	call_deferred("verify")


func verify() -> void:
	var args := OS.get_cmdline_user_args()
	if not check(args.size() == 1 and (args[0] in VALID or args[0] in REJECTED), "unknown case"):
		return
	var mode := args[0]
	var source_root := "res://" + PREFIX
	var user_root := "user://" + PREFIX
	if not check(
		ProjectSettings.get_setting("application/config/use_custom_user_dir", false)
		and not DirAccess.dir_exists_absolute(source_root)
		and not DirAccess.dir_exists_absolute(user_root),
		"fixture requires fresh isolated directories"
	):
		return
	var relative := PREFIX + "seed.bin"
	var source := "res://" + relative
	var destination := "user://" + relative
	var declared := relative
	var expected := PackedByteArray()
	var prior := PackedByteArray([1, 19, 249, 7])
	var wants_prior := mode in ["missing-prior", "failed-publish"]
	var output := ProjectSettings.globalize_path(source_root.path_join("output"))
	if not check(DirAccess.make_dir_recursive_absolute(output) == OK, "cannot create fixture output"):
		return
	if mode in ["relative", "prefixed", "failed-publish", "invalid"]:
		expected.resize(131074) # Cross more than one native copy chunk.
		expected[0] = 255
		expected[65535] = 127
		expected[65536] = 1
		expected[-1] = 231
	if mode in VALID or mode in ["failed-publish", "invalid"]:
		if not check(write_file(source, expected), "cannot create fixture source"):
			return
	if mode == "directory" and not check(DirAccess.make_dir_absolute(source) == OK, "cannot create directory source"):
		return
	if mode == "prefixed":
		declared = "res://" + relative
	if mode == "invalid":
		declared = PREFIX + "nested/../seed.bin"
	if wants_prior:
		if not check(DirAccess.make_dir_recursive_absolute(user_root) == OK and write_file(destination, prior), "cannot prepare prior data"):
			return
	if mode == "failed-publish":
		if not check(OS.get_name() == "Windows" and FileAccess.set_read_only_attribute(destination, true) == OK, "fixture needs Windows read-only destination"):
			return
	var spec := FileAccess.open("res://beaver_validation_runtime/run.json", FileAccess.WRITE)
	if not check(spec != null, "cannot write fixture replay configuration"):
		return
	var written := spec.store_string(JSON.stringify({
		"config": {"width": 128, "height": 128, "locale": "en", "seed": 1, "fps": 30, "saves": [declared]},
		"output": output, "video": false, "steps": [{"id": "render", "kind": "capture"}],
	}))
	spec.close()
	if not check(written, "fixture replay configuration write failed"):
		return
	Driver.stage_initial_saves([declared])
	var driver := FixtureDriver.new()
	root.add_child(driver)
	if mode == "failed-publish":
		if not check(FileAccess.set_read_only_attribute(destination, false) == OK, "cannot restore fixture destination"):
			return
	if not check(not has_stage(user_root), "a staged save was left behind"):
		return
	if mode in VALID:
		if check(driver.record.error == "", "valid initial save rejected: " + driver.record.error) and check(
			FileAccess.file_exists(destination) and FileAccess.get_file_as_bytes(destination) == expected,
			"initial save bytes changed"
		):
			print("initial_saves_fixture_ok: ", mode)
			quit(0)
		return
	var expected_error := "Cannot read initial save: "
	if mode == "invalid":
		expected_error = "Invalid initial save path: "
	if mode == "failed-publish":
		expected_error = "Cannot prepare isolated save: "
	if not check(driver.record.error.begins_with(expected_error), "wrong seed failure: " + driver.record.error):
		return
	if wants_prior:
		if not check(FileAccess.get_file_as_bytes(destination) == prior, "prior save changed"):
			return
	elif not check(not FileAccess.file_exists(destination), "failed seed created an empty target"):
		return
	driver.captures = Capture.new(driver, driver.spec, driver.record)
	await driver.run_flow()
	var final: Variant = JSON.parse_string(FileAccess.get_file_as_string(output.path_join("record.json")))
	if check(
		not driver.executed and final is Dictionary and final.complete == false
		and final.completedSteps == 0 and final.evidence.is_empty() and final.error == driver.record.error,
		"failed seed published an incorrect replay result"
	):
		print("initial_saves_fixture_rejected: ", mode)


func write_file(path: String, data: PackedByteArray) -> bool:
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return false
	var saved := file.store_buffer(data)
	file.close()
	return saved


func has_stage(path: String) -> bool:
	if not DirAccess.dir_exists_absolute(path):
		return false
	for file in DirAccess.get_files_at(path):
		if file.begins_with(".beaver-save-"):
			return true
	return false


func check(condition: bool, detail: String) -> bool:
	if not condition:
		printerr(detail)
		quit(1)
	return condition
