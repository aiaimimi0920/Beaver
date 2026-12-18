use crate::{Action, Bus, Dispatch, MixChange, Session, Song, State, PICKUP_FRAMES, RATE};
use serde_json::{json, Value};

const RAIN: &str = include_str!("../../../resources/music/rain.bmus");

fn score(music: u8, ambience: u8, effects: u8) -> Value {
    let mut score: Value = serde_json::from_str(RAIN).unwrap();
    score["performance"]["mixer"] = json!({
        "music":music,"ambience":ambience,"effects":effects,"duck":60,"recover":200
    });
    score["performance"]["bindings"] = json!([
        {"signal":"shelter","target":"ambience","range":[100,5]},
        {"signal":"pause","target":"music","range":[0,0],"cue":"step"}
    ]);
    score
}

fn mix(bus: Bus, value: f32) -> Action {
    Action::Mix(MixChange { bus, value })
}

#[test]
fn malformed_faders_controls_and_recordings_do_not_reach_playback() {
    for (field, bad) in [
        ("/performance/mixer", json!(null)),
        ("/performance/mixer", json!([100, 100, 100, 0, 500])),
        ("/performance/mixer/recover", json!(49)),
        ("/performance/mixer/recover", json!(2001)),
        ("/performance/mixer/duck", json!(101)),
        ("/performance/mixer/effects", json!(-1)),
        ("/performance/bindings/0/target", json!("unknown")),
        ("/performance/bindings/0/target", json!(null)),
        (
            "/performance/bindings/0",
            json!({"signal":"x","target":"effects","cue":"step"}),
        ),
    ] {
        let mut data = score(100, 50, 80);
        *data.pointer_mut(field).unwrap() = bad;
        assert!(Song::compile(&data.to_string()).is_err(), "{field}");
    }
    let mut data = score(100, 50, 80);
    data["performance"].as_object_mut().unwrap().remove("mixer");
    assert!(Song::compile(&data.to_string()).is_err());
    let mut old = Session::live(RAIN).unwrap();
    assert!(old.input(mix(Bus::Music, 1.0)).is_none());
    old.render(&mut [[0.0; 2]; 4], |_| {});
    let mut forged: Value = serde_json::from_str(&old.snapshot().unwrap()).unwrap();
    forged["events"] = json!([[0,{"mix":{"bus":"music","value":1}}]]);
    assert!(Session::replay(&forged.to_string()).is_err());
    let mut live = Session::live(&score(100, 100, 100).to_string()).unwrap();
    assert!(live.input(mix(Bus::Music, f32::NAN)).is_none());
    live.render(&mut [[0.0; 2]; 4], |_| {});
    let mut take: Value = serde_json::from_str(&live.snapshot().unwrap()).unwrap();
    for bad in [
        json!({"bus":"music","value":1.000000001}),
        json!({"bus":"mic","value":0}),
        json!({"bus":"effects","value":0,"url":"sound.wav"}),
        json!(["ambience", 0.5]),
    ] {
        take["events"] = json!([[0,{"mix":bad}]]);
        assert!(Session::replay(&take.to_string()).is_err());
    }
}

#[test]
fn muted_lanes_are_silent_and_standalone_previews_use_the_authored_effect_fader() {
    for (music, air, wet) in [(0, 0, 0), (0, 100, 0), (100, 0, 0), (0, 0, 74)] {
        let song = Song::compile(&score(music, air, wet).to_string()).unwrap();
        let mut player = song.player(0, State::Explore);
        let mut actual = vec![[0.0; 2]; PICKUP_FRAMES];
        let mut reference = actual.clone();
        player.trigger("step").unwrap();
        player.render(&mut actual);
        let levels = player.mix_levels().unwrap();
        assert_eq!(levels.music > 0.0, music > 0);
        assert_eq!(levels.ambience > 0.0, air > 0);
        assert_eq!(levels.effects > 0.0, wet > 0);
        if wet == 0 {
            assert_eq!(levels.max_duck, 0.0);
            song.player(0, State::Explore).render(&mut reference);
        } else {
            song.render_effect("step", 0, 0, &mut reference).unwrap();
        }
        assert_eq!(
            actual.iter().zip(&reference).position(|(a, b)| a != b),
            None
        );
        song.render_pickup(0, 0, &mut reference);
        assert_eq!(reference.iter().flatten().any(|&v| v != 0.0), wet > 0);
        assert_eq!(
            actual.iter().flatten().any(|&v| v != 0.0),
            music + air + wet > 0
        );
    }
}

