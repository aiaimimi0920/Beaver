use crate::{Action, Dispatch, Session, Song, State, MAX_CUES};
use serde_json::{json, Value};

const RAIN: &str = include_str!("../../../resources/music/rain.bmus");

fn score(bindings: Value) -> String {
    let mut song: Value = serde_json::from_str(RAIN).unwrap();
    song["performance"]["bindings"] = bindings;
    song.to_string()
}

fn source() -> String {
    score(json!([
        {"signal":"danger","state":"tension","range":[20,100],"cue":"combo"},
        {"signal":"safe","state":"explore","range":[35,35],"cue":"pickup"},
        {"signal":"health","range":[100,0]}
    ]))
}

fn binding(name: &str, value: f32) -> Action {
    Action::Binding(Dispatch {
        signal: name.into(),
        value,
    })
}

#[test]
fn reject_ambiguous_names_empty_actions_external_data_and_bad_endpoints() {
    for bad in [
        json!(null),
        json!([["signal", "tension"]]),
        json!([{"signal":"empty"}]),
        json!([{"signal":"sound.mp3","cue":"pickup"}]),
        json!([{"signal":"a","cue":"missing"}]),
        json!([{"signal":"a","section":"missing"}]),
        json!([{"signal":"a","section":"all"}]),
        json!([{"signal":"a","section":"porch","destination":4}]),
        json!([{"signal":"a","cue":"step","script":"x"}]),
        json!([{"signal":"a","state":"unknown"}]),
        json!([{"signal":"a","range":[10,101]}]),
        json!([{"signal":"a","range":[10]}]),
        json!([{"signal":"a","state":null,"range":[10,10]}]),
        json!([{"signal":"a","cue":"step"},{"signal":"a","cue":"combo"}]),
        json!((0..17)
            .map(|i| json!({"signal":format!("s{i}"),"cue":"step"}))
            .collect::<Vec<_>>()),
    ] {
        assert!(Song::compile(&score(bad.clone())).is_err(), "{bad}");
    }
    let mut original = Session::live(RAIN).unwrap();
    assert_eq!(original.input(binding("step", 1.0)), None);
    original.render(&mut [[0.0; 2]; 1], |_| {});
    assert!(original.snapshot().unwrap().contains("beaver.clock/1"));
}

#[test]
fn bound_controls_match_manual_actions_and_replay_original_inputs_across_blocks() {
    let mut live = Session::live(&source()).unwrap();
    let mut manual = Session::live(RAIN).unwrap();
    let mut samples = vec![[0.0; 2]; 230501];
    let mut expected = samples.clone();
    let mut beats = vec![];
    let mut run = |start: usize, end: usize, a: &mut Session, b: &mut Session| {
        for chunk in samples[start..end].chunks_mut(511) {
            a.render(chunk, |beat| beats.push(beat));
        }
        b.render(&mut expected[start..end], |_| {});
    };
    run(0, 33777, &mut live, &mut manual);
    assert_eq!(live.input(binding("danger", 0.75)), Some(53333));
    manual.input(Action::Trigger("combo".into())).unwrap();
    manual.input(Action::State(State::Tension)).unwrap();
    manual.input(Action::Intensity(0.8)).unwrap();
    run(33777, 120001, &mut live, &mut manual);
    assert_eq!(live.input(binding("health", 0.625)), Some(120001));
    manual.input(Action::Intensity(0.375)).unwrap();
    run(120001, 150017, &mut live, &mut manual);
    assert_eq!(live.input(binding("safe", 1.0)), Some(150017));
    manual.input(Action::Trigger("pickup".into())).unwrap();
    manual.input(Action::State(State::Explore)).unwrap();
    manual.input(Action::Intensity(0.35)).unwrap();
    run(150017, 230501, &mut live, &mut manual);
    assert_eq!(samples, expected);
    let raw = live.snapshot().unwrap();
    let take: Value = serde_json::from_str(&raw).unwrap();
    assert_eq!(take["engine"], "beaver.clock/2");
    assert_eq!(
        take["events"][0],
        json!([33777, {"binding":{"signal":"danger","value":0.75}}])
    );
    let mut replay = Session::replay(&raw).unwrap();
    assert_eq!(replay.input(binding("danger", 0.5)), None);
    let mut replayed = vec![];
    expected.fill([0.0; 2]);
    for chunk in expected.chunks_mut(1313) {
        replay.render(chunk, |beat| replayed.push(beat));
    }
    assert_eq!(replayed, beats);
    assert_eq!(samples, expected);
    let report = Session::inspect_take(&raw, || false).unwrap();
    assert_eq!((report.changes, report.events), (2, 3));
}

