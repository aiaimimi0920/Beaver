extends RefCounted
## Optical acceptance for the real, isolated review scene. No edits to either source.

var folder: String


func click_at(control: Control) -> void:
	var viewport := control.get_viewport()
	var center := control.get_global_rect().get_center()
	var move := InputEventMouseMotion.new()
	move.position = center
	viewport.push_input(move, true)
	for pressed in [true, false]:
		var click := InputEventMouseButton.new()
		click.position = center
		click.button_index = MOUSE_BUTTON_LEFT
		click.pressed = pressed
		viewport.push_input(click, true)


func snapshot(app: Control, tag: String) -> void:
	for frame in 4:
		await RenderingServer.frame_post_draw
	var pic := app.get_viewport().get_texture().get_image()
	assert(pic and not pic.is_empty())
	assert(app.angles[-1].get_global_rect().end.x <= app.size.x)
	assert(app.materials[-1].get_global_rect().end.x <= app.size.x)
	assert(not app.angles[-1].get_global_rect().intersects(app.materials[0].get_global_rect()))
	assert(app.note.get_global_rect().end.x <= app.size.x)
	var saved := pic.save_png(folder.path_join(tag + ".png"))
	assert(saved == OK)
	for card in app.cards:
		if not card.frame.visible:
			continue
		var left = card.panes[0]
		var right = card.panes[1]
		assert(left.size.x > 150 and absf(left.size.x - right.size.x) <= 1)
		if app.taper:
			assert(left.size == right.size)
			assert(left._vp.size == right._vp.size)
		assert(left.camera.position == right.camera.position)
		assert(is_equal_approx(left.camera.size, right.camera.size))
		assert(is_equal_approx(left.camera.far, right.camera.far))
		assert(left.pivot.rotation_degrees.is_equal_approx(right.pivot.rotation_degrees))
		for pane in card.panes:
			var model = pane.actor.meshes[1] if pane.actor else pane.face
			if pane == right and app.other == 2:
				assert(model.mesh.get_blend_shape_count() == 0 and not pane.actor)
				continue
			assert((pane.actor != null) == (app.mode in [3, 5]))
			if pane.actor:
				assert(pane.actor.meshes[2].visible == (app.mode == 5))
				assert(not pane.actor.meshes[0].visible)
			for key in ["MouthOpen", "blink.L", "blink.R"]:
				var expected: float = app.mouth.value if key == "MouthOpen" else app.blink.value
				var actual: float = model.get_blend_shape_value(model.find_blend_shape_by_name(key))
				assert(is_equal_approx(expected * 0.01, actual))
	print("REVIEW_SNAPSHOT ", tag, " mode=", app.mode, " other=", app.other, " size=", app.size)


func ribbons(app: Control) -> void:
	assert(app.other == 1 and not app.mark.button_pressed and app.mode == 3)
	assert(app.rotation_xy == Vector2(-53.4, -18.68) and app.blink.value == 0)
	await snapshot(app, "loft_before_after")
	click_at(app.sources[0])
	await snapshot(app, "loft_silver")
	click_at(app.materials[0])
	await snapshot(app, "loft_clay")
	click_at(app.sources[1])
	click_at(app.materials[1])
	click_at(app.angles[11])
	assert(app.view == 11 and app.zoom > 1)
	app.mouth.value = 100
	await snapshot(app, "brow_courses")
	app.mouth.value = 0
	click_at(app.angles[12])
	assert(app.view == 12 and app.rotation_xy == Vector2(90, 0))
	await snapshot(app, "side_courses")
	click_at(app.mark)
	assert(app.mark.button_pressed and app.note.text.contains("非逐点位移"))
	await snapshot(app, "support")
	click_at(app.mark)
	app.blink.value = 100
	app.pan = Vector2(0, -0.15)
	app.zoom = 3.1
	app._aim()
	await snapshot(app, "outer_blink")
	click_at(app.angles[9])
	await snapshot(app, "jaw_turn")


