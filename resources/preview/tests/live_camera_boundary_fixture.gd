extends Node3D

@export var perspective := false

func marker(label: String, x: float, y: float, color: Color, view: Transform3D) -> void:
	var node := MeshInstance3D.new()
	node.name = label
	var box := BoxMesh.new()
	box.size = Vector3(0.66, 0.66, 0.4)
	node.mesh = box
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	node.material_override = material
	node.transform = Transform3D(
		view.basis, view.origin + view.basis.x * x + view.basis.y * y - view.basis.z * 8.0
	)
	add_child(node)

func _ready() -> void:
	var rig := Node3D.new()
	rig.name = "AuthorCameraRig"
	var rig_rotation := Basis.from_euler(Vector3(0.16, 0.29, -0.11))
	rig.transform = Transform3D(rig_rotation.scaled_local(Vector3(5.0, 1.8, 2.0)), Vector3(2, 1, 8))
	add_child(rig)
	var camera := Camera3D.new()
	camera.name = "AuthoredCamera"
	camera.projection = Camera3D.PROJECTION_PERSPECTIVE if perspective else Camera3D.PROJECTION_ORTHOGONAL
	camera.keep_aspect = Camera3D.KEEP_HEIGHT
	camera.size = 3.0
	camera.fov = 45.0
	camera.near = 0.16
	camera.far = 85.0
	camera.h_offset = 0.48
	camera.v_offset = -0.31
	camera.environment = Environment.new()
	camera.environment.background_mode = Environment.BG_COLOR
	camera.environment.background_color = Color8(20, 24, 30)
	rig.add_child(camera)
	camera.make_current()
	var view := camera.get_camera_transform()
	marker("StartRed", 0.0, 0.0, Color.RED, view)
	marker("IntendedGreen", 2.0, 1.0, Color.LIME, view)
	marker("InertReferenceCyan", -1.0, -1.0, Color.CYAN, view)
	marker("ScaledOvershootBlue", 10.0, 1.8, Color.BLUE, view)
	marker("OrbitYellow", -2.0, 1.6, Color.YELLOW, view)
