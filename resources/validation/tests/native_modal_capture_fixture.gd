extends SceneTree

# In a fresh graphical project copy capture.gd below beaver_validation_runtime/.
# Use 320x180 fixed-fps and a fresh isolated user:// for each mode.
const Capture = preload("res://beaver_validation_runtime/capture.gd")
const MODES := ["native", "embedded", "auxiliary", "hidden", "peer", "third-window", "minimized", "closed"]
const DIAGNOSTIC := "主窗口的独立模态对话框不在截图中，请改用内嵌对话框后重试"

class Recorder extends ColorRect:
	var published := 0

	func write_record() -> bool:
		published += 1
		return true


func _initialize() -> void:
	call_deferred("verify")


func verify() -> void:
	var args := OS.get_cmdline_user_args()
	if not check(args.size() == 1 and args[0] in MODES, "unknown window case"):
		return
	var mode := args[0]
	root.gui_embed_subwindows = mode == "embedded"
	var project := Recorder.new()
	project.size = Vector2(root.size)
	project.color = Color.RED
	root.add_child(project)
	current_scene = project
	var output := "user://beaver-native-dialog-fixture"
	if not check(not DirAccess.dir_exists_absolute(output) and DirAccess.make_dir_absolute(output) == OK, "fixture requires fresh user data"):
		return
	var spec := {
		"output": output,
		"video": false,
		"config": {"width": 320, "height": 180, "fps": 30},
		"references": [],
	}
	var record := {"error": "", "evidence": []}
	var capture := Capture.new(project, spec, record)
	await process_frame
	var normal: String = await capture.capture({"id": "before"}, "capture")
	if not check(normal.is_empty() and project.published == 1 and record.evidence.size() == 1, "main window could not be captured"):
		return
	var first := output.path_join("frame-00000.png")
	var original := FileAccess.get_sha256(first)
	var hosting_node: Node = project
	if mode in ["peer", "third-window"]:
		var peer := Window.new()
		peer.unfocusable = true
		peer.visible = false
		peer.size = Vector2i(160, 120)
		peer.position = root.position + Vector2i(360, 0)
		project.add_child(peer)
		peer.show()
		if mode == "peer":
			hosting_node = peer

	var modal := Window.new()
	modal.visible = false
	modal.unfocusable = true
	modal.transient = true
	modal.exclusive = mode != "auxiliary"
	modal.size = Vector2i(120, 80)
	modal.position = Vector2i(40, 30) if mode == "embedded" else root.position + Vector2i(40, 30)
	hosting_node.add_child(modal)
	var marker := ColorRect.new()
	marker.size = Vector2(modal.size)
	marker.color = Color.GREEN
	modal.add_child(marker)
	if mode != "hidden":
		modal.show()
	if mode == "minimized":
		modal.mode = Window.MODE_MINIMIZED
	await process_frame
	await frame_complete()
	if not verify_window_fixture(modal, mode):
		return
	if mode == "third-window" and not check(
		DisplayServer.get_window_list().size() == 3 and modal.get_parent().get_window() == root,
		"third-window case must have a root-branch modal and a second native peer"
	):
		return
	if mode == "closed":
		modal.hide()
		await process_frame

	var error: String = await capture.capture({"id": "after"}, "capture")
	var second := output.path_join("frame-00001.png")
	if not check(FileAccess.get_sha256(first) == original, "first PNG changed"):
		return
	if mode == "native":
		if not check(
			error == DIAGNOSTIC and record.error == DIAGNOSTIC
			and record.evidence.size() == 1 and project.published == 1
			and not FileAccess.file_exists(second),
			"native root dialog masqueraded as complete evidence"
		):
			return
	else:
		var image := Image.load_from_file(second)
		var expected := Color.GREEN if mode == "embedded" else Color.RED
		if not check(
			error.is_empty() and record.evidence.size() == 2 and project.published == 2
			and image != null and image.get_pixel(80, 80).is_equal_approx(expected),
			"valid root capture changed: " + mode
		):
			return
	print("native_modal_capture_fixture_ok: ", mode)
	quit(0)


func frame_complete() -> void:
	await RenderingServer.frame_post_draw


func verify_window_fixture(modal: Window, mode: String) -> bool:
	if mode == "hidden":
		return check(not modal.visible, "hidden control opened unexpectedly")
	if mode == "embedded":
		return check(modal.visible and modal.is_embedded(), "dialog was not actually embedded")
	if not check(
		modal.visible and not modal.is_embedded() and modal.get_window_id() != root.get_window_id()
		and instance_from_id(DisplayServer.window_get_attached_instance_id(modal.get_window_id())) == modal,
		"dialog was not an actual separate window"
	):
		return false
	if mode == "minimized":
		return check(modal.mode == Window.MODE_MINIMIZED, "dialog did not minimize")
	var image := modal.get_texture().get_image()
	return check(
		image != null and not image.is_empty() and image.get_pixel(45, 45).is_equal_approx(Color.GREEN),
		"native dialog did not render its own green viewport"
	)


func check(ok: bool, message: String) -> bool:
	if not ok:
		printerr(message)
		quit(1)
	return ok
