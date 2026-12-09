extends Node3D


func tint(color: Color, cull: int) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	material.cull_mode = cull as BaseMaterial3D.CullMode
	return material


func sample(label: String, x: float, y: float, facing_back: bool, cull: int, mirrored: bool) -> void:
	var plaque := MeshInstance3D.new()
	plaque.name = label + "Near"
	var quad := QuadMesh.new()
	quad.size = Vector2(1.20, 1.1)
	plaque.mesh = quad
	plaque.position = Vector3(x, y, 2)
	plaque.rotation.y = PI if facing_back else 0.0
	if mirrored:
		plaque.scale.x = -1.0
	plaque.material_override = tint(Color.RED, cull)
	add_child(plaque)

	var backing := MeshInstance3D.new()
	backing.name = label + "Far"
	var cube := BoxMesh.new()
	cube.size = Vector3(1.30, 1.2, 0.3)
	backing.mesh = cube
	backing.position = Vector3(x, y, 0)
	backing.material_override = tint(Color.LIME, BaseMaterial3D.CULL_BACK)
	add_child(backing)


func _ready() -> void:
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.keep_aspect = Camera3D.KEEP_HEIGHT
	camera.position = Vector3(0, 0, 8)
	camera.size = 4
	camera.environment = Environment.new()
	camera.environment.background_mode = Environment.BG_COLOR
	camera.environment.background_color = Color8(25, 30, 40)
	add_child(camera)
	camera.make_current()
	sample("FrontBackCull", -2.2, 1, false, BaseMaterial3D.CULL_BACK, false)
	sample("BackBackCull", 0, 1, true, BaseMaterial3D.CULL_BACK, false)
	sample("BackDoubleSide", 2.2, 1, true, BaseMaterial3D.CULL_DISABLED, false)
	sample("FrontFrontCull", -2.2, -1, false, BaseMaterial3D.CULL_FRONT, false)
	sample("MirrorFront", 0, -1, false, BaseMaterial3D.CULL_BACK, true)
	sample("MirrorBack", 2.2, -1, true, BaseMaterial3D.CULL_BACK, true)
	mixed_surfaces()


func patch_surface(mesh: ArrayMesh, x: float, cull: int, indexed_strip := false) -> void:
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array([
		Vector3(x - 0.55, -0.22, 2), Vector3(x - 0.55, 0.22, 2),
		Vector3(x + 0.55, 0.22, 2), Vector3(x + 0.55, -0.22, 2)
	])
	if indexed_strip:
		arrays[Mesh.ARRAY_INDEX] = PackedInt32Array([1, 0, 2, 3])
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLE_STRIP, arrays)
	else:
		arrays[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 2, 1, 0, 3, 2])
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	mesh.surface_set_material(mesh.get_surface_count() - 1, tint(Color.RED, cull))


func patch_backing(label: String, x: float) -> void:
	var backing := MeshInstance3D.new()
	backing.name = label
	var cube := BoxMesh.new()
	cube.size = Vector3(1.30, 0.5, 0.3)
	backing.mesh = cube
	backing.position = Vector3(x, 0, 0)
	backing.material_override = tint(Color.LIME, BaseMaterial3D.CULL_BACK)
	add_child(backing)


func mixed_surfaces() -> void:
	var mesh := ArrayMesh.new()
	patch_surface(mesh, -2.2, BaseMaterial3D.CULL_BACK)
	var line := []
	line.resize(Mesh.ARRAY_MAX)
	line[Mesh.ARRAY_VERTEX] = PackedVector3Array([Vector3(100, 1, 2), Vector3(100, -1, 2)])
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, line)
	patch_surface(mesh, 0.0, BaseMaterial3D.CULL_FRONT, true)
	patch_surface(mesh, 2.2, BaseMaterial3D.CULL_DISABLED)
	var mixed := MeshInstance3D.new()
	mixed.name = "MixedNear"
	mixed.mesh = mesh
	add_child(mixed)
	patch_backing("MixedLeftFar", -2.2)
	patch_backing("MixedCenterFar", 0.0)
	patch_backing("MixedRightFar", 2.2)
