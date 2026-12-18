use crate::{Action, Session, Song, State};
use serde_json::{json, Value};

const RAIN: &str = include_str!("../../../resources/music/rain.bmus");
fn config(value: u8) -> Value {
    json!({
        "explore":{"pad":value,"bass":value,"pluck":value},
        "tension":{"pad":value,"bass":value,"pluck":value,"drums":value}
    })
}

fn bare() -> Value {
    let mut score: Value = serde_json::from_str(RAIN).unwrap();
    score["studio"]["rain"] = json!(0);
    score["studio"]["wind"] = json!(0);
    score["performance"]["tracks"] = json!([]);
    score["performance"]["backing"] = config(0);
    score["bars"][0]["melody"] = json!([]);
    score
}

fn render(src: &Value, state: State) -> Vec<[f32; 2]> {
    let song = Song::compile(&src.to_string()).unwrap();
    let mut audio = vec![[0.0; 2]; song.bar_frames(0)];
    song.player(0, state).render(&mut audio);
    audio
}

fn silent(frames: &[[f32; 2]]) -> bool {
    frames.as_flattened().iter().all(|&s| s == 0.0)
}

#[test]
fn every_part_stands_alone_only_in_its_state_and_scales_before_limiting() {
    for (name, state, other) in [
        ("explore", State::Explore, State::Tension),
        ("tension", State::Tension, State::Explore),
    ] {
        let mut score = bare();
        assert!(silent(&render(&score, state)));
        for part in ["pad", "bass", "pluck", "drums"] {
            if part == "drums" && name == "explore" {
                continue;
            }
            score["performance"]["backing"][name][part] = json!(100);
            let full = render(&score, state);
            assert!(!silent(&full), "{name} {part}");
            assert!(silent(&render(&score, other)));
            score["performance"]["backing"][name][part] = json!(50);
            let half = render(&score, state);
            let unlimit = |s: f32| s / (0.68 - 0.8 * s.abs());
            assert!(full
                .as_flattened()
                .iter()
                .zip(half.as_flattened())
                .all(|(&a, &b)| (unlimit(a) * 0.5 - unlimit(b)).abs() < 1e-6));
            score["performance"]["backing"][name][part] = json!(0);
        }
    }
}

#[test]
fn mute_removes_the_drum_grid_but_not_lead_tracks_weather_or_cues() {
    let mut score = bare();
    let original: Value = serde_json::from_str(RAIN).unwrap();
    let mut song = Song::compile(&score.to_string())
        .unwrap()
        .player(0, State::Tension);
    assert!(song.pickup());
    let mut out = vec![[0.0; 2]; 28800];
    song.render(&mut out);
    let mut reference = vec![[0.0; 2]; 28800];
    Song::compile(RAIN)
        .unwrap()
        .render_pickup(0, 0, &mut reference);
    assert!(out == reference && !silent(&out));
    for key in [
        "/bars/0/melody",
        "/performance/tracks",
        "/studio/rain",
        "/studio/wind",
    ] {
        let mut variant = score.clone();
        *variant.pointer_mut(key).unwrap() = original.pointer(key).unwrap().clone();
        for mode in [State::Explore, State::Tension] {
            assert!(!silent(&render(&variant, mode)), "{key}");
        }
    }
    score["performance"]["backing"] = config(100);
    score["performance"]["backing"]["tension"]["drums"] = json!(0);
    let muted = render(&score, State::Tension);
    score["bars"][0]["drums"] = json!("................");
    score["performance"]
        .as_object_mut()
        .unwrap()
        .remove("backing");
    assert!(muted == render(&score, State::Tension));
}

#[test]
fn full_gain_preserves_legacy_mix_and_new_takes_replay_across_block_sizes() -> anyhow::Result<()> {
    let mut src: Value = serde_json::from_str(RAIN)?;
    src["studio"]["instruments"][0]["model"] = json!("bowed");
    let mut live = Session::live(&src.to_string())?;
    let mut expected = vec![[0.0; 2]; 230501];
    live.render(&mut expected[..1234], |_| {});
    live.input(Action::State(State::Tension)).unwrap();
    live.input(Action::Trigger("arrival".into())).unwrap();
    live.render(&mut expected[1234..110010], |_| {});
    live.input(Action::State(State::Explore)).unwrap();
    live.render(&mut expected[110010..], |_| {});
    let old = live.snapshot()?;
    assert!(old.contains("beaver.voices/2"));
    src["performance"]["backing"] = config(100);
    let full = Session::rescore(&old, &src.to_string())?;
    assert!(full.contains("beaver.voices/3"));
    assert!(Session::replay(&full.replace("voices/3", "voices/2")).is_err());
    let replay = |raw: &str| -> anyhow::Result<_> {
        let mut player = Session::replay(raw)?;
        let mut data = vec![[0.; 2]; expected.len()];
        for chunk in data.chunks_mut(733) {
            assert_eq!(player.render(chunk, |_| {}), chunk.len());
        }
        Ok(data)
    };
    assert!(replay(&full)? == expected);
    src["performance"]["backing"]["tension"]["bass"] = json!(0);
    let changed = replay(&Session::rescore(&old, &src.to_string())?)?;
    assert!(changed[..106666] == expected[..106666]);
    assert!(changed[106666..213333] != expected[106666..213333]);
    assert!(changed[213333..] == expected[213333..]);
    Ok(())
}

#[test]
fn invalid_parts_cannot_fall_back_to_the_default_arrangement() {
    for bad in [json!(null), json!(0), json!({}), json!([{}, {}])] {
        let mut score = bare();
        score["performance"]["backing"] = bad;
        assert!(Song::compile(&score.to_string()).is_err());
    }
    for bad in [
        json!(null),
        json!(-1),
        json!(101),
        json!(2.5),
        json!("100"),
        json!({"file":"tone.wav"}),
    ] {
        let mut score = bare();
        score["performance"]["backing"]["explore"]["pad"] = bad;
        assert!(Song::compile(&score.to_string()).is_err());
    }
    let mut score = bare();
    let duplicate = score
        .to_string()
        .replacen("\"pad\":0", "\"pad\":0,\"pad\":0", 1);
    assert!(Song::compile(&duplicate).is_err());
    score["performance"]["backing"]["explore"]["drums"] = json!(20);
    assert!(Song::compile(&score.to_string()).is_err());
    score["performance"]["backing"]["explore"] = json!([1, 2, 3]);
    assert!(Song::compile(&score.to_string()).is_err());
    score["performance"]["backing"] = config(100);
    score["format"] = json!("beaver.music/1");
    score["lead"] = json!("glass");
    score.as_object_mut().unwrap().remove("studio");
    assert!(Song::compile(&score.to_string()).is_err());
}
