extends Node
## Contract for the actual installed autoload and native class, in both hosts.

var music: Node
var beats := []
var changes := []
var sections := []
var bars := []
var replay_bars := []
var quantized := []
var interactive := false
var bound := false
var mixer := false
var levels := []
var stress := false
var device := false
var last_tick := 0
var tick_gaps := []
var right_peak_db := -200.0
var burst := preload("res://burst.gd").new()
var recording := true
var immediate := -1
var bus_peak_db := -200.0
var proof := {}
var replay_beats := []
var deadline := 0
var render_hash := ""
var precision_hashes := {}
var second_sha := ""
var passage := false
var split_voice := false
var impact := false
var first_version := {}
var gaps := []
const OTHER := "res://music/second.bmus"
const CYCLE_FRAMES := 1720 * 1024


func _ready() -> void:
	deadline = Time.get_ticks_msec() + 18000
	music = get_node_or_null("/root/BeaverMusic")
	if music == null or not music.playing:
		_fail("autoload did not start")
		return
	passage = music.score_path == "res://music/passage.bmus"
	if passage:
		deadline = Time.get_ticks_msec() + 40000
	if not _check_synth():
		_fail("autoload or synthesizer failed")
		return
	music.beat.connect(_beat)
	music.state_changed.connect(_state)
	split_voice = music.score_path == "res://music/split.bmus"
	interactive = split_voice or music.score_path.ends_with("/rain.bmus") or music.score_path.ends_with("/bowed.bmus")
	bound = music.score_path in ["res://music/bindings.bmus", "res://music/tracks.bmus", "res://music/backing.bmus", "res://music/sections.bmus"]
	impact = music.score_path.ends_with("/impact.bmus")
	if impact:
		bound = true
	mixer = music.score_path.ends_with("/mixer.bmus")
	burst.contacts = music.score_path.ends_with("/strike-device.bmus")
	device = burst.contacts or music.score_path.ends_with("/device.bmus")
	stress = device or music.score_path.ends_with("/stress.bmus")
	if device and AudioServer.get_driver_name() != "WASAPI":
		_fail("expected WASAPI, got " + AudioServer.get_driver_name())
		return
	if device and not burst.watch(music):
		_fail("missing live generator")
		return
	music.section_changed.connect(_section)
	music.bar_started.connect(_bar)


func _check_synth() -> bool:
	var synth: RefCounted = ClassDB.instantiate(&"BeaverMusicSynth")
	var bad: String = synth.call(&"load_score", "OggS".to_utf8_buffer())
	if bad.is_empty() or not synth.call(&"render_block", 4).is_empty():
		return false
	var data := FileAccess.get_file_as_bytes(music.score_path)
	var plain: PackedVector2Array
	for cue in [false, true]:
		if not synth.call(&"load_score", data).is_empty():
			return false
		if not synth.call(&"render_block", 2049).is_empty():
			return false
		if cue and not synth.call(&"trigger_pickup"):
			return false
		var block: PackedVector2Array = synth.call(&"render_block", 1024)
		if block.size() != 1024 or (cue and block == plain):
			return false
		for sample in block:
			if not sample.is_finite() or maxf(absf(sample.x), absf(sample.y)) >= 1.0:
				return false
		if cue:
			var hash := HashingContext.new()
			if hash.start(HashingContext.HASH_SHA256) != OK or hash.update(block.to_byte_array()) != OK:
				return false
			render_hash = hash.finish().hex_encode()
			# Independent of the raw digest. Equal integer bins bound every
			# sample's absolute difference without persisting any waveform.
			var bins := PackedInt32Array()
			bins.resize(2 * block.size())
			for bits in [15, 19, 23]:
				var scale := float(1 << bits)
				for i in block.size():
					bins[2 * i] = roundi(block[i].x * scale)
					bins[2 * i + 1] = roundi(block[i].y * scale)
				if hash.start(HashingContext.HASH_SHA256) != OK or hash.update(bins.to_byte_array()) != OK:
					return false
				precision_hashes[str(bits)] = hash.finish().hex_encode()
		else:
			plain = block
	if FileAccess.file_exists(OTHER):
		var second := FileAccess.get_file_as_bytes(OTHER)
		if not synth.call(&"load_score", second).is_empty():
			return false
		var extra: PackedVector2Array = synth.call(&"render_block", 1024)
		# A drum edit in bars 5-8 must not change the first dry block.
		if extra.size() != 1024 or (extra == plain) != passage or synth.call(&"peak") <= 0.01:
			return false
		var check := HashingContext.new()
		if check.start(HashingContext.HASH_SHA256) != OK or check.update(second) != OK:
			return false
		second_sha = check.finish().hex_encode()
	return (not music.request_state(&"unknown")
		and synth.call(&"trigger_event", "unknown") == -1
		and not synth.call(&"set_intensity", -0.5))