func lower_face(app: Control) -> void:
	assert(app.other == 1 and not app.mark.button_pressed and app.mode == 1)
	assert(app.view == app.LIP and app.zoom > 2 and app.mouth.value == 0)
	assert(app.rotation_xy == Vector2(4.31332, -24.12791))
	await snapshot(app, "lip_before_after")
	app.mouth.value = 50
	await snapshot(app, "lip_half")
	app.mouth.value = 100
	await snapshot(app, "lip_open")
	click_at(app.materials[3])
	await snapshot(app, "lip_open_npr")
	app.mouth.value = 0
	click_at(app.materials[1])
	click_at(app.angles[app.SOLE])
	assert(app.view == app.SOLE and app.rotation_xy == Vector2(3.96935, -81.70799))
	await snapshot(app, "sole_before_after")
	app.mouth.value = 100
	await snapshot(app, "sole_open")
	app.mouth.value = 0
	# Check the transferred sharp run in raking light, independently of
	# the overlay, the geometry-only normals and the production material.
	app.light.value = -69
	click_at(app.materials[4])
	await snapshot(app, "sole_normals")
	click_at(app.materials[0])
	await snapshot(app, "sole_clay")
	click_at(app.materials[1])
	app.light.value = 32
	click_at(app.sources[0])
	await snapshot(app, "sole_silver")
	click_at(app.angles[app.LIP])
	await snapshot(app, "lip_silver")
	click_at(app.sources[1])
	click_at(app.mark)
	assert(app.mark.button_pressed and app.note.text.contains("非逐点位移"))
	await snapshot(app, "support")
	click_at(app.mark)
	click_at(app.materials[0])
	await snapshot(app, "lip_clay")
	click_at(app.angles[9])
	click_at(app.materials[1])
	await snapshot(app, "jaw_turn")
	click_at(app.angles[12])
	app.mouth.value = 100
	await snapshot(app, "side_open")
	app.mouth.value = 0
	click_at(app.angles[app.LIP])


func rear_profiles(app: Control) -> void:
	# Keep the same zoom, light and pitch on both ears. The reverse
	# silhouette must stay clean on either side of the preset, too.
	for ear in ["left", "right"]:
		var sign_x := 1 if ear == "left" else -1
		assert(app.rotation_xy == Vector2(123 * sign_x, -5))
		for yaw in [118, 123, 127]:
			app.rotation_xy = Vector2(yaw * sign_x, -5)
			app._aim()
			var tag := "ear_back_%s_%d_npr" % [ear, yaw]
			await snapshot(app, "ear_back_npr" if ear == "left" and yaw == 123 else tag)
		click_at(app.angles[app.EAR.BACK])
		click_at(app.swap_ear)
	assert(app.rotation_xy == Vector2(123, -5))


func cap_views(app: Control) -> void:
	if app.taper:
		assert(app.other == 1 and app.view == app.EAR.TAPER and app.mode == 0)
		assert(app.rotation_xy == Vector2(-90, 0) and is_equal_approx(app.zoom, 6.15))
		await snapshot(app, "taper_detail")
		click_at(app.materials[1])
		click_at(app.angles[app.EAR.SIDE])
	assert(app.other == 1 and app.view == app.EAR.SIDE and app.mode == 1)
	assert(app.rotation_xy == Vector2(-90, 0) and not app.mark.button_pressed)
	click_at(app.mark)
	await snapshot(app, "caps_support")
	click_at(app.mark)
	for side in ["right", "left"]:
		var sign_x := -1 if side == "right" else 1
		var shots := [
			[app.EAR.SIDE, "profile", 90, 0],
			[app.EAR.UPPER, "upper", 90, 0],
			[app.EAR.LOWER, "lower", 90, 0],
			[app.EAR.LOBE_FRONT, "front", 0, 0],
			[app.EAR.CREST, "crest", 54, 6],
			[app.EAR.LOBE, "lobe", 48, -9],
		]
		if app.taper:
			shots.append([app.EAR.TAPER, "taper", 90, 0])
		for shot in shots:
			click_at(app.angles[shot[0]])
			assert(app.view == shot[0] and app.rotation_xy == Vector2(sign_x * shot[2], shot[3]))
			var stem := "caps_%s_%s" % [side, shot[1]]
			click_at(app.materials[1])
			await snapshot(app, stem)
			click_at(app.sources[0])
			await snapshot(app, stem + "_silver")
			var full_ear: bool = app.taper and shot[0] in [app.EAR.TAPER, app.EAR.SIDE]
			if full_ear or shot[0] in [app.EAR.UPPER, app.EAR.LOWER, app.EAR.LOBE_FRONT]:
				assert(app.zoom > 9 or full_ear)
				if shot[0] == app.EAR.LOBE_FRONT:
					# Both sides have zero yaw. Check that the selected ear,
					# not just the camera label, changed in both panes.
					for pane in app.cards[0].panes:
						assert(pane.camera.position.x * sign_x < -0.3)
				click_at(app.materials[0])
				await snapshot(app, stem + "_silver_clay")
				click_at(app.sources[1])
				await snapshot(app, stem + "_clay")
				if shot[0] == app.EAR.TAPER:
					for lamp in [-61, 61]:
						app.light.value = lamp * -sign_x
						await snapshot(app, stem + "_light_" + str(lamp))
					app.light.value = 32
				click_at(app.materials[3])
				await snapshot(app, stem + "_npr")
			else:
				click_at(app.sources[1])
		click_at(app.swap_ear)
	click_at(app.materials[0])
	click_at(app.angles[app.EAR.OBLIQUE])


