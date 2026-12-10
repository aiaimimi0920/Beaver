extends SceneTree

# Opt-in real GPU scene. Stage picking.gd and box_picking.gd at beaver_live_preview/.
# Large linked meshes use ordinary indexed native geometry with normals and UVs.

const Picking = preload("res://beaver_live_preview/picking.gd")
const CLONES := 24
const LARGE_WIDTH := 420
const LARGE_HEIGHT := 280

func _initialize() -> void:
	call_deferred("verify")

func vivid(color: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = color
	return m

func indexed_grid(width: int, height: int) -> Array:
	var columns := width + 1
	var count := columns * (height + 1)
	var positions := PackedVector3Array()
	var normals := PackedVector3Array()
	var uvs := PackedVector2Array()
	positions.resize(count)
	normals.resize(count)
	normals.fill(Vector3(0, 0, 1))
	uvs.resize(count)
	for y in height + 1:
		for x in columns:
			var i := y * columns + x
			positions[i] = Vector3(float(x) / width, float(y) / height, sin(float(x) * .102) * .02)
			uvs[i] = Vector2(float(x) / width, float(y) / height)
	var indices := PackedInt32Array()
	indices.resize(width * height * 6)
	var at := 0
	for y in height:
		for x in width:
			var i := y * columns + x
			indices[at] = i
			indices[at+1] = i + columns
			indices[at+2] = i + 1
			indices[at+3] = i + 1
			indices[at+4] = i + columns
			indices[at+5] = i + columns + 1
			at += 6
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = positions
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	return arrays

func asset(parent: Node3D, label: String, mesh: Mesh, location: Vector3, mat: Material) -> MeshInstance3D:
	var mesh_node := MeshInstance3D.new()
	mesh_node.name = label
	mesh_node.mesh = mesh
	mesh_node.position = location
	mesh_node.material_override = mat
	parent.add_child(mesh_node)
	return mesh_node


func verify_cache_scope(generated: ArrayMesh) -> bool:
	var records := Picking.OversizedMeshObservations.new()
	var original_connections := generated.changed.get_connections().size()
	records.remember(generated)
	var ok: bool = records.has_current(generated)
	ok = ok and generated.changed.get_connections().size() == original_connections + 1
	# Same topology, native changed signal: invalidate without any shape guess.
	generated.surface_set_material(0, vivid(Color.YELLOW))
	ok = ok and not records.has_current(generated)
	records.remember(generated)
	ok = ok and records.has_current(generated)
	# Godot clear_surfaces() changes topology before emitting any signal.
	generated.clear_surfaces()
	ok = ok and not records.has_current(generated)
	generated.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, indexed_grid(2, 2))
	ok = ok and not records.has_current(generated)
	records.release()
	ok = ok and generated.changed.get_connections().size() == original_connections
	print("shared_topology_epoch_receipt: released=", ok)
	return ok

func verify() -> void:
	root.size = Vector2i(640, 360)
	var authored := Node3D.new()
	root.add_child(authored)
	current_scene = authored
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 5.0
	camera.position = Vector3(0, 0, 8)
	authored.add_child(camera)
	camera.make_current()
	var generated := ArrayMesh.new()
	generated.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, indexed_grid(LARGE_WIDTH, LARGE_HEIGHT))
	var remote_mat := vivid(Color.DARK_ORANGE)
	var instances: Array[MeshInstance3D] = []
	for index in CLONES:
		instances.append(asset(authored, "SharedDetail_%02d" % index, generated, Vector3(25.0 + index * 0.04, 0, 0), remote_mat))
	# An override on one instance is not reusable across the others.
	var translucent := vivid(Color.RED)
	translucent.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	instances.front().material_override = translucent
	var object := BoxMesh.new()
	object.size = Vector3(0.7, 0.7, 0.35)
	asset(authored, "VisibleSubject", object, Vector3.ZERO, vivid(Color.LIME))
	await process_frame
	await RenderingServer.frame_post_draw
	var pixel := root.get_texture().get_image().get_pixel(320, 180)
	var picker := Picking.new()
	var baseline_connections := generated.changed.get_connections().size()
	var failed := false
	for repeat in 4:
		var frame := picker.freeze(authored, camera)
		var hit: Dictionary = picker.pick({"x":0.5,"y":0.5})
		var path: String = hit.hit.get("nodePath", "") if hit.hit is Dictionary else ""
		if (
			frame.skipped != CLONES or frame.triangles != 12 or path != "VisibleSubject"
			or pixel.g < 0.9 or generated.changed.get_connections().size() != baseline_connections
		):
			failed = true
			printerr("Frozen shared mesh changed a frame or leaked a watch: ", repeat)
	# Same resource object after a real reauthor, but a new freeze.
	if not verify_cache_scope(generated):
		failed = true
		printerr("Shared mesh cutoff survived a topology edit or leaked its signal")
	instances[1].position = Vector3(-0.5,-0.5,2)
	await process_frame
	await RenderingServer.frame_post_draw
	var after := picker.freeze(authored, camera)
	var after_hit: Dictionary = picker.pick({"x":.5,"y":.5})
	print("shared_geometry_reauthor_receipt: triangles=", after.triangles, " skipped=", after.skipped, " visible=", after_hit.hit.nodePath)
	if after.skipped != 1 or after.triangles != (CLONES - 1) * 8 + 12 or after_hit.hit.nodePath != "SharedDetail_01":
		failed = true
	if not failed:
		print("live_pick_shared_oversize_fixture_ok: caps, reauthor, and disconnected watches")
	quit(1 if failed else 0)