func _section(section: StringName, frame: int) -> void:
	sections.append([section, frame])


func _bar(frame: int, bar: int, score_bar: int, section: StringName) -> void:
	var positions := bars if recording else replay_bars
	positions.append([frame, bar, score_bar, section])


func _interact() -> bool:
	var before: Dictionary = music.diagnostics()
	immediate = music.trigger(&"step")
	quantized = [music.trigger(&"combo"), music.trigger(&"arrival")]
	return (immediate == before.frames and quantized == [53333, 106666]
		and music.set_intensity(0.25))


func _state(mode: StringName, frame: int) -> void:
	changes.append([mode, frame])


func _dispatch(name: StringName, value: float, attack: int = -1) -> bool:
	var actual: int = burst.dispatch(music, name, value, attack, impact and name == &"health")
	if attack != -1:
		quantized.append(actual)
	return actual >= 0


func _bindings(n: int) -> bool:
	if impact and n == 1:
		if (music.strike(&"step", NAN, 0) != -1 or music.strike(&"step", 1, 1.000000001) != -1
				or music.strike(&"combo", 1, 0) != -1 or music.strike(&"step", 0, 0) != -1):
			return false
	if impact and n in [1, 4]:
		var force := 0.25 if n == 1 else 1.0
		var pan := -0.75 if n == 1 else 0.75
		var sent: int = music.strike(&"step", force, pan)
		if sent < 0:
			return false
		burst.inputs.append([sent, {"strike": {"event": "step", "force": force, "pan": pan}}])
	if n == 1:
		return (music.dispatch(&"unknown") == -1 and music.dispatch(&"safe", NAN) == -1
			and music.dispatch(&"danger", 1.000000001) == -1
			and _dispatch(&"danger", 0.75, 53333))
	if n == 4:
		return _dispatch(&"health", 0.625)
	# All three target the same bar. Only the last requested state wins.
	return (_dispatch(&"safe", 1.0) and _dispatch(&"danger", 0.5, 160000)
		and _dispatch(&"safe", 1.0))


func _mixer(n: int) -> bool:
	var info: Dictionary = music.diagnostics()
	var mix: Dictionary = info.mix
	if mix.is_empty() or mix.music <= 0.0:
		return false
	levels.append([info.frames, mix])
	match n:
		1:
			quantized = [music.trigger(&"arrival")]
			return (mix.ambience == 0.0 and mix.effects == 0.0 and quantized == [106666]
				and not music.set_mix(&"unknown", 0.5) and not music.set_mix(&"music", NAN)
				and not music.set_mix(&"effects", 1.000000001)
				and music.set_mix(&"music", 0.5) and _dispatch(&"shelter", 0.75)
				and music.request_state(&"tension"))
		2, 3:
			return mix.ambience > 0.0 and mix.effects == 0.0 and mix.maxDuck == 0.0
		4:
			immediate = music.trigger(&"step")
			return immediate == info.frames and mix.currentDuck > 0.0 and mix.effects > 0.0
		5:
			return (is_equal_approx(mix.maxDuck, 0.45) and mix.currentDuck > 0.0
				and music.request_state(&"explore"))
		6:
			return mix.currentDuck == 0.0 and music.set_mix(&"effects", 0.0)
		7:
			return music.pickup()
		8:
			return mix.currentDuck == 0.0 and mix.effects == levels[6][1].effects
	return true


