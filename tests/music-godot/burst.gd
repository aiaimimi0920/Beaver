extends RefCounted
## Input timestamps, full-pool bursts and lifetimes on the real player.

var frames := []
var contacts := false
var _attacks := []
var _objects: Array[WeakRef] = []
var inputs := []
var dispatches := []


# The background producer may advance while a scene callback is running.
# Bracket each input independently; a diagnostic read isn't an input receipt.
func dispatch(music: Node, action: StringName, value: float, attack: int, lag: bool) -> int:
	var before: int = music.diagnostics().frames
	if lag:
		OS.delay_msec(130)
	var actual: int = music.dispatch(action, value)
	var after: int = music.diagnostics().frames
	dispatches.append([inputs.size(), before, actual, after])
	inputs.append([actual, {"binding": {"signal": String(action), "value": value}}])
	if actual < before or (lag and actual == before):
		return -1
	if attack == -1:
		return actual if actual <= after else -1
	return actual if actual == attack else -1


func verify_bindings(events: Array) -> bool:
	if events.size() != inputs.size():
		return false
	var expected := inputs.duplicate(true)
	for row in dispatches:
		var i: int = row[0]
		var sent: float = events[i][0]
		if sent < row[1] or sent > row[3] or sent != floorf(sent):
			return false
		# Only danger returns a future attack rather than the input frame.
		# Check the beat independently of the returned and recorded times.
		if expected[i][1].binding.signal == "danger":
			var beat := ceili(sent * 108.0 / (60.0 * 48000))
			if row[2] != floori(beat * 60.0 * 48000 / 108.0):
				return false
			expected[i][0] = sent
	return events == JSON.parse_string(JSON.stringify(expected))


func watch(music: Node) -> bool:
	var sink: AudioStreamPlayback = music.get_stream_playback()
	if not sink is AudioStreamGeneratorPlayback:
		return false
	var owner = sink.get_meta(&"_beaver_generator", null)
	if not owner is AudioStreamGenerator:
		return false
	_objects.append(weakref(sink))
	_objects.append(weakref(owner))
	return true


func released() -> bool:
	if _objects.size() != 4:
		return false
	for observation in _objects:
		if observation.get_ref() != null:
			return false
	return true


func fill(music: Node) -> String:
	var at: int = music.diagnostics().frames
	if not _attacks.is_empty() and at - _attacks.back() < 28800:
		return ""
	for i in 8:
		var event := "step" if i == 0 else "tone%d" % i
		var accepted: int
		if contacts:
			# A worker may advance between two API calls. Keep the real
			# accepted frame, not the diagnostics snapshot from before them.
			accepted = music.strike(StringName(event), (i + 1) / 8.0, (i - 3.5) / 3.5)
			if accepted < at or (i > 0 and accepted < _attacks.back()):
				return "missed immediate strike " + event
		else:
			accepted = music.trigger(StringName(event))
			if accepted != at:
				return "missed full-pool attack " + event
		if i == 0:
			frames.append(accepted)
		_attacks.append(accepted)
	var ninth: bool = music.strike(&"step", 1.0, 0.0) != -1 if contacts else music.pickup()
	return "accepted ninth simultaneous cue" if ninth else ""


func verify(take: Dictionary, proof: Dictionary) -> bool:
	if frames.size() < 6 or take.events.size() != _attacks.size() + 2:
		return false
	var states := []
	var strikes := []
	var triggered := 0
	for entry in take.events:
		var action: Dictionary = entry[1]
		if action.has("state"):
			states.append(action.state)
			continue
		if triggered >= _attacks.size() or entry[0] != _attacks[triggered]:
			return false
		var slot := triggered % 8
		var expected := "step" if slot == 0 else "tone%d" % slot
		if contacts:
			if not action.has("strike") or action.strike.event != expected:
				return false
			strikes.append(entry)
		elif action.get("trigger") != expected:
			return false
		triggered += 1
	if contacts:
		# The independent Rust check also compares every f32 force and pan.
		proof["strikes"] = strikes
		proof["engine"] = take.engine
	return triggered == frames.size() * 8 and states == ["tension", "explore"]
