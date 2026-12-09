extends Node
# Run before authored autoloads are constructed; the late driver still owns
# the normal locale, random seed, window setup and the terminal replay record.
const Driver = preload("res://beaver_validation_runtime/driver.gd")

func _init() -> void:
	var spec: Variant = JSON.parse_string(
		FileAccess.get_file_as_string("res://beaver_validation_runtime/run.json")
	)
	if spec is Dictionary and spec.get("config") is Dictionary and spec.config.get("saves") is Array:
		Driver.stage_initial_saves(spec.config.saves)

func _ready() -> void:
	queue_free()
