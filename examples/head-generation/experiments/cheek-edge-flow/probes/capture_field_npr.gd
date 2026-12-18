extends SceneTree
## Run only in an isolated copy of the head review project with fresh imports.
## -- BASE_DEFINITION CANDIDATE_DEFINITION NEW_OUTPUT_DIRECTORY [--turntable | --motion | --profile]
## -- DEFINITION NEW_OUTPUT_DIRECTORY --jaw-outline (paired diagnostic, same head)

const PANE = preload("res://showcase_extensions/head_compare_pane.gd")
const KEYS = ["MouthOpen", "blink.L", "blink.R"]
var panes := []
var out: String
var frames := []


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var args := OS.get_cmdline_user_args()
	var turntable := args.size() == 4 and args[3] == "--turntable"
	var motion := args.size() == 4 and args[3] == "--motion"
	var profile := args.size() == 4 and args[3] == "--profile"
	var outline := args.size() == 3 and args[2] == "--jaw-outline"
	if turntable or motion or profile:
		args = args.slice(0, 3)
	if outline:
		args = PackedStringArray([args[0], args[0], args[1]])
	if (
		args.size() != 3
		or (not outline and args[0] == args[1])
		or DirAccess.dir_exists_absolute(args[2])
	):
		quit(2)
		return
	out = args[2]
	if DirAccess.make_dir_recursive_absolute(out) != OK:
		quit(3)
		return
	var box := HBoxContainer.new()
	box.add_theme_constant_override("separation", 0)
	root.add_child(box)
	box.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for path in args.slice(0, 2):
		var pane = PANE.new()
		box.add_child(pane)
		if (
			not pane.configure(load(path), true)
			or not pane.supports_blinks()
			or pane.mouth_index < 0
		):
			push_error("Missing runtime role or morph: " + path)
			quit(4)
			return
		pane.drive_mouth = true
		panes.append(pane)
	await process_frame
	for i in 4:
		await RenderingServer.frame_post_draw
	if outline:
		if await capture_outline():
			save_frames()
	elif motion:
		if await capture_motion():
			save_frames()
	elif profile:
		if await capture_profile():
			save_frames()
	else:
		await capture_samples(turntable)


func capture_samples(turntable: bool) -> void:
	var poses := [Vector3.ZERO]
	for axis in 3:
		for step in range(1, 5):
			var weights := Vector3.ZERO
			weights[axis] = step / 4.0
			poses.append(weights)
	poses.append_array([Vector3.ONE, Vector3(1, 0.35, 0.85), Vector3.ONE * 0.5])
	for view in [
		Vector2.ZERO,
		Vector2(45, 0),
		Vector2(-45, 0),
		Vector2(90, 0),
		Vector2(-90, 0),
		Vector2(115, 0),
		Vector2(0, 35),
		Vector2(0, -35),
		Vector2(0, 82)
	]:
		for i in poses.size():
			if not await capture(
				"view_%d_%d_%02d" % [view.x, view.y, i], view, poses[i], 32.0, 1.08
			):
				return
	for i in 72:
		var t := TAU * i / 72
		var blink := maxf(0.0, 1.0 - absf(i - 36.0) / 5.0)
		var weights := Vector3(0.5 - 0.5 * cos(4 * t), blink, blink)
		if not await capture("light%03d" % i, Vector2(45, 0), weights, i * 5.0, 1.08):
			return
	for i in 3:
		if not await capture("game%d" % i, Vector2(i * 35, 0), poses[i * 7], 32.0, 3.2, true):
			return
	if not turntable or await capture_turntable():
		save_frames()


func capture_profile() -> bool:
	# Hold the camera still while the shadow boundary crosses the lateral cheek.
	for angle in [-90, -70, 70, 90]:
		for i in 72:
			var phase := TAU * i / 72.0
			var shut := maxf(0.0, 1.0 - absf(i - 36.0) / 6.0)
			var weights := Vector3(0.5 - 0.5 * cos(4 * phase), shut, shut)
			var tag := "profile_%d_%03d" % [angle, i]
			if not await capture(tag, Vector2(angle, 0), weights, i * 5.0, 1.08):
				return false
	return true