func _beat(frame: int, bar: int, index: int, mode: StringName) -> void:
	var n := beats.size()
	var expected := &"tension" if bar == (4 if passage else 1) else &"explore"
	var bpm := 84 if passage else 108
	if frame != floori(n * 60.0 * 48000 / bpm) or bar != (n >> 2) or index != n % 4 or mode != expected:
		_fail("wrong beat %s" % str([frame, bar, index, mode]))
		return
	beats.append([frame, bar, index, mode])
	if n == 2 and music.score_path.ends_with("/tracks.bmus"):
		_stall("live")
	if mixer:
		if not _mixer(n):
			_fail("incorrect mixer response at beat %d: %s" % [n, str(levels)])
			return
	elif bound and n in [1, 4, 5]:
		if not _bindings(n):
			_fail("incorrect binding response at beat %d: %s" % [n, str(burst.dispatches)])
	elif n == (13 if passage else 1):
		if ((not stress and not music.pickup()) or not music.request_state(&"tension")
				or (interactive and not _interact())):
			_fail("cue or tension rejected")
	elif n == (17 if passage else 5):
		if not music.request_state(&"explore") or (interactive and not music.set_intensity(1.0)):
			_fail("explore rejected")
	if n == (20 if passage else 8):
		var captured: Dictionary = music.snapshot_with_diagnostics()
		if captured.is_empty():
			_fail("missing performance snapshot")
			return
		var info: Dictionary = captured.output
		recording = false
		var spans := [[&"porch", 0], [&"courtyard", 213333]] if interactive or stress or mixer else []
		if passage:
			spans = [[&"Harbor", 0], [&"OpenSea", 548571]]
		if bound:
			var target := &"storm" if music.score_path.ends_with("/sections.bmus") else &"clouds"
			spans = [[&"porch", 0], [target, 106666], [&"porch", 213333]]
		if sections != spans or not is_finite(bus_peak_db) or bus_peak_db < -80.0:
			_fail("wrong sections or silent bus " + str([sections, bus_peak_db]))
			return
		var rejected := 7 if impact else (3 if bound or mixer else burst.frames.size())
		if changes.size() != 3 or info.peak <= 0.01 or info.peak >= 1.0 or info.rejected != rejected:
			_fail("invalid output " + str(info))
			return
		proof = {
			"beats": beats, "bars": bars, "states": changes, "output": info,
			"score": info.loadedPath, "sha256": FileAccess.get_sha256(info.loadedPath),
			"version": Engine.get_version_info().string, "editor": OS.has_feature("editor"),
			"renderHash": render_hash, "sections": sections, "immediate": immediate,
			"quantized": quantized, "busPeakDb": bus_peak_db, "bursts": burst.frames,
			"secondSha256": second_sha, "precisionHashes": precision_hashes
		}
		if music.score_path.ends_with("/tracks.bmus"):
			# Let the producer advance between capture and use. The take,
			# levels and frame count must still refer to the same prefix.
			OS.delay_msec(160)
			var later: Dictionary = music.diagnostics()
			if later.frames <= info.frames or later.skips != 0:
				_fail("no continuous playback after capture")
				return
			proof["afterCaptureFrames"] = later.frames
		_replay(captured.take)


func _replay(raw: String) -> void:
	var take = JSON.parse_string(raw)
	if not take is Dictionary or take.get("format") != "beaver.take/1":
		_fail("missing performance snapshot")
		return
	var models := "beaver.voices/2" if music.score_path.ends_with("/bowed.bmus") else "beaver.voices/1"
	if music.score_path.ends_with("/backing.bmus"):
		models = "beaver.voices/3"
	if impact or burst.contacts:
		models = "beaver.voices/4"
	if take.get("models") != models:
		_fail("wrong voice compatibility version")
		return
	proof["models"] = models
	var count := 8 if interactive else 3
	if mixer:
		count = 8
		if take.engine != "beaver.clock/3" or take.events.size() != count:
			_fail("missing mixer take")
			return
		var expected := [
			[levels[1][0], {"trigger": "arrival"}],
			[levels[1][0], {"mix": {"bus": "music", "value": 0.5}}],
			burst.inputs[0], [levels[1][0], {"state": "tension"}],
			[levels[4][0], {"trigger": "step"}], [levels[5][0], {"state": "explore"}],
			[levels[6][0], {"mix": {"bus": "effects", "value": 0.0}}],
			[levels[7][0], {"trigger": "pickup"}]
		]
		if take.events != JSON.parse_string(JSON.stringify(expected)):
			_fail("incorrect mixer timeline")
			return
		proof["mixInputs"] = take.events
		proof["levels"] = levels
	if bound:
		count = burst.inputs.size()
		var clock := "beaver.clock/4" if impact else "beaver.clock/2"
		if take.engine != clock or not burst.verify_bindings(take.events):
			_fail("incorrect recorded bindings: " + str([burst.dispatches, take.events]))
			return
		proof["bindingInputs"] = take.events
		proof["dispatches"] = burst.dispatches
		proof["engine"] = take.engine
	if stress:
		count = 2 + 8 * burst.frames.size()
		if not burst.verify(take, proof):
			_fail("incorrect full-pool recording")
			return
	if take.events.size() != count or take.revision != proof.sha256 or take.frames != proof.output.frames:
		_fail("incorrect recorded input stream: " + str([take.frames, proof.output.frames, take.events.size(), count, take.revision == proof.sha256]))
		return
	music.beat.disconnect(_beat)
	music.state_changed.disconnect(_state)
	music.section_changed.disconnect(_section)
	music.beat.connect(_replayed)
	music.replay_finished.connect(_finished)
	if (not music.play_take(raw) or music.request_state(&"tension")
			or ((impact or burst.contacts) and music.strike(&"step", 1.0, 0.0) != -1)
			or (bound and music.dispatch(&"safe") != -1) or (mixer and music.set_mix(&"music", 0.0))):
		_fail("replay invalid or accepted live inputs")
		return
	if device and not burst.watch(music):
		_fail("missing replay generator")
		return
	proof["recordedEvents"] = count


