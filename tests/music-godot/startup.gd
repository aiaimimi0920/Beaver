extends Node
## Observe the installed autoload only. Never open a rule or start playback here.

var beats := []
var bars := []
var completions := 0
var left_db := -200.0
var right_db := -200.0
var elapsed := 0.0
var playback: WeakRef
var generator: WeakRef
var tail_stall := {}


func _ready() -> void:
	BeaverMusic.failed.connect(_fail)
	BeaverMusic.beat.connect(_beat)
	BeaverMusic.bar_started.connect(_bar)
	BeaverMusic.replay_finished.connect(_finished)
	if not BeaverMusic.playing:
		_fail("startup did not start")
		return
	var sink := BeaverMusic.get_stream_playback()
	playback = weakref(sink)
	generator = weakref(sink.get_meta(&"_beaver_generator"))
	if generator == null or not generator.get_ref() is AudioStreamGenerator:
		_fail("missing native generator")
		return
	if BeaverMusic.request_state(&"tension") or BeaverMusic.set_intensity(0.5):
		_fail("accepted a live state or intensity change")
		return
	if BeaverMusic.pickup() or BeaverMusic.trigger(&"pickup") != -1:
		_fail("accepted a live cue")
		return
	if BeaverMusic.dispatch(&"pour") != -1 or BeaverMusic.set_mix(&"music", 0.1):
		_fail("accepted a live binding or mix change")


func _beat(frame: int, bar: int, index: int, mode: StringName) -> void:
	beats.append([frame, bar, index, mode])


func _bar(frame: int, bar: int, score_bar: int, section: StringName) -> void:
	bars.append([frame, bar, score_bar, section])


func _process(delta: float) -> void:
	elapsed += delta
	if elapsed > 40.0:
		_fail("startup replay timeout")
	left_db = maxf(left_db, AudioServer.get_bus_peak_volume_left_db(0, 0))
	right_db = maxf(right_db, AudioServer.get_bus_peak_volume_right_db(0, 0))
	if completions == 0 and tail_stall.is_empty():
		var before := BeaverMusic.diagnostics()
		var position := int(before.frames) - int(before.queued)
		if position < before.takeFrames and before.takeFrames - position <= 43000:
			_stall_at_end(position, before)


func _stall_at_end(position: int, before: Dictionary) -> void:
	# Consume the remainder while the scene can't poll for natural completion.
	var start := Time.get_ticks_usec()
	OS.delay_msec(1250)
	var after := BeaverMusic.diagnostics()
	var advanced := int(after.frames) - int(before.frames)
	var consumed := int(after.frames) - int(after.queued)
	tail_stall = {
		"elapsedUs": Time.get_ticks_usec() - start, "from": position, "to": consumed,
		"advanced": advanced, "reserve": after.reserveFrames - before.reserveFrames
	}
	if (tail_stall.elapsedUs < 1200000 or consumed < before.takeFrames or after.skips != 0
			or advanced < 48000 or advanced != tail_stall.reserve or completions != 0):
		_fail("replay did not cross the end during scene stall: " + str(tail_stall))


func _finished() -> void:
	completions += 1
	var output := BeaverMusic.last_replay_diagnostics()
	await get_tree().create_timer(0.5).timeout
	if completions != 1 or BeaverMusic.playing or BeaverMusic.pickup():
		_fail("restarted after natural completion")
		return
	if tail_stall.is_empty() or playback.get_ref() != null or generator.get_ref() != null:
		_fail("missing tail stall or unreleased playback/generator")
		return
	if left_db < -80.0 or right_db < -80.0:
		_fail("silent stereo bus")
		return
	var proof := {
		"version": Engine.get_version_info().string, "editor": OS.has_feature("editor"),
		"score": output.loadedPath, "sha256": output.loadedSha256,
		"beats": beats, "bars": bars, "completions": completions,
		"tailStall": tail_stall, "generatorReleased": true,
		"leftDb": left_db, "rightDb": right_db, "output": output
	}
	print("BEAVER_MUSIC_OK " + JSON.stringify(proof))
	get_tree().quit()


func _fail(reason: String) -> void:
	push_error(reason)
	get_tree().quit(2)
