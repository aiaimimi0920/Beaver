use crate::{Song, State, PICKUP_FRAMES, RATE};
use serde_json::{json, Value};

const SCORE: &str = include_str!("../../../resources/music/rain.bmus");

#[test]
fn all_legal_rotations_fit_the_layer_mixer_at_grid_crossings() {
    for pulses in 1..=16 {
        for rotation in 0..16 {
            let steps = crate::performance::pulse_steps(pulses, rotation).collect::<Vec<_>>();
            assert_eq!(steps.len(), pulses as usize);
            for length in 1..=16_u8.min(32 / pulses) {
                for step in 0..16 {
                    let sounding = steps
                        .iter()
                        .filter(|&&s| s <= step && s + length > step)
                        .count();
                    let next = usize::from(steps.contains(&(step + 1)));
                    assert!(
                        sounding <= 2 && sounding + next <= 3,
                        "pulses={pulses} rotation={rotation} length={length} step={step}"
                    );
                }
            }
        }
    }
}

#[test]
fn timing_and_chord_are_chosen_at_the_attack_not_at_request() {
    let song = Song::compile(SCORE).unwrap();
    let mut player = song.player(0, State::Explore);
    let boundary = song.bar_frames(0);
    let mut head = vec![[0.0; 2]; boundary - 123];
    player.render(&mut head);
    assert_eq!(player.trigger("unknown"), None);
    assert_eq!(player.trigger("arrival"), Some(boundary as u64));
    let mut actual = vec![[0.0; 2]; 123 + PICKUP_FRAMES];
    player.render(&mut actual);
    let mut dry = vec![[0.0; 2]; actual.len()];
    let mut plain = song.player(0, State::Explore);
    plain.render(&mut head);
    plain.render(&mut dry);
    assert_eq!(actual[..123], dry[..123]);
    assert_ne!(actual[123..], dry[123..]);
    let mut at_boundary = song.player(1, State::Explore);
    assert_eq!(at_boundary.trigger("arrival"), Some(boundary as u64));
    let mut expected = vec![[0.0; 2]; PICKUP_FRAMES];
    at_boundary.render(&mut expected);
    assert_eq!(actual[123..], expected);
    let mut late = expected.clone();
    assert_eq!(
        song.render_effect("arrival", 0, boundary - 123, &mut late),
        Some(123)
    );
    let mut next = expected.clone();
    assert_eq!(song.render_effect("arrival", 1, 0, &mut next), Some(0));
    assert_eq!(late, next);
    assert_eq!(
        song.render_effect("combo", 0, 1, &mut next),
        Some(60 * RATE / 108 - 1)
    );
}

#[test]
fn same_events_and_seed_match_across_host_blocks() {
    let song = Song::compile(SCORE).unwrap();
    assert_eq!(song.section(0), Some("porch"));
    assert_eq!(song.section(2), Some("courtyard"));
    assert_eq!(song.section(12), Some("clouds"));
    let perform = |size| {
        let mut player = song.player(0, State::Tension);
        assert!(!player.set_intensity(f32::NAN));
        assert!(!player.set_intensity(1.1));
        let mut result = vec![[0.0; 2]; song.bar_frames(0) + 2000];
        player.render(&mut result[..109]);
        assert!(player.set_intensity(0.0));
        assert_eq!(player.trigger("step"), Some(109));
        assert_eq!(player.trigger("combo"), Some(26666));
        assert_eq!(player.trigger("arrival"), Some(106666));
        for chunk in result[109..].chunks_mut(size) {
            player.render(chunk);
        }
        result
    };
    assert_eq!(perform(128), perform(1777));
}

#[test]
fn layers_honor_intensity_and_distinguish_fixed_from_stream() {
    let mut raw: Value = serde_json::from_str(SCORE).unwrap();
    raw["studio"]["wind"] = json!(0);
    raw["studio"]["rain"] = json!(0);
    raw["bpm"] = json!(120);
    let render = |score: &Value, bar, quiet| {
        let song = Song::compile(&score.to_string()).unwrap();
        let mut p = song.player(bar, State::Tension);
        let mut block = vec![[0.0; 2]; song.bar_frames(bar)];
        if quiet {
            assert!(p.set_intensity(0.0));
        }
        p.render(&mut block);
        block
    };
    let mut fixed = raw.clone();
    fixed["performance"]["tracks"][2]["variation"] = json!("fixed");
    assert_eq!(render(&fixed, 0, false), render(&fixed, 8, false));
    assert_ne!(render(&raw, 0, false), render(&raw, 8, false));
    let muted = render(&raw, 0, true);
    raw.as_object_mut().unwrap().remove("performance");
    let base = render(&raw, 0, false);
    assert_ne!(muted[..1200], base[..1200]);
    assert_eq!(muted[1200..], base[1200..]);
}

#[test]
fn reject_unresolvable_or_unbounded_performances() {
    for (path, value) in [
        ("/performance/sections/0/bars", json!(6)),
        ("/performance/tracks/1/section", json!("missing")),
        ("/performance/cues/1/event", json!("step")),
        ("/performance/cues/2/grid", json!("tick")),
        ("/performance/cues/0/voice", json!("missing")),
        ("/performance/intensity", json!(101)),
        ("/performance/tracks/0/pulses", json!(16)),
        ("/performance/tracks/0/degrees", json!([])),
        ("/performance/tracks/0/register", json!(3)),
        ("/performance", Value::Null),
    ] {
        let mut bad: Value = serde_json::from_str(SCORE).unwrap();
        *bad.pointer_mut(path).unwrap() = value;
        assert!(Song::compile(&bad.to_string()).is_err(), "{path}");
    }
}