func _replayed(frame: int, bar: int, index: int, mode: StringName) -> void:
	replay_beats.append([frame, bar, index, mode])
	if replay_beats.size() == 3 and (device or music.score_path.ends_with("/tracks.bmus")):
		_stall("replay")


# Stall a synchronous scene callback across two more beats (including a bar
# boundary). Measure the real native generator, not the faster digest passes.
func _stall(stage: String) -> void:
	var before: Dictionary = music.diagnostics()
	var begin := Time.get_ticks_usec()
	OS.delay_msec(1250)
	var elapsed := Time.get_ticks_usec() - begin
	var after: Dictionary = music.diagnostics()
	var reserve := int(after.get("reserveFrames", 0)) - int(before.get("reserveFrames", 0))
	var advanced := int(after.frames) - int(before.frames)
	var consumed := advanced + int(before.get("queued", 0)) - int(after.get("queued", 0))
	var lead := 2304 if device else 6144
	var gap := {
		"stage": stage, "elapsedUs": elapsed, "lead": after.lead,
		"advanced": advanced, "reserve": reserve, "consumed": consumed,
		"skipsBefore": before.skips, "skipsAfter": after.skips,
		"maxPendingBeats": after.get("maxPendingBeats", 0)
	}
	gaps.append(gap)
	print("BEAVER_MUSIC_GAP " + JSON.stringify(gap))
	if (elapsed < 1200000 or before.lead != lead or after.lead != lead
			or before.skips != 0 or after.skips != 0 or advanced != reserve or reserve < 48000
			or consumed < 54000 or gap.maxPendingBeats < 2 or after.queued > lead):
		_fail("generator did not survive scene stall: " + str(gap))


func _finished() -> void:
	if replay_beats != beats or replay_bars != bars:
		_fail("replay beats diverged")
		return
	proof["replayedBeats"] = replay_beats.size()
	var info: Dictionary = music.last_replay_diagnostics()
	var rejected := 2 if impact else (1 if bound or mixer or burst.contacts else 0)
	if (info.skips != 0 or info.rejected != rejected or info.takeFrames != proof.output.frames
			or info.peak != proof.output.peak or info.mix != proof.output.mix):
		_fail("replay output diverged or skipped: " + str(info))
		return
	proof["replayOutput"] = info
	if music.score_path.ends_with("/tracks.bmus") or device:
		if gaps.size() != (1 if device else 2):
			_fail("missing scene stall evidence")
			return
		proof["sceneStalls"] = gaps
	if passage:
		if first_version.is_empty():
			_next_version()
			return
		first_version["second"] = proof
		proof = first_version
	if device:
		if tick_gaps.is_empty() or not is_finite(right_peak_db):
			_fail("no timing or right channel measurement")
			return
		tick_gaps.sort()
		proof["device"] = {
			"output": AudioServer.get_output_device(),
			"mixRate": AudioServer.get_mix_rate(),
			"reportedLatencyMs": AudioServer.get_output_latency() * 1000.0,
			"rightPeakDb": right_peak_db,
			"sceneTicks": tick_gaps.size(),
			"sceneP99Us": tick_gaps[floori(tick_gaps.size() * 0.99)],
			"sceneMaxUs": tick_gaps.back()
		}
		await get_tree().create_timer(0.5).timeout
		if music.playing or not burst.released():
			_fail("live or replay playback/generator not released")
			return
		proof["releasedPairs"] = 2
	# Only after the real player has stopped. Don't count the faster-than-real-time
	# digest pass as a generator run or include it in hardware timing.
	if not device:
		deadline = Time.get_ticks_msec() + 45000
		var paths := [proof.score]
		if not second_sha.is_empty():
			paths.append(OTHER)
		proof["cycles"] = {}
		for path in paths:
			var result := _cycles(path)
			if result.is_empty():
				_fail("cycle or replay mismatch: " + path)
				return
			proof.cycles[path] = result
	print("BEAVER_MUSIC_OK " + JSON.stringify(proof))
	get_tree().create_timer(0.25).timeout.connect(get_tree().quit)


