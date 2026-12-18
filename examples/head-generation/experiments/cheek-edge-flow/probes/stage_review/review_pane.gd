extends SubViewportContainer
## One neutral-height, orthographic view; inspection never writes the model.

const SURFACE := preload("res://review_surface.gdshader")
const GEOMETRY := preload("res://review_mesh.gd")
var camera := Camera3D.new()
var pivot := Node3D.new()
var surface_material := ShaderMaterial.new()
var face := MeshInstance3D.new()
var actor: NPRCharacter
var _fit := Node3D.new()
var _render := Node3D.new()
var _model := -1
var _npr := false
var _vp := SubViewport.new()


func _ready() -> void:
	stretch = true
	size_flags_horizontal = SIZE_EXPAND_FILL
	size_flags_vertical = SIZE_EXPAND_FILL
	mouse_filter = Control.MOUSE_FILTER_STOP
	_vp.own_world_3d = true
	_vp.transparent_bg = true
	_vp.msaa_3d = Viewport.MSAA_4X
	add_child(_vp)
	_vp.add_child(camera)
	camera.set_orthogonal(1.16, 0.01, 50.0)
	camera.position.z = 3.0
	camera.make_current()
	_vp.add_child(pivot)
	pivot.add_child(_fit)
	pivot.add_child(_render)
	surface_material.shader = SURFACE
	face.material_override = surface_material
	_fit.add_child(face)


func show_face(
	index: int, drawing: ArrayMesh, entry: Dictionary, mode: int, mark: bool, pinna := false
) -> bool:
	if _model != index:
		release_render()
		_model = index
		face.mesh = drawing
		GEOMETRY.fit(face, _fit, pinna)
	face.mesh = drawing.get_meta("export") if mode == 4 else drawing
	_npr = mode in [3, 5] and entry.has("definition")
	if _npr and actor == null and not _load_actor(entry.definition, pinna):
		return false
	if _npr:
		actor.meshes[2].visible = mode == 5
	else:
		release_render()
	_fit.visible = not _npr
	surface_material.set_shader_parameter("wire", 0 if mode >= 3 else mode)
	surface_material.set_shader_parameter("mark_changes", mark and index == 0)
	surface_material.set_shader_parameter("scale_mm", entry.get("scale_mm", 1.0))
	return true


func _load_actor(path: String, pinna: bool) -> bool:
	var definition := load(path) as NPRCharacterDefinition
	if not definition:
		return false
	actor = NPRCharacter.new()
	actor.definition = definition.duplicate()
	_render.add_child(actor)
	if not actor.initialized:
		return false
	var head := actor.character.get_node_or_null("Head") as Node3D
	if head:
		head.rotation = Vector3.ZERO
	var skin := actor.meshes[1]
	GEOMETRY.fit(skin, _render, pinna)
	actor.meshes[0].hide()
	actor.meshes[2].hide()
	actor.set_sdf_feather(0.06)
	var mat := actor.materials[1]
	var atlas := mat.get_shader_parameter("u_npr_sdf360_atlas") as Texture2D
	if not atlas or atlas.resource_path != path.get_base_dir() + "/sdf/face_sdf360.png":
		return false
	mat.set_shader_parameter("u_npr_sdf360_enabled", true)
	for key in GEOMETRY.KEYS:
		if skin.find_blend_shape_by_name(key) < 0:
			return false
	return true


func release_render() -> void:
	if actor:
		actor.free()
		actor = null
	_npr = false


func pose(blink: float, mouth: float, light: float) -> void:
	surface_material.set_shader_parameter("angle", deg_to_rad(light))
	surface_material.set_shader_parameter("blink", blink)
	if _npr:
		actor.light_yaw = light
		actor.light_elevation = 25.0
	if _model == 2:
		return
	var model := actor.meshes[1] if _npr else face
	for key in GEOMETRY.KEYS:
		var index := model.find_blend_shape_by_name(key)
		model.set_blend_shape_value(index, mouth if key == "MouthOpen" else blink)


func aim(view: Vector2, pan: Vector2, span: float, far_plane := 50.0) -> void:
	pivot.rotation_degrees = Vector3(view.y, view.x, 0)
	camera.size = span
	camera.position = Vector3(pan.x, pan.y, 3.0)
	camera.far = far_plane
