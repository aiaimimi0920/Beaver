extends Node3D

var tracking: Camera3D
var cut: Camera3D
var player: AnimationPlayer
var switched: ColorRect
var ticks := 0
var observed_ticks := 0


func marker(label: String, x: float, color: Color) -> void:
	var node := MeshInstance3D.new()
	node.name = label
	var box := BoxMesh.new()
	box.size = Vector3(0.48, 0.8, 0.4)
	node.mesh = box
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	node.material_override = material
	node.position.x = x
	add_child(node)


func make_camera(label: String, x: float) -> Camera3D:
	var camera := Camera3D.new()
	camera.name = label
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.keep_aspect = Camera3D.KEEP_HEIGHT
	camera.size = 3.0
	camera.position = Vector3(x, 0, 8)
	camera.environment = Environment.new()
	camera.environment.background_mode = Environment.BG_COLOR
	camera.environment.background_color = Color8(20, 24, 30)
	add_child(camera)
	return camera


func _ready() -> void:
	marker("FirstRed", -4, Color.RED)
	marker("TrackGreen", 4, Color.LIME)
	marker("CutBlue", 12.5, Color.BLUE)
	marker("ObserverGold", 20.5, Color.YELLOW)
	tracking = make_camera("AuthoredTrack", -4)
	cut = make_camera("AuthoredCut", 12)
	cut.h_offset = 0.5
	tracking.make_current()
	player = AnimationPlayer.new()
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	add_child(player)
	var clip := Animation.new()
	clip.length = 12.0
	var axis := clip.add_track(Animation.TYPE_POSITION_3D)
	clip.track_set_path(axis, NodePath("AuthoredTrack"))
	clip.track_insert_key(axis, 0.0, Vector3(-4, 0, 8))
	clip.track_insert_key(axis, 1.6, Vector3(-4, 0, 8))
	clip.track_insert_key(axis, 2.5, Vector3(4, 0, 8))
	clip.track_insert_key(axis, 12.0, Vector3(4, 0, 8))
	var library := AnimationLibrary.new()
	library.add_animation("authored_camera_track", clip)
	player.add_animation_library("", library)
	player.play("authored_camera_track")
	player.advance(0.0)
	var hud := CanvasLayer.new()
	add_child(hud)
	switched = ColorRect.new()
	switched.color = Color.MAGENTA
	switched.size = Vector2(35, 35)
	switched.hide()
	hud.add_child(switched)


func _process(_delta: float) -> void:
	ticks += 1
	player.advance(1.0 / 30.0)
	if ticks == 130:
		cut.make_current()
	var active := get_viewport().get_camera_3d()
	if ticks > 130 and active != tracking and active != cut and not switched.visible:
		observed_ticks += 1
		if observed_ticks == 12:
			tracking.make_current()
			switched.show()
