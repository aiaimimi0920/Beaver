use crate::synth::{Note, Voice};
use crate::{
    score::{Bar, Object},
    studio::Palette,
};
use anyhow::{ensure, Result};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Backing {
    explore: Object<Explore>,
    tension: Object<Tension>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Explore {
    pad: u8,
    bass: u8,
    pluck: u8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Tension {
    pad: u8,
    bass: u8,
    pluck: u8,
    drums: u8,
}

impl Backing {
    pub fn full() -> Self {
        Self {
            explore: Object(Explore {
                pad: 100,
                bass: 100,
                pluck: 100,
            }),
            tension: Object(Tension {
                pad: 100,
                bass: 100,
                pluck: 100,
                drums: 100,
            }),
        }
    }

    pub fn validate(&self) -> Result<()> {
        let a = &self.explore.0;
        let b = &self.tension.0;
        ensure!(
            a.pad <= 100 && a.bass <= 100 && a.pluck <= 100,
            "performance.backing.explore 各声部应为 0–100"
        );
        ensure!(
            b.pad <= 100 && b.bass <= 100 && b.pluck <= 100 && b.drums <= 100,
            "performance.backing.tension 各声部应为 0–100"
        );
        Ok(())
    }
}

// Do not rescale a legacy note through a rounded intermediate.
fn gain(level: f32, percent: u8) -> f32 {
    if percent == 100 {
        level
    } else {
        level * (percent as f32 / 100.0)
    }
}

// Each layer begins with the original pad, after the common lead. Keeping
// this order preserves the legacy floating-point sum through every switch.
fn pad(chord: [u8; 3], percent: u8) -> Vec<Note> {
    let mut notes = Vec::new();
    if percent != 0 {
        for (i, key) in chord.into_iter().enumerate() {
            let key = if key > 68 { key - 12 } else { key };
            notes.push(Note::new(
                Voice::Pad,
                key,
                0,
                16,
                gain(0.044, percent),
                [-0.62, 0.13, 0.57][i],
            ));
        }
    }
    notes
}

pub(crate) struct Measure {
    pub common: Vec<Note>,
    pub explore: Vec<Note>,
    pub tension: Vec<Note>,
    pub pickup: [Note; 3],
}

pub(crate) fn arrange(
    bar: &Bar,
    voice: Voice,
    pitch: impl Fn(u8) -> u8,
    studio: Option<&Palette>,
    backing: &Backing,
) -> Measure {
    let root = bar.root;
    let chord = [root, root + 2, root + 4].map(&pitch);
    let mut common = Vec::new();
    for &[at, degree, length] in &bar.melody {
        common.push(Note::new(voice, pitch(degree) + 12, at, length, 0.13, 0.06));
    }
    let low = if chord[0] > 55 {
        chord[0] - 24
    } else {
        chord[0] - 12
    };
    let a = &backing.explore.0;
    let mut explore = pad(chord, a.pad);
    if a.bass != 0 {
        explore.push(Note::new(Voice::Bass, low, 0, 10, gain(0.128, a.bass), 0.0));
        explore.push(Note::new(
            Voice::Bass,
            low + 12,
            11,
            4,
            gain(0.08, a.bass),
            0.0,
        ));
    }
    if a.pluck != 0 {
        explore.push(Note::new(
            Voice::Pluck,
            chord[1] + 12,
            6,
            5,
            gain(0.038, a.pluck),
            -0.43,
        ));
        explore.push(Note::new(
            Voice::Pluck,
            chord[2] + 12,
            13,
            3,
            gain(0.032, a.pluck),
            0.43,
        ));
    }
    let b = &backing.tension.0;
    let mut tension = pad(chord, b.pad);
    if b.bass != 0 {
        for &at in &[0, 3, 6, 8, 11, 14] {
            let key = if at == 6 || at == 14 { low + 12 } else { low };
            tension.push(Note::new(Voice::Bass, key, at, 2, gain(0.155, b.bass), 0.0));
        }
    }
    if b.pluck != 0 {
        for (i, &k) in [0, 2, 1, 2, 0, 1, 2, 1].iter().enumerate() {
            let pan = if i % 2 == 0 { -0.42 } else { 0.42 };
            tension.push(Note::new(
                Voice::Pluck,
                chord[k] + 12,
                i as u8 * 2,
                2,
                gain(0.058, b.pluck),
                pan,
            ));
        }
    }
    if b.drums != 0 {
        for (step, hit) in bar.drums.bytes().enumerate() {
            let (voice, level, pan) = match hit {
                b'k' => (Voice::Kick, 0.24, 0.0),
                b's' => (Voice::Snare, 0.13, 0.1),
                b'h' => (Voice::Hat, 0.047, -0.24),
                _ => continue,
            };
            tension.push(Note::new(
                voice,
                low,
                step as u8,
                2,
                gain(level, b.drums),
                pan,
            ));
        }
    }
    let pickup = std::array::from_fn(|i| {
        let (instrument, key) = if let Some(spec) = studio {
            (
                Voice::Designed(spec.effect),
                chord[spec.tones[i] as usize] + spec.octave * 12,
            )
        } else {
            (Voice::Glass, chord[i] + 24)
        };
        Note::new(instrument, key, 0, 1, 0.105, i as f32 * 0.24 - 0.24)
    });
    Measure {
        common,
        explore,
        tension,
        pickup,
    }
}