#[test]
fn sidechain_follows_attack_not_request_and_recovers_after_last_tail() {
    let song = Song::compile(&score(100, 100, 100).to_string()).unwrap();
    let mut player = song.player(0, State::Explore);
    let mut out = vec![[0.0; 2]; song.bar_frames(0)];
    player.render(&mut out[..123]);
    let mut plain = player.clone();
    assert_eq!(player.trigger("arrival"), Some(106666));
    player.render(&mut out[123..]);
    let mut control = out.clone();
    plain.render(&mut control[123..]);
    assert_eq!(player.mix_levels().unwrap().max_duck, 0.0);
    assert_eq!(out, control);
    player.render(&mut out[..RATE / 125]);
    assert_eq!(player.mix_levels().unwrap().current_duck, 0.6);
    assert!(player.pickup());
    player.render(&mut out[..PICKUP_FRAMES]);
    assert_eq!(player.mix_levels().unwrap().current_duck, 0.6);
    player.render(&mut out[..RATE / 5 - 1]);
    assert!(player.mix_levels().unwrap().current_duck > 0.0);
    player.render(&mut out[..1]);
    assert_eq!(player.mix_levels().unwrap().current_duck, 0.0);
    plain.render(&mut out[..RATE / 125 + PICKUP_FRAMES + RATE / 5]);
    plain.render(&mut control[..777]);
    player.render(&mut out[..777]);
    assert_eq!(out[..777], control[..777]);
}

#[test]
fn ramps_are_exact_and_muted_cues_leave_no_latent_duck_on_unmute() {
    let song = Song::compile(&score(100, 0, 0).to_string()).unwrap();
    let mut player = song.player(0, State::Explore);
    player.pickup();
    let mut output = vec![[0.0; 2]; PICKUP_FRAMES];
    player.render(&mut output);
    assert!(player.set_mix(&MixChange {
        bus: Bus::Effects,
        value: 1.0
    }));
    player
        .dispatch(&Dispatch {
            signal: "shelter".into(),
            value: 1.0,
        })
        .unwrap();
    player.render(&mut output[..1199]);
    assert!(player.current_level(Some(Bus::Effects)) < 1.0);
    player.render(&mut output[..1]);
    assert_eq!(player.current_level(Some(Bus::Effects)), 1.0);
    assert_eq!(player.current_level(Some(Bus::Ambience)), 0.05);
    assert_eq!(player.mix_levels().unwrap().max_duck, 0.0);
}

#[test]
fn three_lanes_and_automation_replay_exactly_in_irregular_blocks() {
    let source = score(84, 42, 90).to_string();
    let mut live = Session::live(&source).unwrap();
    let mut audio = vec![[0.0; 2]; 137771];
    let mut beats = vec![];
    let mut pos = 0;
    for (at, action) in [
        (157, mix(Bus::Music, 0.3)),
        (1111, mix(Bus::Music, 0.84)),
        (4811, Action::Trigger("combo".into())),
        (
            8013,
            Action::Binding(Dispatch {
                signal: "shelter".into(),
                value: 0.825,
            }),
        ),
        (28765, mix(Bus::Effects, 0.65)),
        (91003, Action::Trigger("arrival".into())),
        (96555, mix(Bus::Ambience, 1.0)),
    ] {
        live.render(&mut audio[pos..at], |b| beats.push(b));
        live.input(action).unwrap();
        pos = at;
    }
    live.render(&mut audio[pos..], |b| beats.push(b));
    let raw = live.snapshot().unwrap();
    assert!(raw.contains("beaver.clock/3"));
    let mut replay = Session::replay(&raw).unwrap();
    assert!(replay.input(mix(Bus::Music, 0.0)).is_none());
    let mut copy = vec![[0.0; 2]; audio.len()];
    let mut replayed = vec![];
    for out in copy.chunks_mut(347) {
        replay.render(out, |b| replayed.push(b));
    }
    assert_eq!(audio.iter().zip(&copy).position(|(a, b)| a != b), None);
    assert_eq!(beats, replayed);
    let levels = live.mix_levels().unwrap();
    assert_eq!(live.mix_position(), replay.mix_position());
    assert_eq!(replay.mix_levels(), Some(levels));
    let report = Session::inspect_take(&raw, || false).unwrap();
    assert_eq!(report.mix, Some(levels));
    assert!(levels.max_duck > 0.53 && levels.current_duck < 0.39);
}

#[test]
fn effect_only_binding_measures_the_same_test_attack_across_both_endpoints() {
    let mut raw = score(100, 100, 100);
    raw["performance"]["bindings"] =
        json!([{"signal":"feedback","target":"effects","range":[0,100]}]);
    let report = Song::compile(&raw.to_string())
        .unwrap()
        .inspect(|| false)
        .unwrap();
    let row = &report.bindings[0];
    assert!(matches!(row.target, Some(Bus::Effects)));
    assert_eq!(row.intensity, Some([0, 100]));
    assert_eq!(row.attack_frame, None);
    assert!(row.delta_peak[0] > 0.01);
    assert_eq!(row.delta_peak[1], 0.0);
    assert!(!report.warnings.iter().any(|w| w.contains("feedback")));
}
