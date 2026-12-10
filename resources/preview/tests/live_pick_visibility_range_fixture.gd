extends SceneTree

# Direct frozen point/box picks against actual GPU-rendered authored ranges.
# Stage picking.gd and box_picking.gd under beaver_live_preview/.

const Picking = preload("res://beaver_live_preview/picking.gd")

func _initialize() -> void:
	call_deferred("verify")

func mesh_offset(center: Vector3, dimensions: Vector3) -> ArrayMesh:
	var box := BoxMesh.new()
	box.size = dimensions
	var arrays := box.surface_get_arrays(0)
	var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	for index in vertices.size():
		vertices[index] += center
	arrays[Mesh.ARRAY_VERTEX] = vertices
	var result := ArrayMesh.new()
	result.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return result

func object(parent: Node3D, label: String, center: Vector3, dimensions: Vector3, color: Color) -> MeshInstance3D:
	var target := MeshInstance3D.new()
	target.mesh = mesh_offset(Vector3.ZERO, dimensions)
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	target.material_override = material
	target.name = label
	target.position = center
	parent.add_child(target)
	return target

func verify() -> void:
	root.size = Vector2i(480, 280)
	var scene := Node3D.new()
	root.add_child(scene)
	current_scene = scene
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 5.0
	camera.position = Vector3(0, 0, 8)
	scene.add_child(camera)
	camera.make_current()

	object(scene, "VisibleTarget", Vector3.ZERO, Vector3(2.2, 1.8, 0.6), Color.LIME)
	var detail := object(scene, "CloseDetail", Vector3(0, 0, 3), Vector3(1.4, 1.4, 0.6), Color.RED)
	object(detail, "AlwaysVisibleChild", Vector3(2.5, 0, 0), Vector3(0.6, 0.6, 0.6), Color.BLUE)
	var picker := Picking.new()
	var cases := [
		["too-close", 7.0, 0.0, 0.0, false],
		["too-far", 0.0, 4.0, 0.0, false],
		["within-range", 3.0, 6.0, 0.0, true],
		["equal-near", 5.0, 0.0, 0.0, true],
		["equal-far", 0.0, 5.0, 0.0, true],
		["off-origin-too-close", 4.0, 0.0, 2.0, false],
		["off-origin-visible", 0.0, 4.0, 2.0, true],
		["hysteresis-start", 0.0, 6.0, 0.0, true],
		["hysteresis-may-be-visible", 0.0, 4.0, 0.0, true, 2.0],
		["custom-instance-bounds-visible", 0.0, 4.0, 0.0, true],
		["custom-resource-bounds-visible", 0.0, 4.0, 0.0, true],
	]
	var failed := false
	for row in cases:
		if row[0] != "hysteresis-may-be-visible":
			detail.mesh = mesh_offset(Vector3(0, 0, row[3]), Vector3(1.4, 1.4, 0.6))
		detail.custom_aabb = AABB()
		var render_bounds := AABB(Vector3(-1.0, -1.0, 1.0), Vector3(2.0, 2.0, 2.0))
		if row[0] == "custom-instance-bounds-visible":
			detail.custom_aabb = render_bounds
		elif row[0] == "custom-resource-bounds-visible":
			(detail.mesh as ArrayMesh).custom_aabb = render_bounds
		detail.visibility_range_begin = row[1]
		detail.visibility_range_end = row[2]
		detail.visibility_range_end_margin = row[5] if row.size() > 5 else 0.0
		await process_frame
		await RenderingServer.frame_post_draw
		var image := root.get_texture().get_image()
		var pixel := image.get_pixelv(image.get_size() / 2)
		var frame := picker.freeze(scene, camera)
		var ray := picker.pick({"x": 0.5, "y": 0.5})
		var selected := picker.pick_box({"x": 0.46, "y":0.46,"width":0.08,"height":0.08})
		var child_world := (detail.get_child(0) as Node3D).global_position
		var child_px := camera.unproject_position(child_world)
		var child_ray := picker.pick({"x":child_px.x / image.get_width(), "y": child_px.y / image.get_height()})
		var ray_path: String = ray.hit.get("nodePath", "") if ray.hit is Dictionary else ""
		var child_path: String = child_ray.hit.get("nodePath", "") if child_ray.hit is Dictionary else ""
		var rendered: bool = pixel.r > 0.9 and pixel.g < 0.1
		var expected: bool = row[4]
		var ray_expected := "CloseDetail" if expected else "VisibleTarget"
		var selected_exact: bool = selected.nodePaths.has("VisibleTarget") and selected.nodePaths.has("CloseDetail") == expected
		print("visibility_pick_receipt: case=", row[0], " pixel=", pixel, " ray=", ray_path, " box=", selected.nodePaths, " child=", child_path, " triangles=", frame.triangles)
		if rendered != expected or ray_path != ray_expected or not selected_exact or child_path != "CloseDetail/AlwaysVisibleChild":
			failed = true
			printerr("visibility_pick_mismatch: ", row[0])
	if not failed:
		print("live_pick_visibility_range_fixture_ok: ", cases.size(), " rendered range cases")
	quit(1 if failed else 0)
