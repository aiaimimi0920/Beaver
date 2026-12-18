use crate::{Action, Dispatch, Session, Song, State, MAX_CUES, PICKUP_FRAMES};
use serde_json::{json, Value};

const RAIN: &str = include_str!("../../../resources/music/rain.bmus");

#[path = "strike_tests.rs"]
mod strikes;

fn score() -> Value {
    let mut raw: Value = serde_json::from_str(RAIN).unwrap();
    raw["performance"]["cues"][0] = json!({
        "event":"step","impact":"wood","grid":"now","hz":420,"hardness":65,
        "position":23,"decay":115,"pan":0,"level":72
    });
    raw["studio"]["room"]["mix"] = json!(0);
    raw
}

fn sound(raw: &Value, bar: u32) -> Vec<[f32; 2]> {
    let song = Song::compile(&raw.to_string()).unwrap();
    let mut out = vec![[0.; 2]; PICKUP_FRAMES + 42];
    assert_eq!(song.render_effect("step", bar, 0, &mut out), Some(0));
    assert!(out[1..48].iter().any(|v| v[0].abs() > 0.0001));
    assert!(out.iter().flatten().all(|v| v.is_finite() && v.abs() < 1.0));
    assert!(out[PICKUP_FRAMES - 1..].iter().flatten().all(|v| *v == 0.0));
    out
}

fn energy(data: &[[f32; 2]]) -> f32 {
    data.iter().flatten().map(|v| v * v).sum()
}

#[test]
fn one_contact_has_fixed_resonances_and_seeded_transient_not_three_chord_attacks() {
    let mut raw = score();
    let song = Song::compile(&raw.to_string()).unwrap();
    let bank = &song.performance.as_ref().unwrap().cues;
    assert_eq!(bank[0].tones(0).0.len(), 1);
    assert_eq!(bank[1].tones(0).0.len(), 3);
    let wood = sound(&raw, 0);
    assert!(wood == sound(&raw, 1));
    raw["studio"]["seed"] = json!(0);
    let alternate = sound(&raw, 0);
    assert!(alternate[..192] != wood[..192] && alternate[768..] == wood[768..]);
    raw["performance"]["cues"][0]["impact"] = json!("ceramic");
    let cup = sound(&raw, 0);
    raw["performance"]["cues"][0]["impact"] = json!("metal");
    let metal = sound(&raw, 0);
    assert!(energy(&wood[7200..]) < energy(&cup[7200..]));
    assert!(energy(&cup[7200..]) < energy(&metal[7200..]));
    for (key, value) in [
        ("position", 1),
        ("hz", 2400),
        ("decay", 15),
        ("hardness", 0),
        ("pan", -100),
    ] {
        let mut changed = raw.clone();
        changed["performance"]["cues"][0][key] = json!(value);
        assert!(sound(&changed, 0)[1000..] != metal[1000..], "{key}");
    }
}

#[test]
fn isolated_contact_matches_mixed_bus_across_boundary_and_waiting_grid() {
    for (grid, wait) in [("now", 0), ("beat", 627), ("bar", 627)] {
        let mut raw = score();
        raw["studio"]["room"]["mix"] = json!(100);
        raw["performance"]["cues"][0]["grid"] = json!(grid);
        raw["performance"]["mixer"] =
            json!({"music":0,"ambience":0,"effects":63,"duck":75,"recover":150});
        let song = Song::compile(&raw.to_string()).unwrap();
        let mut player = song.player(0, State::Tension);
        let from = song.bar_frames(0) - 627;
        player.render(&mut vec![[0.; 2]; from]);
        assert_eq!(player.trigger("step"), Some((from + wait) as u64));
        let mut actual = vec![[0.; 2]; PICKUP_FRAMES + wait + 5];
        let mut expected = actual.clone();
        assert_eq!(
            song.render_effect("step", 0, from, &mut expected[wait..]),
            Some(wait)
        );
        for chunk in actual.chunks_mut(131) {
            player.render(chunk);
        }
        assert!(actual == expected && energy(&actual[wait..]) > 1.0);
        assert!((player.mix_levels().unwrap().max_duck - 0.75 * 0.63).abs() < 1e-6);
    }
}

#[test]
fn mixed_pool_binding_replays_exactly_and_switches_version_only_on_declaration() {
    let mut raw = score();
    raw["studio"]["instruments"][1]["model"] = json!("bowed");
    raw["performance"]["bindings"] = json!([{"signal":"contact","cue":"step","section":"clouds"}]);
    raw["performance"]["backing"] = json!({"explore":{"pad":20,"bass":70,"pluck":10},
        "tension":{"pad":20,"bass":70,"pluck":10,"drums":18}});
    let source = raw.to_string();
    let mut live = Session::live(&source).unwrap();
    let hit = || {
        Action::Binding(Dispatch {
            signal: "contact".into(),
            value: 1.0,
        })
    };
    assert_eq!(live.input(hit()), Some(0));
    for i in 1..MAX_CUES {
        let event = if i % 2 == 0 { "step" } else { "pickup" };
        assert_eq!(live.input(Action::Trigger(event.into())), Some(0));
    }
    let mut data = vec![[0.; 2]; 130001];
    live.render(&mut data[..PICKUP_FRAMES - 1], |_| {});
    assert_eq!(live.input(hit()), None);
    live.render(&mut data[PICKUP_FRAMES - 1..PICKUP_FRAMES], |_| {});
    assert_eq!(live.input(hit()), Some(PICKUP_FRAMES as u64));
    live.render(&mut data[PICKUP_FRAMES..], |_| {});
    let take = live.snapshot().unwrap();
    assert!(take.contains("beaver.voices/4") && take.contains("beaver.clock/2"));
    assert!(Session::replay(&take.replace("voices/4", "voices/3")).is_err());
    let mut replay = Session::replay(&take).unwrap();
    let mut out = vec![[0.; 2]; data.len()];
    for block in out.chunks_mut(733) {
        assert_eq!(replay.render(block, |_| {}), block.len());
    }
    assert!(data == out);
    raw["performance"]["cues"][0] =
        serde_json::from_str::<Value>(RAIN).unwrap()["performance"]["cues"][0].take();
    let prev = Session::rescore(&take, &raw.to_string()).unwrap();
    assert!(prev.contains("beaver.voices/3"));
    let restored = Session::rescore(&prev, &source).unwrap();
    assert_eq!(
        serde_json::from_str::<Value>(&restored).unwrap(),
        serde_json::from_str::<Value>(&take).unwrap()
    );
}

#[test]
fn reject_mixed_sources_unknown_materials_and_out_of_range_controls() {
    for (k, v) in [
        ("impact", json!("stone")),
        ("voice", json!("silk")),
        ("degrees", json!([0, 0, 0])),
        ("gap", json!(0)),
        ("register", json!(0)),
        ("url", json!("hit.wav")),
        ("impact", Value::Null),
        ("level", json!(0)),
        ("pan", json!(-101)),
        ("hz", json!(79)),
        ("hz", json!(2401)),
        ("hardness", json!(101)),
        ("position", json!(0)),
        ("position", json!(100)),
        ("decay", json!(14)),
        ("decay", json!(501)),
        ("grid", json!("soon")),
    ] {
        let mut raw = score();
        raw["performance"]["cues"][0][k] = v;
        assert!(Song::compile(&raw.to_string()).is_err(), "{k}");
    }
    let duplicate = score()
        .to_string()
        .replace("\"hz\":420", "\"hz\":420,\"hz\":420");
    assert!(Song::compile(&duplicate).is_err());
    assert!(Song::compile(&RAIN.replace("\"string\"", "\"impact\"")).is_err());
}
