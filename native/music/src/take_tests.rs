use crate::{Action, Session, State, MAX_CUES, MAX_TAKE_BYTES};
use serde_json::{json, Value};

const SCORE: &str = include_str!("../../../resources/music/rain.bmus");

#[test]
fn recording_replays_exact_beats_and_frames_across_host_blocks() {
    let mut live = Session::live(SCORE).unwrap();
    assert!(live.snapshot().is_err());
    let mut beats = vec![];
    let mut expected = vec![[0.0; 2]; 230501];
    let mut render = |session: &mut Session, out: &mut [[f32; 2]]| {
        for chunk in out.chunks_mut(511) {
            assert_eq!(session.render(chunk, |b| beats.push(b)), chunk.len());
        }
    };
    render(&mut live, &mut expected[..761]);
    assert_eq!(live.input(Action::Intensity(1.0)), Some(761));
    assert_eq!(live.input(Action::Trigger("arrival".into())), Some(106666));
    assert_eq!(live.input(Action::Trigger("step".into())), Some(761));
    assert_eq!(live.input(Action::Trigger("missing".into())), None);
    live.input(Action::State(State::Tension)).unwrap();
    let prefix = live.snapshot().unwrap();
    assert!(serde_json::from_str::<Value>(&prefix).unwrap()["events"]
        .as_array()
        .unwrap()
        .is_empty());
    render(&mut live, &mut expected[761..106666]);
    live.input(Action::Trigger("combo".into())).unwrap();
    render(&mut live, &mut expected[106666..107001]);
    live.input(Action::Intensity(0.12345678)).unwrap();
    live.input(Action::State(State::Explore)).unwrap();
    render(&mut live, &mut expected[107001..]);
    let take = live.snapshot().unwrap();
    let raw: Value = serde_json::from_str(&take).unwrap();
    assert_eq!(raw["source"], SCORE);
    assert_eq!(raw["events"].as_array().unwrap().len(), 7);
    assert_eq!(raw["frames"], expected.len());
    assert!(take.len() < 8192);
    let mut replay = Session::replay(&take).unwrap();
    assert!(replay.input(Action::State(State::Tension)).is_none());
    assert!(replay.snapshot().is_err());
    let mut actual = vec![[1.0; 2]; expected.len() + 256];
    let mut timeline = vec![];
    let count: usize = actual
        .chunks_mut(1313)
        .map(|block| replay.render(block, |b| timeline.push(b)))
        .sum();
    assert_eq!(count, expected.len());
    assert_eq!(timeline, beats);
    assert_eq!(actual[..count], expected);
    assert_eq!(actual[count..], [[0.0; 2]; 256]);
    assert_eq!(replay.frame(), count as u64);
}

#[test]
fn version_seed_reference_order_payload_and_polyphony_are_checked_before_playback() {
    let mut live = Session::live(SCORE).unwrap();
    live.render(&mut [[0.0; 2]; 32], |_| {});
    let mut data: Value = serde_json::from_str(&live.snapshot().unwrap()).unwrap();
    assert!(Session::replay(&" ".repeat(MAX_TAKE_BYTES + 1)).is_err());
    for (field, bad) in [
        ("format", json!("beaver.take/2")),
        ("models", json!("bad")),
        ("rate", json!(44100)),
        ("engine", json!("future")),
        ("seed", json!(1)),
        ("source", json!(format!("{SCORE} "))),
        ("revision", json!("abc")),
        ("frames", json!(0)),
        ("frames", json!(28800001)),
        ("events", json!([[32,{"trigger":"pickup"}]])),
        ("events", json!([[0,{"trigger":"ghost"}]])),
        ("events", json!([[0,{"intensity":-0.01}]])),
        (
            "events",
            json!([[4,{"state":"explore"}],[3,{"state":"tension"}]]),
        ),
        (
            "events",
            json!(vec![json!([0,{"trigger":"arrival"}]); MAX_CUES + 1]),
        ),
        ("events", json!(vec![json!([0,{"state":"explore"}]); 2049])),
        ("events", json!([[0,{"trigger":"step","file":"a.wav"}]])),
        ("events", json!([[0,{"audio":"OggS"}]])),
    ] {
        let mut modified = data.clone();
        modified[field] = bad;
        assert!(Session::replay(&modified.to_string()).is_err(), "{field}");
    }
    data["payload"] = json!("OggS");
    assert!(Session::replay(&data.to_string()).is_err());
}

