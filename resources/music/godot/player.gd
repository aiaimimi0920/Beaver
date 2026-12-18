extends AudioStreamPlayer
## Add to the scene tree before starting a score. All events use zero-based
## absolute bars and a 48 kHz score clock, not the game's graphics frame rate.

signal beat(frame: int, bar: int, index: int, mode: StringName)
signal state_changed(mode: StringName, frame: int)
signal section_changed(section: StringName, frame: int)
signal bar_started(frame: int, bar: int, score_bar: int, section: StringName)
signal replay_finished
signal failed(reason: String)

const RATE := 48000
const LIVE_LEAD := 2304
const DUMMY_LEAD := 6144
const BLOCK := 2048
const LIVE_BLOCK := 512
const MAX_BYTES := 32768
const MAX_TAKE_BYTES := 262144

# AudioStreamPlayer starts its playback before play() returns. Hand it an
# already primed native generator so even the first resampler read has data.
# Only this factory runs in script; mixing stays on the native playback.
class PrimedStream extends AudioStream:
	var prepared: AudioStreamGeneratorPlayback

	func _instantiate_playback() -> AudioStreamPlayback:
		var result := prepared
		prepared = null
		return result

	func _get_stream_name() -> String:
		return "BeaverMusic"


# The mixer still consumes a native AudioStreamGeneratorPlayback. Only the
# producer side uses this mutex. Never hold it while emitting, stopping the
# player, waiting for the thread, or running gameplay code.
class Feed extends RefCounted:
	const MAX_PENDING := 32
	var gate := Mutex.new()
	var thread := Thread.new()
	var sink: AudioStreamGeneratorPlayback
	var synth: RefCounted
	var lead: int
	var capacity: int
	var refill_step: int
	var block_limit: int
	var written := 0
	var peak := 0.0
	var pump_max_us := 0
	var reserve_frames := 0
	var max_pending := 0
	var pending: Array[PackedInt64Array] = []
	var fault := ""
	var closing := false

	func _init(source: RefCounted, output: AudioStreamGeneratorPlayback, target: int) -> void:
		synth = source
		sink = output
		capacity = sink.get_frames_available()
		lead = target
		# On a live device waiting for half the queue to drain can leave
		# just 768 frames after three 512-frame reads. Start a block sooner
		# and publish partial work without increasing the input look-ahead.
		refill_step = LIVE_BLOCK if lead == LIVE_LEAD else 3072
		block_limit = LIVE_BLOCK if lead == LIVE_LEAD else BLOCK

	func queued() -> int:
		return capacity - sink.get_frames_available()

	func invoke(method: StringName, args: Array = [], rejected: Variant = false) -> Variant:
		gate.lock()
		# A long-running gameplay callback may still be on the stack when
		# the worker runs out of event slots. Don't record inputs after that.
		var result: Variant = rejected if closing or not fault.is_empty() else synth.callv(method, args)
		gate.unlock()
		return result

	# Called with exclusive ownership, both for priming and during playback.
	# The scene tops up each tick. Both producers use the same queue target.
	func fill(reserve: bool) -> void:
		var needed := lead - queued()
		if needed <= 0 or (reserve and needed < refill_step):
			return
		var started := Time.get_ticks_usec()
		while needed > 0:
			var count := mini(needed, block_limit)
			var block: PackedVector2Array = synth.call(&"render_block", count)
			if block.size() != count or not sink.push_buffer(block):
				fault = "无法提交合成帧"
				return
			written += count
			needed -= count
			if reserve:
				reserve_frames += count
			var event: PackedInt64Array = synth.call(&"take_beat")
			if not event.is_empty():
				if pending.size() >= MAX_PENDING or event.size() != 5:
					fault = "音乐时钟事件超出预算"
					return
				pending.append(event)
				max_pending = maxi(max_pending, pending.size())
			peak = maxf(peak, synth.call(&"peak"))
		pump_max_us = maxi(pump_max_us, Time.get_ticks_usec() - started)

	func maintain() -> void:
		while true:
			gate.lock()
			if not closing and fault.is_empty():
				fill(true)
			var done := closing or not fault.is_empty()
			# AudioServer may have consumed another block while we were
			# synthesizing. Release the gate for gameplay, but don't add a
			# timer wait to an already overdue refill.
			var behind := not done and lead - queued() >= refill_step
			gate.unlock()
			if done:
				return
			if not behind:
				OS.delay_msec(2 if lead == LIVE_LEAD else 4)

	func shutdown() -> void:
		gate.lock()
		closing = true
		gate.unlock()
		if thread.is_started():
			thread.wait_to_finish()


@export_file("*.bmus", "*.btake") var score_path := ""
@export var take_sha256 := ""

var _feed: Feed
var _mode: StringName = &""
var _section: StringName = &""
var _rejected := 0
var _end_frame := -1
var _loaded_path := ""
var _loaded_sha := ""
var _last_replay := {}


func _ready() -> void:
	set_process(false)
	if not score_path.is_empty() or not take_sha256.is_empty():
		_play_file(score_path, take_sha256)