#[test]
fn pool_rejection_is_atomic_and_replay_rechecks_all_references_and_slots() {
    let mut live = Session::live(&source()).unwrap();
    let mut plain = Session::live(RAIN).unwrap();
    for session in [&mut live, &mut plain] {
        for _ in 0..MAX_CUES {
            session.input(Action::Trigger("step".into())).unwrap();
        }
    }
    assert_eq!(live.input(binding("danger", 1.0)), None);
    assert_eq!(live.input(binding("missing", 0.0)), None);
    for v in [-0.01, 1.01, f32::NAN, f32::INFINITY] {
        assert_eq!(live.input(binding("health", v)), None);
    }
    let mut a = [[0.0; 2]; 2048];
    let mut b = a;
    for _ in 0..60 {
        live.render(&mut a, |_| {});
        plain.render(&mut b, |_| {});
        assert_eq!(a, b);
    }
    let mut take: Value = serde_json::from_str(&live.snapshot().unwrap()).unwrap();
    assert_eq!(take["events"].as_array().unwrap().len(), MAX_CUES);
    take["events"].as_array_mut().unwrap().push(Value::Null);
    for input in [
        json!({"signal":"danger","value":0.1}),
        json!({"signal":"health","value":1.000000001}),
        json!({"signal":"none","value":0}),
        json!(["health", 0.5]),
        json!({"signal":"health","value":0,"audio":"x"}),
    ] {
        take["events"][MAX_CUES] = json!([1,{"binding":input}]);
        assert!(Session::replay(&take.to_string()).is_err());
    }
    take["events"][MAX_CUES] = json!([1,{"binding":{"signal":"health","value":0.25}}]);
    Session::replay(&take.to_string()).unwrap();
    take["engine"] = json!("beaver.clock/1");
    assert!(Session::replay(&take.to_string()).is_err());
}

#[test]
fn check_measures_both_endpoints_and_reports_queued_binding_at_cut() {
    let song = Song::compile(&source()).unwrap();
    let report = song.inspect(|| false).unwrap();
    let danger = &report.bindings[0];
    assert_eq!(danger.intensity, Some([20, 100]));
    assert_eq!(danger.attack_frame, Some(106666));
    assert!(danger.delta_peak.iter().all(|d| *d > 0.01));
    assert_eq!(report.bindings[1].attack_frame, Some(101866));
    assert_eq!(report.bindings[2].intensity, Some([100, 0]));
    assert_eq!(report.bindings[2].attack_frame, None);
    let mut live = Session::live(&source()).unwrap();
    live.render(&mut [[0.0; 2]; 1], |_| {});
    live.input(binding("danger", 0.5)).unwrap();
    live.render(&mut [[0.0; 2]; 1], |_| {});
    let report = Session::inspect_take(&live.snapshot().unwrap(), || false).unwrap();
    assert_eq!(report.unplayed, ["combo"]);
}

#[test]
fn navigation_matches_written_out_arrangement_including_queued_attack_and_tail() {
    let mut score: Value = serde_json::from_str(RAIN).unwrap();
    score["performance"]["bindings"] = json!([
        {"signal":"rise","state":"tension","section":"clouds"},
        {"signal":"return","state":"explore","section":"porch"},
        {"signal":"other","section":"courtyard"}
    ]);
    score["performance"]["tracks"][2]["section"] = json!("clouds");
    let mut live = Session::live(&score.to_string()).unwrap();
    // Independent linear reference: copy the desired bars, not the player cursor.
    // Keep absolute weather, stream variation and fractional grid rounding intact.
    let bars = score["bars"].clone();
    for (i, index) in [0_usize, 4, 5, 0].into_iter().enumerate() {
        score["bars"][i] = bars[index].clone();
    }
    score["performance"]["bindings"] = json!([]);
    score["performance"]["sections"] = json!([
        {"name":"porch","bars":1},{"name":"clouds","bars":2},{"name":"back","bars":1},{"name":"courtyard","bars":4}
    ]);
    let mut written = Session::live(&score.to_string()).unwrap();
    let mut audio = vec![[0.0; 2]; 350123];
    let mut reference = audio.clone();
    let mut beats = vec![];
    let mut cursor = 0;
    for end in [44567, 106000, 117531, 277777, 350123] {
        live.render(&mut audio[cursor..end], |b| beats.push(b));
        written.render(&mut reference[cursor..end], |_| {});
        cursor = end;
        if end == 44567 || end == 106000 || end == 117531 {
            let cue = if end == 44567 { "arrival" } else { "pickup" };
            for s in [&mut live, &mut written] {
                s.input(Action::Trigger(cue.into())).unwrap();
            }
        }
        if end == 106000 {
            live.input(binding("other", 1.0)).unwrap();
            live.input(binding("rise", 1.0)).unwrap();
            written.input(Action::State(State::Tension)).unwrap();
        }
        if end == 277777 {
            live.input(binding("return", 1.0)).unwrap();
            written.input(Action::State(State::Explore)).unwrap();
        }
    }
    let positions: Vec<_> = beats
        .iter()
        .filter(|b| b.beat == 0)
        .map(|b| (b.frame, b.bar, b.score_bar))
        .collect();
    assert_eq!(
        positions,
        [(0, 0, 0), (106666, 1, 4), (213333, 2, 5), (320000, 3, 0)]
    );
    assert_eq!(audio.iter().zip(&reference).position(|(a, b)| a != b), None);
    let mut replay = Session::replay(&live.snapshot().unwrap()).unwrap();
    let mut replay_beats = vec![];
    for chunk in reference.chunks_mut(733) {
        replay.render(chunk, |b| replay_beats.push(b));
    }
    assert_eq!(beats, replay_beats);
    assert_eq!(audio.iter().zip(&reference).position(|(a, b)| a != b), None);
}
