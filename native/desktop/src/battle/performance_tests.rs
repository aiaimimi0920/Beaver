use super::*;
use Orchestration::{Ensemble, Original};

#[test]
fn live_gestures_are_replayed_on_the_real_render_frames() -> Result<()> {
    let (tx, rx) = std::sync::mpsc::sync_channel(8);
    let mut live = Performance::new(Take::scenario(Mode::Live), Some(rx), false, Ensemble);
    let mut buf = [[0.; 2]; BLOCK];
    let mut output = Vec::new();
    for i in 0..200 {
        match i {
            2 => tx.send(Signal::Press)?,
            11 => tx.send(Signal::Ease)?,
            30 => tx.send(Signal::Resolve)?,
            _ => {}
        }
        let stamp = live.render(&mut buf)?;
        output.push(buf);
        if stamp.frame == live.track.frames {
            break;
        }
    }
    assert_eq!(live.track.frames, 30 * BLOCK + TAIL);
    assert_eq!(live.track.inputs[1], (11 * BLOCK, Signal::Ease));
    assert_eq!(output.len(), 150);
    let mut replay = Performance::new(live.track.clone(), None, false, Ensemble);
    let mut monitored = Performance::new(live.track, None, true, Ensemble);
    for (i, expected) in output.iter().enumerate() {
        replay.render(&mut buf)?;
        assert!(&buf == expected);
        monitored.render(&mut buf)?;
        if i < 2 {
            assert!(&buf == expected);
        }
        if i == 3 {
            assert!(&buf != expected);
        }
    }
    assert_eq!(replay.frame, monitored.frame);
    assert_eq!(replay.track, monitored.track);
    assert_eq!(replay.music.section(), Section::End);
    Ok(())
}

#[test]
fn changing_the_band_preserves_live_inputs_and_the_return_frame() -> Result<()> {
    let (tx, rx) = std::sync::mpsc::sync_channel(8);
    let mut live = Performance::new(Take::scenario(Mode::Live), Some(rx), false, Original);
    let mut a = [[0.; 2]; BLOCK];
    let mut b = a;
    tx.send(Signal::Ease)?;
    while live.music.section() != Section::Return && live.frame < 32 * RATE {
        live.render(&mut a)?;
    }
    assert_eq!(live.music.section(), Section::Return);
    let returned = live.frame;
    tx.send(Signal::Advance)?;
    while live.frame < returned + RATE {
        live.render(&mut a)?;
    }
    let take = live.track.through(live.frame);
    let mut original = Performance::new(take.clone(), None, false, Original);
    let mut ensemble = Performance::new(take.clone(), None, false, Ensemble);
    let mut changed = false;
    while original.frame < take.frames {
        let left = original.render(&mut a)?;
        let right = ensemble.render(&mut b)?;
        assert_eq!(left.section, right.section);
        assert_eq!(left.changes, right.changes);
        if right.section == Section::Return {
            changed |= a != b;
        }
    }
    assert!(changed);
    assert_eq!(original.track, take);
    assert_eq!(ensemble.track, take);
    assert_eq!(ensemble.cursor, 2);
    Ok(())
}

#[test]
fn stop_drains_returned_slots_in_order_without_replaying_the_unheard_queue() -> Result<()> {
    let (tx, rx) = std::sync::mpsc::sync_channel(8);
    let mut live = Performance::new(Take::scenario(Mode::Live), Some(rx), false, Original);
    let mut pcm = [[0.; 2]; BLOCK];
    let mut played = live.render(&mut pcm)?;
    while played.frame < (DEPTH - 1) * BLOCK {
        played = live.render(&mut pcm)?;
    }
    let mut stamps = [played; DEPTH];
    for signal in [Signal::Advance, Signal::Press, Signal::Resolve] {
        tx.send(signal)?;
        let slot = live.frame / BLOCK % DEPTH;
        stamps[slot] = live.render(&mut pcm)?;
    }
    let mut checked = Vec::new();
    played.drain(live.frame, &stamps, |slot| {
        checked.push(slot);
        Ok(slot != 1)
    })?;
    assert_eq!(checked, [DEPTH - 1, 0, 1]);
    assert_eq!(played.frame, (DEPTH + 1) * BLOCK);
    assert_eq!(played.changes, 2);
    let take = live.track.through(played.frame);
    assert_eq!(take.frames, played.frame);
    assert_eq!(take.inputs.len(), 2);
    assert_eq!(take.inputs[1], (DEPTH * BLOCK, Signal::Press));
    Ok(())
}