func play_score(path: String) -> bool:
	return _play_file(path, "")


func _play_file(path: String, revision: String) -> bool:
	stop_score()
	var replay := not revision.is_empty()
	if not is_inside_tree() or not path.begins_with("res://"):
		return _fail("音乐节点必须在场景树中，音乐文件必须在 res:// 下")
	if path.contains("\\") or ".." in path.split("/") or not path.ends_with(".btake" if replay else ".bmus"):
		return _fail("音乐路径或启动模式无效，演奏记录必须绑定版本")
	if not ClassDB.class_exists(&"BeaverMusicSynth"):
		return _fail("未加载 Beaver 音乐运行库，请检查平台及 GDExtension 导入")
	var source := FileAccess.open(path, FileAccess.READ)
	if source == null:
		return _fail("无法读取音乐文件：" + path)
	var length := source.get_length()
	if length < 1 or length > (MAX_TAKE_BYTES if replay else MAX_BYTES):
		return _fail("演奏记录为空或超过 256 KiB" if replay else "乐谱为空或超过 32 KiB")
	var data := source.get_buffer(length)
	source.close()
	if data.size() != length:
		return _fail("音乐文件读取不完整")
	var hash := HashingContext.new()
	if hash.start(HashingContext.HASH_SHA256) != OK or hash.update(data) != OK:
		return _fail("无法核对已读取的音乐文件")
	_loaded_path = path
	_loaded_sha = hash.finish().hex_encode()
	if replay and _loaded_sha != revision:
		return _fail("启动演奏记录已改变，请重新确认接入：" + path)
	return _load(data, replay)


func _load(data: PackedByteArray, replay: bool) -> bool:
	var synth: RefCounted = ClassDB.instantiate(&"BeaverMusicSynth")
	if synth == null:
		return _fail("音乐运行库初始化失败")
	if not synth.has_method(&"refill_thread_supported") or not synth.call(&"refill_thread_supported"):
		return _fail("音乐运行库不支持后台补帧，请使用配套的播放器与运行库")
	if not synth.has_method(&"strike_event"):
		return _fail("音乐运行库不支持动态敲击，请使用配套的播放器与运行库")
	var error: String = synth.call(&"load_take" if replay else &"load_score", data)
	if not error.is_empty():
		return _fail(_loaded_path + "：" + error if not _loaded_path.is_empty() else error)
	if replay:
		_end_frame = synth.call(&"take_length")
	return _start_output(synth)


func snapshot() -> String:
	return snapshot_with_diagnostics().get("take", "")


## A separate diagnostics() call may refer to a different generated prefix.
## Serialize the take and collect its levels under one producer lock.
func snapshot_with_diagnostics() -> Dictionary:
	var feed := _feed
	if not playing or feed == null:
		push_error("没有可记录的演奏")
		return {}
	feed.gate.lock()
	var text: String = feed.synth.call(&"snapshot") if feed.fault.is_empty() else feed.fault
	var output := _diagnostics(feed)
	feed.gate.unlock()
	if not text.begins_with("{"):
		push_error(text)
		return {}
	return {"take": text, "output": output}


func play_take(text: String) -> bool:
	stop_score()
	if not is_inside_tree() or not ClassDB.class_exists(&"BeaverMusicSynth"):
		return _fail("音乐节点未就绪")
	if text.length() > MAX_TAKE_BYTES:
		return _fail("演奏记录超过 256 KiB")
	return _load(text.to_utf8_buffer(), true)


func _start_output(synth: RefCounted) -> bool:
	_last_replay = {}
	var generator := AudioStreamGenerator.new()
	generator.mix_rate = RATE
	# Dummy processes a much larger quantum than an interactive driver.
	var lead := DUMMY_LEAD if AudioServer.get_driver_name() == "Dummy" else LIVE_LEAD
	generator.buffer_length = 0.18
	var sink := generator.instantiate_playback() as AudioStreamGeneratorPlayback
	if sink == null:
		return _fail("无法启动合成音频输出")
	# Godot 4.5 stores only a raw generator pointer inside its playback.
	# Keep the owner alive until the mixer releases the playback itself,
	# including when a replay immediately replaces this node's stream.
	sink.set_meta(&"_beaver_generator", generator)
	_feed = Feed.new(synth, sink, lead)
	if _feed.capacity < lead:
		return _fail("音频输出缓冲区过小")
	_feed.fill(false)
	if not _feed.fault.is_empty():
		return _fail(_feed.fault)
	var primed := PrimedStream.new()
	primed.prepared = sink
	stream = primed
	if _feed.thread.start(_feed.maintain) != OK:
		return _fail("无法启动音乐补帧线程")
	play()
	if not playing or get_stream_playback() != sink:
		return _fail("无法启动预填的合成音频输出")
	set_process(true)
	return true


func stop_score() -> void:
	set_process(false)
	if _feed != null:
		_feed.shutdown()
	stop()
	_feed = null
	_end_frame = -1
	_loaded_path = ""
	_loaded_sha = ""
	_rejected = 0
	_mode = &""
	_section = &""


func _exit_tree() -> void:
	stop_score()


