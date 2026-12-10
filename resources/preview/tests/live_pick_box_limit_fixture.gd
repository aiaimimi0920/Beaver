extends SceneTree

# Headless fixture: stage box_picking.gd under res://beaver_live_preview/.
const BoxPicking = preload("res://beaver_live_preview/box_picking.gd")
const CENTER := {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.2}
const NARROW := {"x": 0.50, "y": 0.50, "width": 0.015, "height": 0.015}
const TRANSLATED := Projection(
	Vector4(1, 0, 0, 0), Vector4(0, 1, 0, 0), Vector4(0, 0, 1, 0),
	Vector4(0.03, -0.02, 0.08, 1)
)

func _initialize() -> void:
	var hit := PackedVector3Array([
		Vector3(-0.10,-0.10,0), Vector3(0.10,-0.10,0), Vector3(0,0.10,0)
	])
	var miss := PackedVector3Array([
		Vector3(-0.9,-0.1,0), Vector3(-0.8,-0.1,0), Vector3(-0.9,0.1,0)
	])
	var ordinary: Array[Dictionary] = []
	var ordinary_paths: Array[String] = []
	for index in 24:
		var path := "normal_%02d" % index
		var visible := index % 3 != 0
		ordinary.append({"path": path, "faces": hit if visible else miss})
		if visible:
			ordinary_paths.append(path)
	var first_paths: Array[String] = []
	var full: Array[Dictionary] = []
	for index in 32:
		var path := "subject_%02d" % index
		full.append({"path": path, "faces": hit})
		first_paths.append(path)

	# An exact match count does not prove truncation. Check both a tail that
	# only misses and one whose last triangle finally yields an omitted match.
	var exact := full.duplicate()
	for index in 128:
		exact.append({"path": "background_%03d" % index, "faces": miss})
	var late := exact.duplicate()
	late.append({"path": "last_hit", "faces": hit})
	var early := full.duplicate()
	early.append({"path": "first_omitted", "faces": hit})
	for index in 128:
		early.append({"path": "irrelevant_%03d" % index, "faces": miss})

	# A path exceeding the UTF-8 cap must not truncate the entire search.
	var long_name: Array[Dictionary] = [
		{"path": "中".repeat(1366), "faces": hit},
		{"path": "still_valid", "faces": hit},
	]
	var formerly_truncated := long_name.duplicate()
	formerly_truncated.pop_back()
	formerly_truncated.append_array(exact)

	# A failed byte-budget insertion can be followed by an eligible short path.
	var bytes: Array[Dictionary] = []
	var byte_paths: Array[String] = []
	for index in 7:
		var long := "abcdef".repeat(682) + "xyz%d" % index
		bytes.append({"path": long, "faces": hit})
		byte_paths.append(long)
	var shorter := "a".repeat(4092)
	bytes.append({"path": shorter, "faces": hit})
	byte_paths.append(shorter)
	bytes.append({"path": "no123", "faces": hit})
	bytes.append({"path": "last", "faces": hit})
	byte_paths.append("last")

	var cases := [
		[ordinary, ordinary_paths, false], [exact, first_paths, false],
		[late, first_paths, true], [early, first_paths, true],
		[long_name, ["still_valid"], true], [formerly_truncated, first_paths, true],
		[bytes, byte_paths, true],
	]
	for index in cases.size():
		var scenario: Array = cases[index]
		var meshes: Array[Dictionary] = scenario[0]
		for projection in [Projection(), TRANSLATED]:
			for rectangle in [CENTER, NARROW]:
				var result := BoxPicking.select(meshes, projection, rectangle)
				if (
					result.capability != "frozen-static-mesh-frustum"
					or result.hit != null or result.nodePaths != scenario[1]
					or result.truncated != scenario[2]
				):
					printerr("Frozen box cap changed for scenario ", index)
					quit(1)
					return
	print("W78_LIVE_PICK_BOX_LIMIT_FIXTURE_OK: 28 exact receipts")
	quit()
