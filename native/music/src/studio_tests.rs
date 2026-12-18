use crate::{Song, State, PICKUP_FRAMES};
use serde_json::{json, Value};

const RAIN: &str = include_str!("../../../resources/music/rain.bmus");
const HARBOR: &str = include_str!("../../../resources/music/harbor.bmus");

fn rain() -> Value {
    serde_json::from_str(RAIN).unwrap()
}

#[test]
fn reject_version_confusion_payloads_unknown_references_and_budgets() {
    let mut v1: Value = serde_json::from_str(HARBOR).unwrap();
    for spec in [Value::Null, rain()["studio"].clone()] {
        v1["studio"] = spec;
        assert!(Song::compile(&v1.to_string()).is_err());
    }
    for (key, value) in [
        ("/format", json!("beaver.music/1")),
        ("/studio", Value::Null),
        ("/studio/instruments/0/model", json!("recording")),
        ("/studio/instruments/0/decay", json!(0)),
        ("/studio/instruments/1/id", json!("silk")),
        ("/studio/instruments/0/position", json!(100)),
        ("/studio/instruments/0/pan", json!(-101)),
        ("/studio/pickup/tones", json!([3, 1, 1])),
        ("/studio/pickup/spacing", json!(121)),
        ("/studio/room/size", json!(0)),
        ("/studio/rain", json!(101)),
        ("/lead", json!("unknown")),
        ("/studio/pickup/instrument", json!("unknown")),
        ("/studio/seed", json!(-1)),
    ] {
        let mut bad = rain();
        *bad.pointer_mut(key).unwrap() = value;
        assert!(Song::compile(&bad.to_string()).is_err(), "{key}");
    }
    let mut bad = rain();
    bad["studio"]["instruments"][0]["wave"] = json!("a.ogg");
    assert!(Song::compile(&bad.to_string()).is_err());
}

fn first(raw: &Value) -> Vec<[f32; 2]> {
    let song = Song::compile(&raw.to_string()).unwrap();
    let mut out = vec![[0.0; 2]; 8192];
    song.player(0, State::Explore).render(&mut out);
    out
}

#[test]
fn room_causality_instrument_edit_and_reproducible_weather() {
    let raw = rain();
    let reference = first(&raw);
    for lead in ["jade", "mist"] {
        let mut edited = raw.clone();
        edited["lead"] = json!(lead);
        assert_ne!(first(&edited), reference);
    }
    let mut dry = raw.clone();
    dry["studio"]["room"]["mix"] = json!(0);
    let rendered = first(&dry);
    let delay = crate::RATE * 16 / 343;
    assert_eq!(rendered[..delay], reference[..delay]);
    assert_ne!(rendered, reference);
    let mut other = raw.clone();
    other["studio"]["seed"] = json!(654);
    assert_ne!(first(&other), reference);
    for mut scene in [other, raw] {
        scene["studio"]["wind"] = json!(0);
        scene["studio"]["rain"] = json!(0);
        assert_eq!(first(&scene)[0], [0.0; 2]);
    }
}

#[test]
fn designed_cue_and_background_match_at_seeks_and_irregular_splits() {
    let song = Song::compile(RAIN).unwrap();
    let boundary = song.bar_frames(0);
    let mut out = vec![[0.0; 2]; boundary + 8192];
    let mut player = song.player(0, State::Explore);
    for block in out.chunks_mut(173) {
        player.render(block);
    }
    let mut seek = vec![[0.0; 2]; 8192];
    song.player(1, State::Explore).render(&mut seek);
    assert_eq!(seek, out[boundary..]);
    assert!(out
        .iter()
        .flatten()
        .all(|v| v.is_finite() && v.abs() < 0.86));
    let mut cue = vec![[0.0; 2]; PICKUP_FRAMES + 3];
    song.render_pickup(0, 0, &mut cue);
    assert!(cue[1..64].iter().any(|pair| pair[0].abs() > 1e-4));
    assert!(cue[PICKUP_FRAMES..].iter().flatten().all(|v| *v == 0.0));
    let mut different = rain();
    different["studio"]["pickup"]["instrument"] = json!("mist");
    assert_eq!(first(&different), out[..8192]);
    let mut comparison = cue.clone();
    Song::compile(&different.to_string())
        .unwrap()
        .render_pickup(0, 0, &mut comparison);
    assert_ne!(cue, comparison);
}