func request_state(mode: StringName) -> bool:
	if not playing or _feed == null or mode not in [&"explore", &"tension"]:
		return false
	return _feed.invoke(&"request_tension", [mode == &"tension"])


func pickup() -> bool:
	if not playing or _feed == null:
		return false
	var accepted: bool = _feed.invoke(&"trigger_pickup")
	if not accepted:
		_rejected += 1
	return accepted


func trigger(event: StringName) -> int:
	if not playing or _feed == null:
		return -1
	var frame: int = _feed.invoke(&"trigger_event", [String(event)], -1)
	if frame < 0:
		_rejected += 1
	return frame


## One impact, with linear force in (0,1] and a pan offset in [-1,1].
func strike(event: StringName, force: float, pan: float) -> int:
	if not playing or _feed == null:
		return -1
	var frame: int = _feed.invoke(&"strike_event", [String(event), force, pan], -1)
	if frame < 0:
		_rejected += 1
	return frame


## Returns the cue attack frame, or the input frame for a binding without a cue.
func dispatch(action: StringName, value: float = 1.0) -> int:
	if not playing or _feed == null:
		return -1
	var frame: int = _feed.invoke(&"dispatch_signal", [String(action), value], -1)
	if frame < 0:
		_rejected += 1
	return frame


func set_intensity(value: float) -> bool:
	if not playing or _feed == null:
		return false
	return _feed.invoke(&"set_intensity", [value])


func set_mix(group: StringName, value: float) -> bool:
	if not playing or _feed == null:
		return false
	var accepted: bool = _feed.invoke(&"set_mix", [String(group), value])
	if not accepted:
		_rejected += 1
	return accepted


func _mix_levels() -> Dictionary:
	if _feed == null:
		return {}
	var values: PackedFloat32Array = _feed.synth.call(&"mix_levels")
	if values.is_empty():
		return {}
	return {
		"music": values[0], "ambience": values[1], "effects": values[2],
		"maxDuck": values[3], "currentDuck": values[4]
	}


func diagnostics() -> Dictionary:
	var feed := _feed
	if feed == null:
		return _diagnostics(null)
	feed.gate.lock()
	var info := _diagnostics(feed)
	feed.gate.unlock()
	return info


func _diagnostics(feed: Feed) -> Dictionary:
	return {
		"mix": _mix_levels(),
		"driver": AudioServer.get_driver_name(),
		"loadedPath": _loaded_path,
		"loadedSha256": _loaded_sha,
		"pumpMaxUs": feed.pump_max_us if feed != null else 0,
		"lead": feed.lead if feed != null else 0,
		"frames": feed.written if feed != null else 0,
		"takeFrames": _end_frame,
		"reserveFrames": feed.reserve_frames if feed != null else 0,
		"queued": feed.queued() if feed != null else 0,
		"maxPendingBeats": feed.max_pending if feed != null else 0,
		"mode": _mode,
		"section": _section,
		"skips": feed.sink.get_skips() if feed != null else 0,
		"peak": feed.peak if feed != null else 0.0,
		"rejected": _rejected
	}


## Available from replay_finished until the next playback starts.
func last_replay_diagnostics() -> Dictionary:
	return _last_replay.duplicate()


func _process(_delta: float) -> void:
	if not playing or _feed == null:
		stop_score()
		return
	var feed := _feed
	feed.gate.lock()
	var failure := feed.fault
	var consumed := feed.written - feed.queued()
	var due: Array[PackedInt64Array] = []
	while not feed.pending.is_empty() and feed.pending[0][0] < consumed:
		due.append(feed.pending.pop_front())
	feed.gate.unlock()
	if not failure.is_empty() or not feed.thread.is_alive():
		_fail(failure if not failure.is_empty() else "音乐补帧线程意外退出")
		return
	# Publish only consumed beats, in order, even after a long scene tick.
	# A callback may replace this playback; never forward its remaining beats.
	for event in due:
		var mode := &"tension" if event[3] else &"explore"
		if event[2] == 0:
			var name_at_bar: Variant = feed.invoke(&"section_at", [event[4]], null)
			if name_at_bar == null:
				_fail(feed.fault)
				return
			var section := StringName(name_at_bar)
			if section != _section:
				_section = section
				section_changed.emit(section, event[0])
				if _feed != feed:
					return
			bar_started.emit(event[0], event[1], event[4], section)
			if _feed != feed:
				return
		if _mode != mode:
			_mode = mode
			state_changed.emit(mode, event[0])
			if _feed != feed:
				return
		beat.emit(event[0], event[1], event[2], mode)
		if _feed != feed:
			return
	if _end_frame >= 0 and consumed >= _end_frame:
		_last_replay = diagnostics()
		stop_score()
		replay_finished.emit()
		return
	feed.gate.lock()
	if feed.fault.is_empty():
		feed.fill(false)
	failure = feed.fault
	feed.gate.unlock()
	if not failure.is_empty():
		_fail(failure)


func _fail(reason: String) -> bool:
	stop_score()
	push_error(reason)
	failed.emit(reason)
	return false
