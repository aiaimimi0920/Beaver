extends SceneTree

# Opt-in isolated GPU proof. Stage picking.gd and box_picking.gd under beaver_live_preview/.
const Picking = preload("res://beaver_live_preview/picking.gd")
const BoxPicking = preload("res://beaver_live_preview/box_picking.gd")
const GRID_SIDE := 100
const CENTER := {"x": 0.47, "y": 0.47, "width": 0.06, "height": 0.06}
const EMPTY := {"x": 0.62, "y": 0.45, "width": 0.035, "height": 0.025}
const LEFT := {"x": 0.12, "y": 0.41, "width": 0.065, "height": 0.13}

func _initialize() -> void:
	call_deferred("verify")

func vivid(color: Color) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	material.albedo_color = color
	return material

func asset(parent: Node3D, label: String, geometry: Mesh, center: Vector3, color: Color) -> void:
	var instance := MeshInstance3D.new()
	instance.name = label
	instance.mesh = geometry
	instance.material_override = vivid(color)
	instance.position = center
	parent.add_child(instance)

func grid() -> ArrayMesh:
	var row := GRID_SIDE + 1
	var verts := PackedVector3Array()
	verts.resize(row * row)
	for y in row:
		for x in row:
			verts[y * row + x] = Vector3(float(x) / GRID_SIDE, float(y) / GRID_SIDE, 0)
	var indices := PackedInt32Array()
	indices.resize(GRID_SIDE * GRID_SIDE * 6)
	var k := 0
	for y in GRID_SIDE:
		for x in GRID_SIDE:
			var i := y * row + x
			indices[k] = i
			indices[k + 1] = i + row
			indices[k + 2] = i + 1
			indices[k + 3] = i + 1
			indices[k + 4] = i + row
			indices[k + 5] = i + row + 1
			k += 6
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh

func make_scene() -> Camera3D:
	root.size = Vector2i(640, 360)
	var authored := Node3D.new()
	root.add_child(authored)
	current_scene = authored
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.position = Vector3(0, 0, 6)
	camera.size = 4.0
	camera.near = 0.3
	camera.far = 10.0
	authored.add_child(camera)
	camera.make_current()
	var detail := grid()
	asset(authored, "LeftDetail", detail, Vector3(-2.6, -0.5, 0), Color.YELLOW)
	asset(authored, "RightDetail", detail, Vector3(1.6, -0.5, 0), Color.BLUE)
	asset(authored, "TopDetail", detail, Vector3(-0.5, 0.85, 0), Color.CYAN)
	asset(authored, "BottomDetail", detail, Vector3(-0.5, -1.85, 0), Color.MAGENTA)
	var cube := BoxMesh.new()
	cube.size = Vector3(0.26, 0.18, 0.08)
	asset(authored, "FrontSubject", cube, Vector3(0, 0, 0.5), Color.LIME)
	asset(authored, "OccludedSubject", cube, Vector3.ZERO, Color.RED)
	asset(authored, "BeforeNearPlane", cube, Vector3(0, 0, 5.96), Color.RED)
	asset(authored, "BeyondFarPlane", cube, Vector3(0, 0, -4.5), Color.RED)
	return camera

func projection_controls() -> bool:
	# The ROI is NDC [-.25,.25]²; one polygon crosses it without any
	# original vertex inside, while exact boundary/corner contact is included.
	var rect := {"x": .375, "y": .375, "width": .25, "height": .25}
	var samples: Array[Dictionary] = [
		{"path":"Crosses", "faces":PackedVector3Array([Vector3(-.7,-.1,0), Vector3(.7,-.1,0), Vector3(0,.9,0)])},
		{"path":"BoundaryOnly", "faces":PackedVector3Array([Vector3(-.5,0,0), Vector3(-.25,0,0), Vector3(-.25,.1,0)])},
		{"path":"RepeatedCorner", "faces":PackedVector3Array([Vector3(.25,.25,1),Vector3(.25,.25,1),Vector3(.25,.25,1)])},
		{"path":"Outside", "faces":PackedVector3Array([Vector3(-.51,0,0),Vector3(-.26,0,0),Vector3(-.26,.1,0)])},
		{"path":"BeyondFar", "faces":PackedVector3Array([Vector3(0,0,1.01),Vector3(.05,0,1.03),Vector3(0,.05,1.02)])},
		{"path":"PartialThenOutside", "faces":PackedVector3Array([Vector3(-.7,1,0),Vector3(.7,1,0),Vector3(0,.9,0)])},
	]
	var receipt := BoxPicking.select(samples, Projection(), rect)
	if receipt.nodePaths != ["Crosses", "BoundaryOnly", "RepeatedCorner"] or receipt.truncated:
		return false
	var center_triangle := PackedVector3Array([Vector3(0, 0, 0), Vector3(.1, 0, 0), Vector3(0, .1, 0)])
	var capped: Array[Dictionary] = [{"path": "界".repeat(1366), "faces": center_triangle}]
	var expected: Array[String] = []
	for index in 34:
		var path := "Mesh_%02d" % index
		capped.append({"path": path, "faces": center_triangle})
		if index < 32:
			expected.append(path)
	var limit := BoxPicking.select(capped, Projection(), rect)
	return limit.truncated and limit.nodePaths == expected

func verify() -> void:
	var camera := make_scene()
	await process_frame
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var pixel := image.get_pixelv(image.get_size() / 2)
	var picker := Picking.new()
	var frozen_receipt := picker.freeze(current_scene, camera)
	var point := picker.pick({"x": 0.5, "y": 0.5})
	var center := picker.pick_box(CENTER)
	var empty := picker.pick_box(EMPTY)
	var left := picker.pick_box(LEFT)
	var controls := projection_controls()
	var passed: bool = (
		frozen_receipt.triangles == 80048 and frozen_receipt.skipped == 0
		and pixel.g > 0.9 and pixel.r < 0.1 and point.hit is Dictionary
		and point.hit.nodePath == "FrontSubject"
		and center.nodePaths == ["FrontSubject", "OccludedSubject"] and not center.truncated
		and empty.nodePaths == [] and not empty.truncated
		and left.nodePaths == ["LeftDetail"] and not left.truncated and controls
	)
	if passed:
		print("live_pick_box_clip_fixture_ok: 80048 triangles, through selection, exact boundaries")
	else:
		printerr("Box clipping receipt changed: ", frozen_receipt, " ", pixel, " ", point.hit, " ",
			center.nodePaths, " ", empty.nodePaths, " ", left.nodePaths, " ", controls)
	quit(0 if passed else 1)