func capture_outline() -> bool:
	# Disable only the independent second pane's last pass, in memory.
	# Keep the normal production path and its SDF/shape readbacks in both.
	var lit = panes[0].actor.materials[1].next_pass
	var control = panes[1].actor.materials[1].next_pass
	if not lit or not control or lit == control or not lit.next_pass or not control.next_pass:
		quit(8)
		return false
	control.next_pass = null
	if not await capture_motion(true):
		return false
	for pitch in [-12, -6, 0, 6, 12]:
		for i in range(-36, 37):
			for j in 3:
				var view := Vector2(i * 0.5, pitch)
				var pose := Vector3(j * 0.5, 0, 0)
				var tag := "jaw_%d_%d_%d" % [pitch, i, j]
				if not await capture(tag, view, pose, 32.0, 1.18):
					return false
	if not lit.next_pass or control.next_pass:
		quit(9)
		return false
	return true


func capture_motion(near_jaw := false) -> bool:
	# Two profile passes; timed unilateral and simultaneous closures during speech.
	for i in 361:
		if near_jaw and abs(i - 90) > 12 and abs(i - 270) > 12:
			continue
		var phase := i * TAU / 360.0
		var view := Vector2(-90 * cos(phase), 15 * sin(phase * 2))
		var mouth := 0.5 - 0.5 * cos(phase * 10)
		var left := maxf(_blink(i, 68), _blink(i, 270))
		var right := maxf(_blink(i, 112), _blink(i, 270))
		var weights := Vector3(mouth, left, right)
		if not await capture("move%03d" % i, view, weights, i + 32.0, 1.18):
			return false
	return true


func _blink(frame: int, center: int) -> float:
	return 1.0 - smoothstep(2.0, 9.0, absf(frame - center))


func capture_turntable() -> bool:
	for angle in range(-90, 91, 10):
		var view := Vector2(angle, 0)
		for shot in ["neutral", "blink", "talk", "assembled"]:
			var full: bool = shot == "assembled"
			var weights := Vector3.ZERO
			if shot == "blink":
				weights = Vector3(0, 1, 1)
			elif shot == "talk":
				weights = Vector3(1, 0, 0)
			if not await capture(
				"%s_%d" % [shot, angle], view, weights, 32.0, 2.45 if full else 1.08, full
			):
				return false
	return true


func save_frames() -> void:
	var file := FileAccess.open(out + "/frames.json", FileAccess.WRITE)
	file.store_string(
		JSON.stringify(
			{"renderer": RenderingServer.get_current_rendering_method(), "frames": frames}, "  "
		)
	)
	file.close()
	print("FIELD_NPR_CAPTURE ", frames.size())
	quit()


func capture(
	tag: String, view: Vector2, weights: Vector3, yaw: float, zoom: float, full := false
) -> bool:
	var state := {
		"pitch": view.y,
		"yaw": view.x,
		"light": yaw,
		"zoom": zoom,
		"body": full,
		"hair": full,
		"mode": "render",
		"mouth": weights.x,
		"blink.L": weights.y,
		"blink.R": weights.z
	}
	for pane in panes:
		pane.apply_state(state)
	await process_frame
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var reads := []
	for pane in panes:
		var sdf: Dictionary = pane.sdf_control_state()
		var actual: Dictionary = pane.morph_state()
		var expected: String = pane.source_path.get_base_dir() + "/sdf/face_sdf360.png"
		if not (
			sdf.available
			and sdf.atlas_bound
			and sdf.enabled
			and sdf.render_material_active
			and sdf.atlas_path == expected
		):
			push_error("SDF mismatch: " + str(sdf))
			quit(5)
			return false
		for i in 3:
			if not is_equal_approx(actual[KEYS[i]], weights[i]):
				push_error("Unexpected morph: " + str(actual))
				quit(6)
				return false
		reads.append({"morph": actual, "sdf": sdf, "height": pane.source_face_height})
	var image := root.get_texture().get_image()
	if image.save_png(out + "/" + tag + ".png") != OK:
		quit(7)
		return false
	frames.append({"name": tag, "state": state, "reads": reads})
	return true
