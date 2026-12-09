extends Node3D

@export var channels := false

func _ready() -> void:
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 3.2
	camera.position = Vector3(0, 0, 8)
	add_child(camera)
	camera.make_current()
	var heavy := MeshInstance3D.new()
	heavy.name = "GeneratedDetailGrid"
	var mesh := ArrayMesh.new()
	var x_count := 420
	var y_count := 280
	var count := x_count * y_count * 6
	var vertices := PackedVector3Array()
	vertices.resize(count)
	var cursor := 0
	for y in y_count:
		for x in x_count:
			var a := Vector3(-3.30 + float(x) * 0.0035, -0.7 + float(y) * 0.005, 0.0)
			var b := a + Vector3(0, 0.005, 0)
			var c := a + Vector3(0.0035, 0, 0)
			var d := b + Vector3(0.0035, 0, 0)
			vertices[cursor] = a
			vertices[cursor + 1] = b
			vertices[cursor + 2] = c
			vertices[cursor + 3] = b
			vertices[cursor + 4] = d
			vertices[cursor + 5] = c
			cursor += 6
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	if channels:
		var normal := PackedVector3Array()
		normal.resize(count)
		normal.fill(Vector3(0, 0, 1))
		arrays[Mesh.ARRAY_NORMAL] = normal
		var uv := PackedVector2Array()
		uv.resize(count)
		arrays[Mesh.ARRAY_TEX_UV] = uv
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	heavy.mesh = mesh
	heavy.material_override = colored(Color(0.7, 0.17, 0.75))
	add_child(heavy)
	var center := MeshInstance3D.new()
	center.name = "VisibleCenter"
	var box := BoxMesh.new()
	box.size = Vector3(0.5, 0.5, 0.5)
	center.mesh = box
	center.material_override = colored(Color.LIME)
	add_child(center)

func colored(color: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = color
	return m