#[test]
fn capture_budget_never_stops_game_or_publishes_truncated_history() {
    let mut live = Session::live(SCORE).unwrap();
    for _ in 0..2049 {
        assert!(live.input(Action::State(State::Tension)).is_some());
    }
    assert_eq!(live.render(&mut [[0.0; 2]; 32], |_| {}), 32);
    assert!(live.snapshot().is_err());
    assert_eq!(live.input(Action::Trigger("pickup".into())), Some(32));
}

#[test]
fn rescore_preserves_input_text_and_recomputes_clock_seed_and_sound() -> anyhow::Result<()> {
    let start = |source: &str| -> anyhow::Result<_> {
        let mut live = Session::live(source)?;
        live.input(Action::Intensity(0.125)).unwrap();
        live.input(Action::State(State::Tension)).unwrap();
        live.input(Action::Trigger("step".into())).unwrap();
        let mut out = vec![[0.0; 2]; 5432];
        live.render(&mut out, |_| {});
        Ok((live.snapshot()?, out))
    };
    let (raw, original) = start(SCORE)?;
    let raw = raw.replace("0.125", "1.25000e-1");
    let mut score: Value = serde_json::from_str(SCORE)?;
    score["studio"]["seed"] = json!(777);
    score["performance"]["mixer"] =
        json!({"music":10,"effects":0,"ambience":0,"duck":0,"recover":100});
    let source = score.to_string();
    let new = Session::rescore(&raw, &source)?;
    assert!(new.contains("1.25000e-1"));
    let a: Value = serde_json::from_str(&raw)?;
    let b: Value = serde_json::from_str(&new)?;
    for key in ["events", "frames", "rate", "models", "format"] {
        assert_eq!(a[key], b[key]);
    }
    assert_eq!(b["source"], source);
    assert_eq!(b["seed"], 777);
    assert_eq!(b["engine"], "beaver.clock/3");
    assert_ne!(b["revision"], a["revision"]);
    assert_eq!(
        Session::inspect_take(&new, || false)?.mix.unwrap().effects,
        0.0
    );
    let (_, expected) = start(&source)?;
    assert_ne!(expected, original);
    for (record, output) in [(&new, &expected), (&raw, &original)] {
        let mut actual = vec![[0.0; 2]; output.len()];
        let mut replay = Session::replay(record)?;
        for block in actual.chunks_mut(719) {
            replay.render(block, |_| {});
        }
        assert_eq!(actual, *output);
    }
    Ok(())
}

#[test]
fn rescore_never_repairs_invalid_takes_or_drops_incompatible_controls() -> anyhow::Result<()> {
    let mut live = Session::live(SCORE)?;
    live.render(&mut [[0.0; 2]; 1], |_| {});
    let empty = live.snapshot()?;
    assert!(Session::rescore(&empty.replace("2147", "2148"), SCORE).is_err());
    assert!(Session::rescore(&empty, "OggS").is_err());
    let padded = empty.replace(
        "\"events\":[]",
        &format!("\"events\":[{}]", " ".repeat(MAX_TAKE_BYTES - empty.len())),
    );
    Session::replay(&padded)?;
    assert!(Session::rescore(&padded, &format!("{SCORE} "))
        .unwrap_err()
        .to_string()
        .contains("256 KiB"));
    let mut take: Value = serde_json::from_str(&empty)?;
    take["frames"] = json!(40001);
    let mut events = vec![json!([1, {"trigger":"step"}]); MAX_CUES];
    events.push(json!([40000, {"trigger":"step"}]));
    take["events"] = json!(events);
    let raw = take.to_string();
    Session::replay(&raw)?;
    let later = SCORE.replace("\"now\"", "\"bar\"");
    let error = Session::rescore(&raw, &later).unwrap_err().to_string();
    assert!(error.contains("第 9 个事件超出复音预算"), "{error}");
    let error = Session::rescore(&raw, &SCORE.replace("step", "tap"))
        .unwrap_err()
        .to_string();
    assert!(error.contains("第 1 个音效不存在"), "{error}");
    let mut score: Value = serde_json::from_str(SCORE)?;
    score["performance"]["bindings"] = json!([{"signal":"fog","cue":"step"}]);
    let mut live = Session::live(&score.to_string())?;
    live.input(Action::Binding(crate::Dispatch {
        signal: "fog".into(),
        value: 1.0,
    }))
    .unwrap();
    live.render(&mut [[0.0; 2]; 17], |_| {});
    let error = Session::rescore(&live.snapshot()?, SCORE)
        .unwrap_err()
        .to_string();
    assert!(error.contains("第 1 个游戏绑定不存在"), "{error}");
    Ok(())
}
