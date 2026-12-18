//! Independent per-slot reference: bypass both same-tone and envelope sharing.
use super::Player;
use crate::{Song, State, Strike, MAX_CUES, PICKUP_FRAMES};
use serde_json::{json, Value};

fn pool(material: &str, decay: u16, room: u8, mixed: bool, repeated: bool) -> Player {
    let mut raw: Value =
        serde_json::from_str(include_str!("../../../resources/music/rain.bmus")).unwrap();
    raw["studio"]["room"] = json!({"size":1,"mix":room,"damping":40});
    let mut cues = Vec::new();
    for i in 0..MAX_CUES {
        cues.push(json!({
            "event":format!("tone{i}"),"impact":material,"grid":"now","hz":300+211*i,
            "hardness":100,"position":17,"decay":decay,"pan":0,"level":80
        }));
    }
    if mixed {
        cues[1]["position"] = json!(89);
        cues[1]["hardness"] = json!(0);
        cues[1]["level"] = json!(18);
        cues[2]["decay"] = json!(130);
        cues[3]["impact"] = json!("ceramic");
    }
    raw["performance"]["cues"] = json!(cues);
    let song = Song::compile(&raw.to_string()).unwrap();
    let mut player = song.player(0, State::Tension);
    for i in 0..MAX_CUES {
        if mixed && i == 6 {
            player.render(&mut [[0.0; 2]; 1]);
        }
        let name = if repeated {
            "tone0".into()
        } else {
            format!("tone{i}")
        };
        if mixed && i == 4 {
            player.trigger("pickup").unwrap();
        } else if mixed && i == 5 {
            player.trigger(&name).unwrap();
        } else {
            let hit = Strike::new(name, (i + 1) as f64 / 8.0, (i as f64 - 3.5) / 3.5).unwrap();
            player.strike(&hit).unwrap();
        }
    }
    player
}

fn individual(player: &Player, out: &mut [[f32; 2]], first: usize) {
    for cue in player.cues.iter().flatten() {
        let (notes, spacing) = player.song.tones(cue.bank, cue.bar);
        for (i, note) in notes.iter().enumerate() {
            let start = cue.start as usize + i * spacing;
            note.mix_with(
                out,
                first,
                start,
                start + PICKUP_FRAMES - 2 * spacing,
                cue.strike,
            );
        }
    }
}

fn compare(actual: &[[f32; 2]], expected: &[[f32; 2]]) {
    for (i, (a, b)) in actual.iter().zip(expected).enumerate() {
        assert_eq!(a.map(f32::to_bits), b.map(f32::to_bits), "frame {i}");
    }
}

#[test]
fn simultaneous_impacts_match_independent_slots_through_both_echoes_and_cutoffs() {
    for (surface, decay, mix, mixed, repeated) in [
        ("metal", 500, 100, false, false),
        ("wood", 15, 100, true, false),
        ("ceramic", 60, 0, false, true),
        ("metal", 23, 100, true, true),
    ] {
        let mut player = pool(surface, decay, mix, mixed, repeated);
        let mut reference = vec![[0.13, -0.01]; PICKUP_FRAMES + 5];
        let mut actual = reference.clone();
        individual(&player, &mut reference, 0);
        for (index, block) in actual.chunks_mut(131).enumerate() {
            player.mix_pool(block, (index * 131) as u64);
        }
        compare(&actual, &reference);
        assert!(player.cues.iter().all(Option::is_none));
    }
}

// Measure only the effect pool, not the whole song or driver. Alternate the
// first renderer for every pair to avoid assigning all stalls to one side.
#[test]
#[ignore = "manual release timing; no wall-clock thresholds in CI"]
fn paired_impact_cost() {
    use std::time::Instant;
    assert!(!cfg!(debug_assertions));
    for repeated in [false, true] {
        let original = pool("metal", 500, 100, false, repeated);
        for size in [128, 512, 2048] {
            let mut timings = [Vec::new(), Vec::new()];
            let mut blocks = [vec![[0.0; 2]; size], vec![[0.0; 2]; size]];
            for round in 0..10 {
                let mut player = original.clone();
                for (n, first) in (0..PICKUP_FRAMES).step_by(size).enumerate() {
                    for run in 0..2 {
                        let index = (round + n + run) % 2;
                        let block = &mut blocks[index];
                        block.fill([0.0; 2]);
                        let start = Instant::now();
                        if index == 0 {
                            individual(&original, block, first);
                        } else {
                            player.mix_pool(block, first as u64);
                        }
                        timings[index].push(start.elapsed().as_nanos());
                    }
                    compare(&blocks[0], &blocks[1]);
                }
            }
            let mut ratios: Vec<_> = timings[0]
                .iter()
                .zip(&timings[1])
                .map(|(&a, &b)| b as f64 / a as f64)
                .collect();
            ratios.sort_unstable_by(f64::total_cmp);
            let mid = ratios.len() / 2;
            let medians = timings.map(|mut costs| {
                costs.sort_unstable();
                costs[mid]
            });
            println!("repeated={repeated} frames={size} pairs={} median_ns={medians:?} paired_ratio={:.3}",
                ratios.len(),ratios[mid]);
        }
    }
}
