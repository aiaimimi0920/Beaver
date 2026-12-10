extends RefCounted

const MAX_NODE_PATHS := 32


# Clip triangles against the rectangle's camera frustum, including near/far.
# This is a through-selection: occluded static meshes are intentionally included.
static func select(
	meshes: Array[Dictionary], matrix: Projection, rectangle: Dictionary
) -> Dictionary:
	var left: float = 2.0 * rectangle.x - 1.0
	var right: float = 2.0 * (rectangle.x + rectangle.width) - 1.0
	var top: float = 1.0 - 2.0 * rectangle.y
	var bottom: float = 1.0 - 2.0 * (rectangle.y + rectangle.height)
	var planes: Array[Vector4] = [
		Vector4(1, 0, 0, -left),
		Vector4(-1, 0, 0, right),
		Vector4(0, 1, 0, -bottom),
		Vector4(0, -1, 0, top),
		Vector4(0, 0, 1, 1),
		Vector4(0, 0, -1, 1)
	]
	var paths: Array[String] = []
	var truncated := false
	var path_bytes := 0
	for item in meshes:
		var faces: PackedVector3Array = item.faces
		for index in range(0, faces.size(), 3):
			var a := faces[index]
			var b := faces[index + 1]
			var c := faces[index + 2]
			if not intersects_triangle(
				matrix * Vector4(a.x, a.y, a.z, 1),
				matrix * Vector4(b.x, b.y, b.z, 1),
				matrix * Vector4(c.x, c.y, c.z, 1),
				planes
			):
				continue
			var bytes: int = item.path.to_utf8_buffer().size()
			if paths.size() == MAX_NODE_PATHS or bytes > 4096 or path_bytes + bytes > 32768:
				truncated = true
			else:
				paths.append(item.path)
				path_bytes += bytes
			# No later geometry can change either the full list or known overflow.
			if truncated and paths.size() == MAX_NODE_PATHS:
				return selection_result(paths, true)
			break
	return selection_result(paths, truncated)


static func selection_result(paths: Array[String], truncated: bool) -> Dictionary:
	return {
		"capability": "frozen-static-mesh-frustum",
		"hit": null,
		"nodePaths": paths,
		"truncated": truncated
	}


static func intersects_triangle(a: Vector4, b: Vector4, c: Vector4, planes: Array[Vector4]) -> bool:
	for i in planes.size():
		var plane := planes[i]
		var a_inside := plane.dot(a) >= 0.0
		var b_inside := plane.dot(b) >= 0.0
		var c_inside := plane.dot(c) >= 0.0
		if a_inside == b_inside and a_inside == c_inside:
			if not a_inside:
				return false
			continue
		# Every earlier plane would return these same three vertices in order.
		# A partial clip must use the original interpolation for all later tests.
		var polygon: Array[Vector4] = [a, b, c]
		for remaining in range(i, planes.size()):
			polygon = clip(polygon, planes[remaining])
			if polygon.is_empty():
				return false
		return true
	return true

static func clip(polygon: Array[Vector4], plane: Vector4) -> Array[Vector4]:
	var result: Array[Vector4] = []
	if polygon.is_empty():
		return result
	var previous := polygon[-1]
	var previous_distance := plane.dot(previous)
	for current in polygon:
		var distance := plane.dot(current)
		if (distance >= 0.0) != (previous_distance >= 0.0):
			result.append(
				previous.lerp(current, previous_distance / (previous_distance - distance))
			)
		if distance >= 0.0:
			result.append(current)
		previous = current
		previous_distance = distance
	return result
