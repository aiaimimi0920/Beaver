extends RefCounted
## Matched captures of the cheek silhouette and the posterior lobe attachment.


func visibility(app: Control, hidden: bool) -> void:
	assert(app.hide_ears.button_pressed == hidden)
	assert(app.note.text.contains("已隐藏双耳") == hidden)
	for card in app.cards:
		if card.frame.visible:
			for pane in card.panes:
				assert(pane.surface_material.get_shader_parameter("hide_ears") == hidden)


func key(app: Control, code: Key) -> void:
	for down in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.pressed = down
		app.get_viewport().push_input(event, true)


func rear(test: RefCounted, app: Control) -> void:
	assert(app.other == 1 and app.mode == 2 and not app.mark.button_pressed)
	assert(app.view == app.EAR.REVEAL and is_equal_approx(app.zoom, 1.8))
	visibility(app, false)
	for side in ["right", "left"]:
		assert(app.rotation_xy == Vector2(-123 if side == "right" else 123, -9))
		var stem := "reveal_" + str(side)
		for index in [1, 0]:
			test.click_at(app.sources[index])
			var name := stem if index == 1 else stem + "_silver"
			test.click_at(app.materials[2])
			await test.snapshot(app, name + "_tri")
			test.click_at(app.materials[0])
			await test.snapshot(app, name)
			test.click_at(app.hide_ears)
			visibility(app, true)
			await test.snapshot(app, name + "_skin")
			key(app, KEY_H)
			visibility(app, false)
			test.click_at(app.materials[1])
			await test.snapshot(app, name + "_quad")
		test.click_at(app.sources[1])
		test.click_at(app.materials[3])
		await test.snapshot(app, stem + "_npr")
		test.click_at(app.swap_ear)
	assert(app.rotation_xy == Vector2(-123, -9))


func front(test: RefCounted, app: Control) -> void:
	test.click_at(app.angles[1])
	test.click_at(app.materials[0])
	assert(app.rotation_xy == Vector2.ZERO and app.zoom == 1.0)
	for index in [1, 0]:
		test.click_at(app.sources[index])
		var stem := "contour_front" if index == 1 else "contour_silver"
		visibility(app, false)
		await test.snapshot(app, stem)
		test.click_at(app.hide_ears)
		visibility(app, true)
		await test.snapshot(app, stem + "_skin")
		test.click_at(app.materials[1])
		visibility(app, true)
		await test.snapshot(app, stem + "_quad")
		test.click_at(app.materials[4])
		visibility(app, true)
		await test.snapshot(app, stem + "_normals")
		test.click_at(app.materials[0])
		key(app, KEY_H)
	test.click_at(app.sources[1])
	test.click_at(app.mark)
	await test.snapshot(app, "contour_support")
	test.click_at(app.mark)
	test.click_at(app.hide_ears)
	app.blink.value = 100
	app.mouth.value = 100
	await test.snapshot(app, "contour_pose")
	app.blink.value = 0
	app.mouth.value = 0
	test.click_at(app.materials[3])
	visibility(app, false)
	await test.snapshot(app, "contour_npr")
	test.click_at(app.hide_ears)
	visibility(app, true)
	assert(app.mode == 0)
	test.click_at(app.materials[5])
	visibility(app, false)
	assert(app.mode == 5)


func run(test: RefCounted, app: Control) -> void:
	await rear(test, app)
	await front(test, app)
	key(app, KEY_H)
	visibility(app, true)
	test.click_at(app.angles[0])
	visibility(app, true)
	await test.snapshot(app, "contour_overview")
	app._reset()
	visibility(app, false)
	assert(app.view == 0 and app.mode == 0 and app.other == 2)
	test.click_at(app.angles[app.EAR.REVEAL])
	assert(app.rotation_xy == Vector2(-123, -9))
	test.click_at(app.sources[1])
	test.click_at(app.angles[app.EAR.TAPER])
