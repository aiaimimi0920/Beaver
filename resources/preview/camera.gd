extends RefCounted

var viewport: Viewport
var host: Node
var authored: Camera3D
var observer: Camera3D
var initial: Transform3D
var distance := 10.0
var initial_size := 1.0


func initialize(driver: Node) -> String:
	host = driver
	viewport = driver.get_viewport()
	authored = viewport.get_camera_3d()
	if authored == null:
		return "PREVIEW_REQUIRES_ACTIVE_CAMERA3D"
	return ""


func begin_observation(source: Camera3D) -> void:
	initial = source.global_transform
	observer = Camera3D.new()
	observer.projection = source.projection
	observer.fov = source.fov
	observer.size = source.size
	initial_size = source.size
	observer.near = source.near
	observer.far = source.far
	observer.keep_aspect = source.keep_aspect
	observer.frustum_offset = source.frustum_offset
	observer.h_offset = source.h_offset
	observer.v_offset = source.v_offset
	observer.cull_mask = source.cull_mask
	observer.environment = source.environment
	observer.attributes = source.attributes
	host.add_child(observer)


func end_observation() -> void:
	if not is_instance_valid(observer):
		return
	if is_instance_valid(authored) and authored.is_inside_tree():
		authored.make_current()
	# Remove the observer as an automatic viewport fallback, not just as current.
	host.remove_child(observer)
	observer.queue_free()
	observer = null


func apply_view(view: Dictionary) -> Camera3D:
	var active := viewport.get_camera_3d()
	if not is_instance_valid(observer) or active != observer:
		authored = active
	var yaw := deg_to_rad(float(view.yaw))
	var pitch := deg_to_rad(float(view.pitch))
	var pan_x := float(view.panX)
	var pan_y := float(view.panY)
	var zoom := float(view.zoom)
	if yaw == 0.0 and pitch == 0.0 and pan_x == 0.0 and pan_y == 0.0 and zoom == 0.0:
		# Neutral means the scene owns its active camera, including animation and cuts.
		end_observation()
		return viewport.get_camera_3d()
	if not is_instance_valid(observer):
		if not is_instance_valid(authored):
			return null
		begin_observation(authored)
	var rotation := Basis(initial.basis.y.normalized(), yaw) * initial.basis
	rotation = Basis(rotation.x.normalized(), pitch) * rotation
	var scale_factor := exp(zoom)
	var pivot := initial.origin - initial.basis.z * distance
	pivot += initial.basis.x * pan_x * distance
	pivot += initial.basis.y * pan_y * distance
	observer.global_transform = Transform3D(rotation, pivot + rotation.z * distance * scale_factor)
	observer.size = initial_size * scale_factor
	if active != observer:
		observer.make_current()
	# Make the observation transform visible to this draw before publishing its metadata.
	observer.force_update_transform()
	return viewport.get_camera_3d()


func metadata(camera: Camera3D) -> Dictionary:
	var transform := camera.get_camera_transform()
	var projection := camera.get_camera_projection()
	return {
		"transform":
		[
			vector(transform.basis.x),
			vector(transform.basis.y),
			vector(transform.basis.z),
			vector(transform.origin)
		],
		"projection":
		[plane(projection.x), plane(projection.y), plane(projection.z), plane(projection.w)],
		"near": camera.near,
		"far": camera.far,
		"mode": camera.projection
	}


func vector(value: Vector3) -> Array:
	return [value.x, value.y, value.z]


func plane(value: Vector4) -> Array:
	return [value.x, value.y, value.z, value.w]
