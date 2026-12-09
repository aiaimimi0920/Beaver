extends Node3D


func mesh_marker(label: String, where: Vector3, color: Color) -> void:
	var marker := MeshInstance3D.new()
	marker.name = label
	var mesh := BoxMesh.new()
	mesh.size = Vector3(0.37, 0.37, 0.30)
	marker.mesh = mesh
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	marker.material_override = material
	marker.position = where
	add_child(marker)


func hud_marker(layer: CanvasLayer, label: String, where: Vector2, color: Color) -> void:
	var marker := ColorRect.new()
	marker.name = label
	marker.color = color
	marker.position = where
	marker.size = Vector2(75.0, 44.0)
	layer.add_child(marker)


func _ready() -> void:
	var authored := Camera3D.new()
	authored.name = "AuthoredCamera"
	authored.projection = Camera3D.PROJECTION_ORTHOGONAL
	authored.keep_aspect = Camera3D.KEEP_HEIGHT
	authored.position = Vector3(0, 0, 8)
	authored.size = 4.0
	authored.environment = Environment.new()
	authored.environment.background_mode = Environment.BG_COLOR
	authored.environment.background_color = Color8(36, 48, 78)
	add_child(authored)
	authored.make_current()
	mesh_marker("LeftEdge", Vector3(-2.4, 0, 0), Color(0.0, 0.95, 0.82))
	mesh_marker("TopEdge", Vector3(0, 1.8, 0), Color(0.9, 0.12, 0.8))
	mesh_marker("Center", Vector3.ZERO, Color(0.27, 0.96, 0.06))
	var layer := CanvasLayer.new()
	layer.name = "AuthoredHud"
	add_child(layer)
	var width := float(ProjectSettings.get_setting("display/window/size/viewport_width"))
	var stretch := str(ProjectSettings.get_setting("display/window/stretch/mode"))
	var right: float = width - 100.0 if stretch != "disabled" else 760.0
	hud_marker(layer, "Start", Vector2(24.0, 48.0), Color.RED)
	hud_marker(layer, "Exit", Vector2(right, 48.0), Color.YELLOW)