func ears(app: Control) -> void:
	if app.contour:
		await preload("res://verify_contour.gd").new().run(self, app)
	if app.caps:
		await cap_views(app)
	if app.lobe:
		assert(app.view == app.EAR.RETURN and app.rotation_xy == Vector2(-135, 0))
		assert(app.other == 1 and app.mode == 0 and app.zoom > 5)
		click_at(app.angles[app.EAR.OBLIQUE])
	assert(app.other == 1 and app.view == app.EAR.OBLIQUE and app.mode == 0)
	assert(not app.mark.button_pressed and app.zoom > 3)
	var pane = app.cards[0].panes[0]
	assert(pane.camera.far < 4 and pane.camera.position.x > 0)
	await snapshot(app, "ear_before_after")
	click_at(app.materials[1])
	var has_chart: bool = app.entries[1].ear_edges == "quads"
	assert(app.note.text.contains("各自来源格" if has_chart else "实际三角面"))
	await snapshot(app, "ear_cage")
	click_at(app.mark)
	assert(app.mark.button_pressed and app.note.text.contains("非逐点位移"))
	await snapshot(app, "ear_support")
	click_at(app.mark)
	click_at(app.materials[2])
	await snapshot(app, "ear_triangles")
	click_at(app.materials[0])
	click_at(app.angles[app.EAR.ABOVE])
	assert(app.rotation_xy == Vector2(-65, 15))
	await snapshot(app, "ear_above")
	click_at(app.angles[app.EAR.BELOW])
	assert(app.rotation_xy == Vector2(-65, -15))
	await snapshot(app, "ear_below")
	click_at(app.angles[app.EAR.RETURN])
	assert(app.rotation_xy == Vector2(-135, 0) and app.zoom > 5)
	await snapshot(app, "ear_return")
	if app.lobe or app.caps:
		click_at(app.materials[1])
		click_at(app.mark)
		await snapshot(app, "ear_return_support")
		click_at(app.mark)
		click_at(app.materials[3])
		await snapshot(app, "ear_return_npr")
		click_at(app.swap_ear)
		assert(app.rotation_xy == Vector2(135, 0))
		await snapshot(app, "ear_return_left_npr")
		click_at(app.materials[0])
		await snapshot(app, "ear_return_left")
		click_at(app.swap_ear)
	click_at(app.materials[4])
	app.light.value = 61
	await snapshot(app, "ear_return_normals")
	app.light.value = 32
	click_at(app.angles[app.EAR.CREST])
	assert(app.zoom > 5)
	click_at(app.materials[1])
	await snapshot(app, "ear_crest")
	click_at(app.angles[app.EAR.LOBE])
	app.mouth.value = 100
	app.blink.value = 100
	await snapshot(app, "ear_lobe_open")
	click_at(app.materials[4])
	app.light.value = -61
	await snapshot(app, "ear_lobe_normals")
	app.light.value = 32
	app.mouth.value = 0
	app.blink.value = 0
	click_at(app.materials[0])
	click_at(app.angles[app.EAR.SIDE])
	await snapshot(app, "ear_profile")
	click_at(app.materials[3])
	assert(app.rotation_xy == Vector2(-90, 0))
	await snapshot(app, "ear_profile_npr")
	# Past profile the near ear can reveal the underside and its outline.
	app.rotation_xy = Vector2(-100, 0)
	app._aim()
	await snapshot(app, "ear_turn_npr")
	click_at(app.angles[app.EAR.SIDE])
	var x: float = pane.camera.position.x
	click_at(app.swap_ear)
	assert(app.ear.sign_x < 0 and is_equal_approx(pane.camera.position.x, -x))
	assert(app.rotation_xy == Vector2(90, 0))
	await snapshot(app, "ear_left_npr")
	click_at(app.materials[0])
	await snapshot(app, "ear_left")
	click_at(app.angles[app.EAR.BACK])
	await snapshot(app, "ear_back")
	click_at(app.materials[3])
	await rear_profiles(app)
	click_at(app.materials[1])
	await snapshot(app, "ear_back_cage")
	click_at(app.swap_ear)
	click_at(app.sources[0])
	click_at(app.angles[app.EAR.OBLIQUE])
	await snapshot(app, "ear_silver_cage")
	click_at(app.materials[0])
	await snapshot(app, "ear_silver")
	click_at(app.angles[app.EAR.SIDE])
	await snapshot(app, "ear_silver_profile")
	click_at(app.angles[app.EAR.BACK])
	await snapshot(app, "ear_silver_back")
	# Check the lowest rear support at the strongest oblique angle too,
	# without shifting the camera to hide the difference in attachment.
	app.rotation_xy = Vector2(-135, 0)
	app._aim()
	await snapshot(app, "ear_silver_return")
	click_at(app.angles[app.EAR.ABOVE])
	await snapshot(app, "ear_silver_above")
	click_at(app.angles[app.EAR.BELOW])
	await snapshot(app, "ear_silver_below")
	click_at(app.angles[app.EAR.RETURN])
	await snapshot(app, "ear_silver_joint")
	click_at(app.swap_ear)
	assert(app.rotation_xy == Vector2(135, 0))
	await snapshot(app, "ear_silver_joint_left")
	click_at(app.swap_ear)
	click_at(app.angles[app.EAR.LOBE])
	await snapshot(app, "ear_silver_lobe")
	click_at(app.angles[app.EAR.CREST])
	await snapshot(app, "ear_silver_crest")
	click_at(app.sources[1])
	click_at(app.angles[app.EAR.OBLIQUE])
	click_at(app.materials[3])
	await snapshot(app, "ear_npr")
	click_at(app.angles[app.EAR.FRONT])
	click_at(app.materials[5])
	assert(app.mark.disabled and app.mode == 5)
	await snapshot(app, "ear_hair")
	click_at(app.angles[1])
	assert(pane.camera.far > 40)
	await snapshot(app, "front_hair")
	click_at(app.angles[app.EAR.OBLIQUE])
	click_at(app.materials[0])


