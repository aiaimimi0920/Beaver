//! Share only the current block's identical attacks. Keep each contribution
//! separate and in pool order, including when a release crosses the bar line.
use super::{Player, PICKUP_FRAMES};
use crate::tone_mix::Batch;

impl Player {
    pub(super) fn mix_scene(&mut self, block: &mut [[f32; 2]], first: u64) {
        // Keep the exact legacy accumulation order for scores without mixer.
        if self.mixer.is_none() {
            if let Some(weather) = self.song.weather {
                weather.mix(block, first);
            }
            self.mix_pool(block, first);
            return;
        }
        for (index, out) in block.chunks_mut(512).enumerate() {
            let start = first + (index * 512) as u64;
            let mut ambience = [[0.0; 2]; 512];
            let mut effects = [[0.0; 2]; 512];
            let mut active = [false; 512];
            if let Some(weather) = self.song.weather {
                weather.mix(&mut ambience[..out.len()], start);
            }
            // Mark the union before mix_pool retires released voices. Even
            // eight simultaneous attacks produce a single continuous envelope.
            for cue in self.cues.iter().flatten() {
                let from = cue.start.saturating_sub(start);
                let until = (cue.start + PICKUP_FRAMES as u64).saturating_sub(start);
                if from < out.len() as u64 {
                    active[from as usize..out.len().min(until as usize)].fill(true);
                }
            }
            self.mix_pool(&mut effects[..out.len()], start);
            self.mixer
                .as_mut()
                .expect("enabled mixer")
                .combine(out, &ambience, &effects, &active);
        }
    }

    pub(super) fn mix_pool(&mut self, out: &mut [[f32; 2]], first: u64) {
        let end = first + out.len() as u64;
        if self.cues.iter().all(|c| c.is_none()) {
            return;
        }
        let mut tones = Batch::default();
        for slot in &mut self.cues {
            let Some(cue) = *slot else { continue };
            if cue.start >= end {
                continue;
            }
            let (notes, spacing) = self.song.tones(cue.bank, cue.bar);
            let length = PICKUP_FRAMES - 2 * spacing;
            for (i, note) in notes.iter().enumerate() {
                let start = cue.start + (i * spacing) as u64;
                if start < end && start + length as u64 > first {
                    tones.push_with(note, start, length, cue.strike);
                }
            }
            if end >= cue.start + PICKUP_FRAMES as u64 {
                *slot = None
            }
        }
        tones.mix(out, first);
    }
}

#[cfg(test)]
#[path = "impact_mix_tests.rs"]
mod impact_tests;

#[cfg(test)]
mod tests {
    use crate::{Song, State};
    use serde_json::{json, Value};

    #[test]
    fn coincident_attacks_with_different_lengths_diverge_at_their_own_release() {
        let mut raw: Value =
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus")).unwrap();
        let mut short = raw["performance"]["cues"][0].clone();
        short["event"] = json!("short");
        short["gap"] = json!(120);
        raw["performance"]["cues"][1] = short;
        let song = Song::compile(&raw.to_string()).unwrap();
        for names in [["short", "pickup", "step"], ["step", "pickup", "short"]] {
            let mut player = song.player(0, State::Explore);
            for name in names {
                assert_eq!(player.trigger(name), Some(0));
            }
            let mut reference = vec![[0.03, -0.07]; crate::PICKUP_FRAMES + 1];
            for cue in player.cues.iter().flatten() {
                song.mix_cue(cue.bank, cue.bar, 0, &mut reference);
            }
            // End the first block exactly at the shorter first note's
            // 70 ms release, then exercise the first differing sample.
            let release = crate::PICKUP_FRAMES - (2 * 120 + 70) * 48;
            for cut in [release - 1, release, release + 1] {
                let mut split = player.clone();
                let mut actual = vec![[0.03, -0.07]; reference.len()];
                split.mix_pool(&mut actual[..cut], 0);
                for (i, block) in actual[cut..].chunks_mut(127).enumerate() {
                    split.mix_pool(block, (cut + i * 127) as u64);
                }
                assert!(
                    reference
                        .iter()
                        .flatten()
                        .zip(actual.iter().flatten())
                        .all(|(a, b)| a.to_bits() == b.to_bits()),
                    "cut={cut} order={names:?}"
                );
            }
        }
    }

    #[test]
    fn overlapping_pool_retains_original_sum_order_and_release_positions() {
        let song = Song::compile(include_str!("../../../resources/music/rain.bmus")).unwrap();
        let mut p = song.player(0, State::Explore);
        p.render(&mut [[0.0; 2]; 79]);
        for name in [
            "step", "pickup", "combo", "step", "step", "pickup", "combo", "arrival",
        ] {
            assert!(p.trigger(name).is_some());
        }
        let initial = p.cues;
        for (first, length) in [(79_u64, 5), (84, 7000), (7084, 20412), (27496, 111000)] {
            let mut reference = vec![[0.13, -0.01]; length];
            let mut current = reference.clone();
            for cue in initial.iter().flatten() {
                let skip = cue.start.saturating_sub(first) as usize;
                if skip < length {
                    song.mix_cue(
                        cue.bank,
                        cue.bar,
                        first.saturating_sub(cue.start) as usize,
                        &mut reference[skip..],
                    );
                }
            }
            p.mix_pool(&mut current, first);
            assert!(reference
                .iter()
                .flatten()
                .zip(current.iter().flatten())
                .all(|(a, b)| a.to_bits() == b.to_bits()));
        }
        assert!(p.cues.iter().all(Option::is_none));
    }
}
