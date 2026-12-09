extends SceneTree

# Copy this script and capture.gd to an otherwise empty temporary Godot project.
# Run --headless --path <temporary> --script res://runtime_references_fixture.gd.
const Capture = preload("res://capture.gd")
const MARKER_PATH := "res://fixture_node.gd"

var failures := 0
var marker: GDScript
var inline_script: GDScript
var capture: RefCounted
var authored := {"path": "res://authored.gd", "node": "", "symbol": "", "source": "author"}
var step := {"id": "sample", "references": [
	{"path": "res://step.gd", "node": "", "symbol": "", "source": "author"}
]}


func _initialize() -> void:
	call_deferred("run")


func run() -> void:
	marker = make_script(MARKER_PATH)
	inline_script = make_script("")
	var owner := add_node(root, "FixtureOwner")
	capture = Capture.new(owner, {"references": [authored]}, {})
	check(capture.references(step) == declarations(), "missing scene loses declarations")
	test_internal_and_unscripted_nodes()
	test_breadth_first_limit_and_mutation()
	test_wide_layer()
	if failures == 0:
		print("runtime_references_fixture_ok")
	quit(0 if failures == 0 else 1)


func test_internal_and_unscripted_nodes() -> void:
	var scene := reset_scene("Small", "")
	var left := add_node(scene, "Left")
	var right := add_node(scene, "Right", false)
	var dynamic := add_node(scene, "Inline", false)
	dynamic.set_script(inline_script)
	add_node(scene, "InternalFront", true, Node.INTERNAL_MODE_FRONT)
	add_node(scene, "InternalBack", true, Node.INTERNAL_MODE_BACK)
	var leaf := add_node(left, "Leaf")
	add_node(right, "Leaf")
	add_node(dynamic, "Leaf")
	add_node(leaf, "Grandchild")
	var expected := declarations()
	for path in ["", "/Left", "/Left/Leaf", "/Right/Leaf", "/Inline/Leaf", "/Left/Leaf/Grandchild"]:
		expected.append(runtime_reference("/root/Small" + path))
	check(capture.references(step) == expected, "normal child order or script filtering changed")


func test_breadth_first_limit_and_mutation() -> void:
	var scene := reset_scene("Cutoff", "res://scene.tscn")
	var names: Array[String] = []
	for branch in 12:
		var label := "Branch%d" % branch
		names.append(label)
		var node := add_node(scene, label)
		for leaf in 80:
			add_node(node, "Leaf%d" % leaf)
	check(capture.references(step) == expected_cutoff(names), "wrong first 500 BFS nodes")
	var moved := scene.get_child(11)
	moved.name = "Reordered"
	scene.move_child(moved, 0)
	names.pop_back()
	names.push_front("Reordered")
	check(capture.references(step) == expected_cutoff(names), "wrong BFS order after scene mutation")


func expected_cutoff(names: Array[String]) -> Array:
	var expected := declarations()
	expected.append(runtime_reference("/root/Cutoff", "res://scene.tscn"))
	expected.append(runtime_reference("/root/Cutoff"))
	for branch in names:
		expected.append(runtime_reference("/root/Cutoff/" + branch))
	# The root and all 12 branches leave room for 6 x 80 plus 7 leaves.
	for index in 7:
		for leaf in (80 if index < 6 else 7):
			expected.append(runtime_reference("/root/Cutoff/%s/Leaf%d" % [names[index], leaf]))
	return expected


func test_wide_layer() -> void:
	var scene := reset_scene("Wide", "res://wide.tscn")
	var expected := declarations()
	expected.append(runtime_reference("/root/Wide", "res://wide.tscn"))
	expected.append(runtime_reference("/root/Wide"))
	for index in 2000:
		var label := "Child%d" % index
		var node := add_node(scene, label)
		if index < 499:
			expected.append(runtime_reference("/root/Wide/" + label))
		if index == 0:
			add_node(node, "BeyondCutoff")
	check(capture.references(step) == expected, "wrong bounded prefix in wide layer")


func reset_scene(label: String, path: String) -> Node:
	if current_scene != null:
		current_scene.free()
	var node := add_node(root, label)
	node.scene_file_path = path
	current_scene = node
	return node


func add_node(parent: Node, label: String, scripted := true, internal := Node.INTERNAL_MODE_DISABLED) -> Node:
	var node := Node.new()
	node.name = label
	if scripted:
		node.set_script(marker)
	parent.add_child(node, false, internal)
	return node


func make_script(path: String) -> GDScript:
	var result := GDScript.new()
	result.source_code = "extends Node\n"
	check(result.reload() == OK, "could not compile fixture reference")
	if not path.is_empty():
		result.take_over_path(path)
	return result


func declarations() -> Array:
	return [authored, step.references[0]]


func runtime_reference(node: String, path := MARKER_PATH) -> Dictionary:
	return {"path": path, "node": node, "symbol": "", "source": "runtime"}


func check(condition: bool, detail: String) -> void:
	if not condition:
		failures += 1
		push_error(detail)