func run(app: Control) -> void:
	folder = OS.get_cmdline_user_args()[-1]
	assert(folder.is_absolute_path() and not DirAccess.dir_exists_absolute(folder))
	var error := DirAccess.make_dir_absolute(folder)
	assert(error == OK)
	assert(app.other == 2 and app.meshes.size() == 3 and app.cards.size() == 4)
	if app.contour:
		assert(app.mode == 0 and app.overview == [1, 21, 9, 19])
		assert(not app.hide_ears.button_pressed)
		click_at(app.materials[1])
	elif app.taper:
		assert(app.mode == 1 and app.overview == [9, 20, 12, 19])
	elif app.caps:
		assert(app.mode == 1 and app.overview == [9, 8, 17, 18])
	elif app.pinna:
		assert(app.mode == 0 and app.overview == [1, 8, 9, 10])
		click_at(app.materials[1])
	await snapshot(app, "wire_grid")
	click_at(app.materials[4])
	assert(app.mode == 4)
	await snapshot(app, "normals")
	click_at(app.materials[0])
	await snapshot(app, "overview")
	var pane: Control = app.cards[1].panes[0]
	click_at(pane)
	assert(app.view == app.overview[1])
	await snapshot(app, "oblique")
	var right: Control = app.cards[0].panes[1]
	click_at(app.materials[1])
	await snapshot(app, "quads")
	for button in [MOUSE_BUTTON_MASK_LEFT, MOUSE_BUTTON_MASK_RIGHT]:
		var move := InputEventMouseMotion.new()
		move.relative = Vector2(-60, 25)
		move.button_mask = button
		right.gui_input.emit(move)
	var click := InputEventMouseButton.new()
	click.pressed = true
	click.button_index = MOUSE_BUTTON_WHEEL_UP
	click.position = right.size * 0.5
	right.gui_input.emit(click)
	assert(app.pan != Vector2.ZERO and app.rotation_xy != app._angle(app.view) and app.zoom > 1)
	app.materials[2].pressed.emit()
	await snapshot(app, "drag")
	app.angles[7].pressed.emit()
	await snapshot(app, "bottom")
	app._detail()
	if app.pinna:
		await ears(app)
	elif app.mentum:
		await lower_face(app)
	elif app.remeshed:
		await ribbons(app)
	else:
		assert(
			app.other == 1 and app.mark.button_pressed and app.mode == 1 and app.blink.value == 100
		)
		await snapshot(app, "nasal")
	var space := InputEventKey.new()
	space.keycode = KEY_SPACE
	space.pressed = true
	app.get_viewport().push_input(space, true)
	assert(app.holding and app.cards[0].panes[0].face.mesh == right.face.mesh)
	await snapshot(app, "previous")
	space.pressed = false
	app.get_viewport().push_input(space, true)
	assert(not app.holding and app.cards[0].panes[0].face.mesh != right.face.mesh)
	app.blink.value = 50
	app.mouth.value = 30
	await snapshot(app, "half")
	app.angles[1].pressed.emit()
	app.materials[3].pressed.emit()
	await snapshot(app, "material")
	app.sources[0].pressed.emit()
	app.blink.value = 0
	app.mouth.value = 0
	await snapshot(app, "reference")
	app.angles[0].pressed.emit()
	await snapshot(app, "render_grid")
	app._reset()
	assert(app.other == 2 and app.view == 0)
	assert(app.mode == (0 if app.contour or (app.pinna and not app.caps) else 1))
	assert(not app.contour or not app.hide_ears.button_pressed)
	await snapshot(app, "reset")
	await app._capture()
	assert(app.note.text.begins_with("已保存至"))
	print("STAGE_REVIEW_VERIFIED")
	app.get_tree().quit(0)