#[test]
fn all_probe_controls_land_on_a_block_and_end_with_a_complete_tail() {
    let compare = Take::scenario(Mode::Compare);
    assert_eq!(compare.frames, 35 * RATE);
    assert_eq!(compare.inputs, [(32 * RATE, Signal::Resolve)]);
    for mode in [
        Mode::Compare,
        Mode::Listen,
        Mode::Brief,
        Mode::Siege,
        Mode::Sudden,
    ] {
        let take = Take::scenario(mode);
        assert!(take.inputs.iter().all(|(f, _)| f % BLOCK == 0));
        assert!(take.inputs.windows(2).all(|p| p[0].0 < p[1].0));
        assert_eq!(
            take.inputs.last(),
            Some(&(take.frames - TAIL, Signal::Resolve))
        );
    }
}

// Use the actual host's scenarios and re-enter through the same Take on
// replay. No device, UI timers, or saved audio. The long pass is opt-in.
#[test]
#[ignore = "full-length desktop performance and monitor comparison"]
fn full_ensemble_takes_replay_without_drift_or_cue_bleed() -> Result<()> {
    for mode in [Mode::Listen, Mode::Brief, Mode::Siege, Mode::Sudden] {
        let take = Take::scenario(mode);
        let mut live = Performance::new(take.clone(), None, false, Ensemble);
        let mut replay = Performance::new(take.clone(), None, false, Ensemble);
        let mut monitor = Performance::new(take.clone(), None, true, Ensemble);
        let mut music = [[0.; 2]; BLOCK];
        let mut check = music;
        let mut cue_end = 0;
        let mut heard = 0;
        let mut returns = 0;
        let mut last = Section::Call;
        let mut peak = 0.0_f32;
        while live.frame < take.frames {
            let start = live.frame;
            let a = live.render(&mut music)?;
            let b = replay.render(&mut check)?;
            assert_eq!(a.frame, start + BLOCK);
            assert_eq!(
                (a.frame, a.changes, a.section),
                (b.frame, b.changes, b.section)
            );
            assert!(music == check, "{mode:?} replay diverged at {start}");
            returns += usize::from(a.section == Section::Return && last != a.section);
            last = a.section;
            for x in music.iter().flatten() {
                assert!(x.is_finite());
                peak = peak.max(x.abs());
            }
            if mode != Mode::Listen {
                let c = monitor.render(&mut check)?;
                assert_eq!(
                    (a.frame, a.changes, a.section),
                    (c.frame, c.changes, c.section)
                );
                let delta = music
                    .iter()
                    .flatten()
                    .zip(check.iter().flatten())
                    .map(|(x, y)| (x - y).abs())
                    .fold(0.0_f32, f32::max);
                if take.inputs.get(heard).is_some_and(|(at, _)| *at == start) {
                    assert!(delta > 0.005, "{mode:?} missing cue at {start}");
                    cue_end = start + RATE / 4;
                    heard += 1;
                }
                if start >= cue_end {
                    assert!(
                        delta < 0.000001,
                        "{mode:?} changed accompaniment at {start}"
                    );
                }
            }
        }
        assert_eq!(last, Section::End);
        assert_eq!(live.cursor, take.inputs.len());
        assert_eq!(music.last(), Some(&[0., 0.]));
        if mode == Mode::Listen {
            assert!(returns >= 3);
        } else {
            assert_eq!(heard, take.inputs.len());
        }
        println!(
            "{mode:?}: frames={} returns={returns} monitored_cues={heard} peak={peak:.4}",
            live.frame
        );
    }
    Ok(())
}
