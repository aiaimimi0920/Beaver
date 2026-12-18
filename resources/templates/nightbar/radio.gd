extends Label
## The radio follows consumed beats, not button clicks or a second timer.
## This script must also load when the optional autoload is absent.

const SCORE := "res://music/nightbar.bmus"
const PULSES := ["● ○ ○ ○", "○ ● ○ ○", "○ ○ ● ○", "○ ○ ○ ●"]

var _player: Node
var _replaying := false
var _section := ""
var _rejected := 0
var _closing := false


func _ready() -> void:
	text = "原创对话调饮模板 · 让每一次倾听，都有回声"
	modulate = Color("929a9f")
	var player := get_node_or_null("/root/BeaverMusic")
	if player == null or not player.has_method(&"diagnostics"):
		return
	var info: Dictionary = player.call(&"diagnostics")
	var path: String = info.get("loadedPath", "")
	_replaying = path.ends_with(".btake")
	if path != SCORE and not _replaying:
		return
	_player = player
	if _replaying:
		_player.connect(&"replay_finished", _on_finished)
	_player.connect(&"bar_started", _on_bar)
	_player.connect(&"beat", _on_beat)
	_player.connect(&"failed", _on_failure)
	var tree := get_tree()
	if tree.auto_accept_quit:
		tree.auto_accept_quit = false
		tree.root.close_requested.connect(_close_window)


func _exit_tree() -> void:
	var tree := get_tree()
	if tree.root.close_requested.is_connected(_close_window):
		tree.root.close_requested.disconnect(_close_window)
		tree.auto_accept_quit = true


# Godot retires stopped streams on the next mix, then releases them on
# the scene thread. Only take over this template's default window close.
func _close_window() -> void:
	if _closing:
		return
	_closing = true
	var tree := get_tree()
	if _player is AudioStreamPlayer and _player.is_playing():
		var playback: WeakRef = weakref(_player.get_stream_playback())
		_player.call(&"stop_score")
		_player = null
		var deadline := Time.get_ticks_msec() + 500
		while playback.get_ref() != null and Time.get_ticks_msec() < deadline:
			await tree.process_frame
		if playback.get_ref() != null:
			push_warning("电台等待混音释放超时")
	tree.quit()


func active() -> bool:
	return not _replaying and is_instance_valid(_player)


func _on_finished() -> void:
	text = "夜航电台 · 开场演奏结束"
	modulate = Color("929a9f")


func send(action: StringName, value: float = 1.0) -> void:
	if not active():
		return
	var frame: int = _player.call(&"dispatch", action, value)
	if frame < 0:
		_rejected += 1
		tooltip_text = "未触发 %s，请检查乐谱绑定或音效并发数。" % action


func _on_bar(_frame: int, _bar: int, _score_bar: int, section: StringName) -> void:
	_section = String(section)


func _on_beat(_frame: int, bar: int, index: int, mode: StringName) -> void:
	var tense := mode == &"tension"
	modulate = Color("ffb454") if tense else Color("84dfd0")
	text = "夜航电台   /   %s   ·   %s   /   %02d    %s" % [
		("重放 · " if _replaying else "") + ("紧张" if tense else "探索"),
		_section, bar + 1, PULSES[index]
	]
	if _rejected > 0:
		text += "   ·   未触发 %d 次" % _rejected


func _on_failure(reason: String) -> void:
	_player = null
	text = "电台中断 · 调饮可继续"
	tooltip_text = reason


func save_take() -> String:
	if not active():
		return "电台未运行，无法保存演奏。"
	var take: String = _player.call(&"snapshot")
	if take.is_empty():
		return "无法保存本次演奏。记录最多 10 分钟、2048 个输入。"
	# Reserve a unique directory before opening a file for writing. Do not
	# overwrite an earlier take, even across simultaneous game instances.
	var nonce := Crypto.new().generate_random_bytes(12).hex_encode()
	var folder := "user://show-" + nonce
	if nonce.length() != 24 or DirAccess.make_dir_absolute(folder) != OK:
		return "无法创建演奏目录，请检查游戏存档位置。"
	var path := folder + "/nightbar-" + nonce + ".btake"
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return "无法创建演奏文件。"
	file.store_string(take)
	file.flush()
	var error := file.get_error()
	file.close()
	if error != OK or FileAccess.get_sha256(path) != take.sha256_text():
		return "演奏文件写入不完整，请勿导入。"
	tooltip_text = ProjectSettings.globalize_path(path)
	return "已保存乐谱与演奏输入，可导入 Beaver：%s" % tooltip_text
