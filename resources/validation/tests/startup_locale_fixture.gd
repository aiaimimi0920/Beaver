extends Node2D

var initialized_locale := ""
var entered_locale := ""
var ready_locale := ""
var title_at_start := ""

func _init() -> void:
	initialized_locale = TranslationServer.get_locale()
	for pair in [["en", "English title"], ["ja", "Japanese title"]]:
		var translations := Translation.new()
		translations.locale = pair[0]
		translations.add_message(&"BEAVER_LOCALE_FIXTURE_TITLE", pair[1])
		TranslationServer.add_translation(translations)
	title_at_start = translated_title()

func _enter_tree() -> void:
	entered_locale = TranslationServer.get_locale()

func _ready() -> void:
	ready_locale = TranslationServer.get_locale()

func translated_title() -> String:
	return tr(&"BEAVER_LOCALE_FIXTURE_TITLE")

func _draw() -> void:
	draw_rect(
		Rect2(0, 0, 160, 180),
		Color.LIME_GREEN if title_at_start == "Japanese title" else Color.INDIAN_RED
	)
	draw_rect(
		Rect2(160, 0, 160, 180),
		Color.LIME_GREEN if translated_title() == "Japanese title" else Color.INDIAN_RED
	)
