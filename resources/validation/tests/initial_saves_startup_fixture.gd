extends Node

static var construction_count := 0
var initial := ""
var empty_exists := false
var ordinal := -1
var enter_locale := ""
var ready_locale := ""
var ready_save := ""
var deterministic := 0

func _init() -> void:
	ordinal = construction_count
	construction_count += 1
	initial = save_text()
	empty_exists = FileAccess.file_exists("user://nested/empty.bin") and FileAccess.get_file_as_bytes("user://nested/empty.bin").is_empty()
	if ordinal == 0 and initial == "authored seed":
		var output := FileAccess.open("user://profile.save", FileAccess.WRITE)
		if output != null:
			output.store_string("mutated by startup")
			output.close()
	print("startup_init: ", ordinal, " / ", initial, " / empty=", empty_exists, " / ", TranslationServer.get_locale())

func _enter_tree() -> void:
	enter_locale = TranslationServer.get_locale()
	print("startup_enter: ", name, " / ", enter_locale)

func _ready() -> void:
	ready_locale = TranslationServer.get_locale()
	ready_save = save_text()
	deterministic = randi()
	print("startup_ready: ", name, " / ", ready_save, " / ", ready_locale, " / ", deterministic)

func save_text() -> String:
	return FileAccess.get_file_as_string("user://profile.save") if FileAccess.file_exists("user://profile.save") else "absent"
