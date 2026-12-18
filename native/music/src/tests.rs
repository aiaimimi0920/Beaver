use crate::{Song, State, PICKUP_FRAMES, RATE};
use serde_json::json;

const SCORE: &str = include_str!("../../../resources/music/harbor.bmus");

#[test]
fn malformed_or_unbounded_scores_never_compile() {
    let score: serde_json::Value = serde_json::from_str(SCORE).unwrap();
    for (field, value) in [
        ("format", json!("beaver.music/99")),
        ("bpm", json!(0)),
        ("tonic", json!(255)),
        ("lead", json!("samples")),
        ("scale", json!("?")),
        ("bars", json!([])),
        ("bars", json!([[0, [], "................"]])),
        ("bars", json!(vec![score["bars"][0].clone(); 33])),
        ("recording", json!("res://track.ogg")),
    ] {
        let mut bad = score.clone();
        bad[field] = value;
        assert!(Song::compile(&bad.to_string()).is_err(), "{field}");
    }
    for (field, value) in [
        ("root", json!(7)),
        ("drums", json!("................x")),
        ("melody", json!([[15, 1, 2]])),
        ("melody", json!([[0, 15, 2]])),
        ("melody", json!([[1, 0, 2], [2, 1, 1]])),
        ("melody", json!([[0, 1, 0]])),
        ("melody", json!([[255, 1, 255]])),
        ("url", json!("track.wav")),
    ] {
        let mut bad = score.clone();
        bad["bars"][0][field] = value;
        assert!(Song::compile(&bad.to_string()).is_err(), "{field}");
    }
    for bad in [
        "RIFF....WAVE",
        "OggS",
        "ID3",
        "{}",
        r#"["beaver.music/1",108,53,"minor","glass",[{"root":1,"melody":[],"drums":"................"}]]"#,
    ] {
        assert!(Song::compile(bad).is_err());
    }
    assert!(Song::compile(&format!("{SCORE}{}", " ".repeat(crate::MAX_BYTES))).is_err());
}

fn check_signal(frames: &[[f32; 2]]) {
    let mut sum = 0.0;
    let mut dc = 0.0;
    for &v in frames.iter().flatten() {
        assert!(v.is_finite() && v.abs() < 0.86);
        sum += v * v;
        dc += v;
    }
    assert!(sum / frames.len() as f32 > 0.0001);
    assert!((dc / frames.len() as f32).abs() < 0.002);
}

#[test]
fn sample_clock_survives_irregular_blocks_and_last_request_wins_at_bar() {
    let song = Song::compile(&SCORE.replace("108", "137")).unwrap();
    let first = song.bar_frames(0);
    let second = song.bar_frames(1);
    let mut actual = vec![[0.0; 2]; first + second + 17];
    let mut stream = song.player(0, State::Explore);
    stream.render(&mut actual[..101]);
    stream.request(State::Tension);
    stream.request(State::Explore);
    stream.request(State::Tension);
    for block in actual[101..first + second - 2].chunks_mut(173) {
        stream.render(block);
    }
    assert_eq!(stream.position(), (1, second - 2, State::Tension));
    stream.request(State::Explore);
    stream.render(&mut actual[first + second - 2..]);
    assert_eq!(stream.position(), (2, 17, State::Explore));
    let mut expected = actual.clone();
    song.player(0, State::Explore)
        .render(&mut expected[..first]);
    song.player(1, State::Tension)
        .render(&mut expected[first..first + second]);
    song.player(2, State::Explore)
        .render(&mut expected[first + second..]);
    assert_eq!(actual, expected);
    assert_eq!((actual[first - 1], actual[first]), ([0.0; 2], [0.0; 2]));
    assert_eq!(
        (0..137).map(|i| song.bar_frames(i)).sum::<usize>(),
        240 * RATE
    );
}

#[test]
fn eight_bars_loop_without_silence_or_clipping_and_drums_are_local() {
    let song = Song::compile(SCORE).unwrap();
    assert_eq!(song.bar_count(), 8);
    for bar in 0..=8 {
        let mut quiet = vec![[0.0; 2]; song.bar_frames(bar)];
        let mut loud = quiet.clone();
        song.player(bar, State::Explore).render(&mut quiet);
        song.player(bar, State::Tension).render(&mut loud);
        check_signal(&quiet);
        check_signal(&loud);
        assert_ne!(quiet, loud);
        assert_eq!(quiet.last(), Some(&[0.0, 0.0]));
    }
    let edit = Song::compile(&SCORE.replacen("k.h.s.h.k.kh.s.h", "................", 1)).unwrap();
    for (i, state, changed) in [
        (0, State::Explore, false),
        (0, State::Tension, true),
        (1, State::Tension, false),
    ] {
        let mut a = vec![[0.0; 2]; 4096];
        let mut b = a.clone();
        song.player(i, state).render(&mut a);
        edit.player(i, state).render(&mut b);
        assert_eq!(a != b, changed);
    }
}

#[test]
fn pickup_sounds_immediately_follows_chord_and_has_a_bounded_tail() {
    let song = Song::compile(SCORE).unwrap();
    let mut a = vec![[0.0; 2]; PICKUP_FRAMES + 24];
    let mut b = a.clone();
    song.render_pickup(0, 0, &mut a);
    song.render_pickup(1, 0, &mut b);
    assert!(a[1..64].iter().any(|frame| frame[0].abs() > 0.0001));
    assert_ne!(a, b);
    check_signal(&a);
    assert!(a[PICKUP_FRAMES..].iter().flatten().all(|v| *v == 0.0));
    song.render_pickup(8, 101, &mut b[101..]);
    assert_eq!(a[101..], b[101..]);
}

#[test]
fn live_beats_and_overlapping_cues_do_not_depend_on_buffer_size() {
    let song = Song::compile(&SCORE.replace("108", "137")).unwrap();
    let end = song.bar_frames(0);
    let render = |size| {
        let mut player = song.player(0, State::Explore);
        let mut frames = vec![[0.0; 2]; end + PICKUP_FRAMES + 16];
        let mut beats = Vec::new();
        let mut previous = 0;
        for at in [end - 13, end, frames.len()] {
            for block in frames[previous..at].chunks_mut(size) {
                player.render_events(block, |beat| beats.push(beat));
            }
            assert_eq!(player.frame_position(), at as u64);
            if at == end - 13 {
                player.request(State::Tension);
                assert!(player.pickup());
            } else if at == end {
                for _ in 1..crate::MAX_CUES {
                    assert!(player.pickup());
                }
                assert!(!player.pickup());
            }
            previous = at;
        }
        assert!(player.pickup());
        (frames, beats)
    };
    let (a, beats) = render(128);
    let (b, other) = render(1961);
    assert_eq!(beats, other);
    assert_eq!(a, b);
    assert_eq!(beats.len(), 6);
    for (i, event) in beats.iter().enumerate() {
        assert_eq!(event.frame, (i as u64 * 60 * RATE as u64) / 137);
        assert_eq!(event.bar, (i / 4) as u32);
        assert_eq!(event.beat, (i % 4) as u8);
        assert_eq!(
            event.state,
            if i < 4 {
                State::Explore
            } else {
                State::Tension
            }
        );
    }
    let mut dry = vec![[0.0; 2]; end];
    song.player(0, State::Explore).render(&mut dry);
    assert_eq!(dry[..end - 13], a[..end - 13]);
    assert_ne!(dry[end - 12..], a[end - 12..end]);
    assert!(a.iter().flatten().all(|v| v.is_finite() && v.abs() < 0.86));
}
