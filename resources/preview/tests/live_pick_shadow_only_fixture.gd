extends SceneTree

# Direct frozen ray/box geometry on an isolated real rendered scene.
# Stage picking.gd and box_picking.gd under beaver_live_preview/.

const Picking = preload("res://beaver_live_preview/picking.gd")
const SHADOW_ONLY := GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY

func _initialize() -> void:
	call_deferred("verify")

func object(parent: Node3D, label: String, center: Vector3, size: Vector3, color: Color) -> MeshInstance3D:
	var shape := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	shape.mesh = mesh
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	shape.material_override = material
	shape.name = label
	shape.position = center
	parent.add_child(shape)
	return shape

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
	var proxy := object(scene, "ShadowProxy", Vector3(0, 0, 3), Vector3(1.4, 1.4, 0.6), Color.RED)
	object(proxy, "VisibleChild", Vector3(2.5, 0, 0), Vector3(0.6, 0.6, 0.6), Color.BLUE)
	var picker := Picking.new()
	var failed := false

	for mode in [SHADOW_ONLY, GeometryInstance3D.SHADOW_CASTING_SETTING_ON, GeometryInstance3D.SHADOW_CASTING_SETTING_OFF, GeometryInstance3D.SHADOW_CASTING_SETTING_DOUBLE_SIDED]:
		proxy.cast_shadow = mode
		await process_frame
		await RenderingServer.frame_post_draw
		var image := root.get_texture().get_image()
		var pixel := image.get_pixelv(image.get_size() / 2)
		var frame := picker.freeze(scene, camera)
		var ray := picker.pick({"x": 0.5, "y": 0.5})
		var box := picker.pick_box({"x": 0.46, "y":0.46,"width":0.08,"height":0.08})
		var child_world := (proxy.get_child(0) as Node3D).global_position
		var child_px := camera.unproject_position(child_world)
		var child_ray := picker.pick({"x":child_px.x / image.get_width(), "y": child_px.y / image.get_height()})
		var visible := "VisibleTarget" if mode == SHADOW_ONLY else "ShadowProxy"
		var ray_path: String = ray.hit.get("nodePath", "") if ray.hit is Dictionary else ""
		var child_path: String = child_ray.hit.get("nodePath", "") if child_ray.hit is Dictionary else ""
		var actual_visible: bool = (pixel.g > 0.9 and pixel.r < 0.1) if mode == SHADOW_ONLY else (pixel.r > 0.9 and pixel.g < 0.1)
		var children_only := child_path == "ShadowProxy/VisibleChild"
		var box_exact: bool = box.nodePaths.has("VisibleTarget") and box.nodePaths.has("ShadowProxy") == (mode != SHADOW_ONLY)
		print("shadow_only_pick_receipt: mode=", mode, " pixel=", pixel, " ray=", ray_path, " box=", box.nodePaths, " child=", child_path, " triangles=", frame.triangles, " skipped=", frame.skipped)
		var expected_triangles := 24 if mode == SHADOW_ONLY else 36
		if (
			not actual_visible or ray_path != visible or not box_exact or not children_only
			or frame.triangles != expected_triangles or frame.skipped != 0
		):
			failed = true
			printerr("shadow_only_pick_mismatch: ", mode)
	if not failed:
		print("live_pick_shadow_only_fixture_ok: 4 casting modes, point/box and visible child")
	quit(1 if failed else 0)