func _next_version() -> void:
	first_version = proof
	proof = {}
	beats = []
	changes = []
	sections = []
	bars = []
	replay_beats = []
	replay_bars = []
	bus_peak_db = -200.0
	recording = true
	deadline = Time.get_ticks_msec() + 40000
	music.beat.disconnect(_replayed)
	music.replay_finished.disconnect(_finished)
	music.beat.connect(_beat)
	music.state_changed.connect(_state)
	music.section_changed.connect(_section)
	if not music.play_score(OTHER):
		_fail("could not start revised score")


func _cycles(path: String) -> Dictionary:
	var synth: RefCounted = ClassDB.instantiate(&"BeaverMusicSynth")
	if not synth.call(&"load_score", FileAccess.get_file_as_bytes(path)).is_empty():
		return {}
	var length := 2240 * 1024 if passage else CYCLE_FRAMES
	var live := _digest(synth, false, length)
	if live.is_empty():
		return {}
	var raw: String = synth.call(&"snapshot")
	var take = JSON.parse_string(raw)
	if not take is Dictionary or take.events.size() != (37 if passage else 61) or take.revision != FileAccess.get_sha256(path):
		return {}
	if not synth.call(&"load_take", raw.to_utf8_buffer()).is_empty() or synth.call(&"take_length") != length:
		return {}
	var replay := _digest(synth, true, length)
	if live != replay:
		return {}
	return {
		"frames": length, "events": take.events.size(), "beats": live.beats,
		"score": take.revision, "take": raw.sha256_text(), "timeline": live.timeline,
		"live": live.audio, "replay": replay.audio
	}


func _digest(synth: RefCounted, replay: bool, length: int) -> Dictionary:
	var audio := HashingContext.new()
	var timeline := HashingContext.new()
	if audio.start(HashingContext.HASH_SHA256) != OK or timeline.start(HashingContext.HASH_SHA256) != OK:
		return {}
	var position := 0
	var n := 0
	var ticks := 0
	while position < length:
		if not replay:
			if n % 64 == 0:
				if impact:
					var left := n % 128 == 0
					if synth.call(&"strike_event", "step", 0.25 if left else 1.0, -0.75 if left else 0.75) != position:
						return {}
				elif split_voice:
					if synth.call(&"trigger_event", "step") != position:
						return {}
				elif not synth.call(&"trigger_pickup"):
					return {}
			if passage:
				if n in [1500, 2050] and not synth.call(&"request_tension", n == 1500):
					return {}
			elif n % 52 == 1 and not synth.call(&"request_tension", n % 156 != 1):
				return {}
		var count := mini(1313 if replay else 1024, length - position)
		var block: PackedVector2Array = synth.call(&"render_block", count)
		if block.size() != count or audio.update(block.to_byte_array()) != OK:
			return {}
		var beat: PackedInt64Array = synth.call(&"take_beat")
		if not beat.is_empty():
			if beat.size() != 5 or timeline.update(beat.to_byte_array()) != OK:
				return {}
			ticks += 1
		position += count
		n += 1
	if ticks != 67 or synth.call(&"peak") <= 0.01:
		return {}
	return {"beats": ticks, "audio": audio.finish().hex_encode(), "timeline": timeline.finish().hex_encode()}


func _process(_delta: float) -> void:
	if device:
		var now := Time.get_ticks_usec()
		if last_tick > 0:
			tick_gaps.append(now - last_tick)
		last_tick = now
		right_peak_db = maxf(right_peak_db, AudioServer.get_bus_peak_volume_right_db(0, 0))
	if stress and recording:
		var error := burst.fill(music)
		if not error.is_empty():
			_fail(error)
	bus_peak_db = maxf(bus_peak_db, AudioServer.get_bus_peak_volume_left_db(0, 0))
	if Time.get_ticks_msec() > deadline:
		_fail("no progress " + str(beats))


func _fail(message: String) -> void:
	push_error(message)
	set_process(false)
	if is_instance_valid(music) and music.has_method(&"stop_score"):
		music.stop_score()
	# Let the audio server retire the stopped playback even on a rejected run.
	get_tree().create_timer(0.5).timeout.connect(get_tree().quit.bind(2))
