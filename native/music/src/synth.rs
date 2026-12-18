use crate::{
    studio::{Patch, Resonator},
    RATE,
};
use std::f32::consts::TAU;

#[derive(Clone, Copy, PartialEq)]
pub(crate) enum Voice {
    Glass,
    Reed,
    Pad,
    Bass,
    Pluck,
    Kick,
    Snare,
    Hat,
    Designed(Patch),
}

pub(crate) struct Note {
    voice: Voice,
    angular: f32,
    pub step: u8,
    pub end: u8,
    gain: [f32; 2],
    resonator: Option<Box<Resonator>>,
}

// Preserve the original voices/1 single-precision exponent and final multiply.
// The static MSVC exp2f differs from the original Windows UCRT on 32 keys;
// exp2 rounded back to f32 first matches the released tuning on all 128.
fn frequency(key: u8) -> f32 {
    let octaves = (key as f32 - 69.0) / 12.0;
    440.0 * f64::from(octaves).exp2() as f32
}

pub(crate) fn stereo(level: f32, pan: f32) -> [f32; 2] {
    let angle = (1.0 + pan) * TAU / 8.0;
    [level * angle.cos(), level * angle.sin()]
}

impl Note {
    pub fn hit(&self, strike: Option<[f32; 2]>) -> Option<crate::studio::impact::Hit<'_>> {
        self.resonator.as_ref()?.hit(strike.unwrap_or(self.gain))
    }

    pub fn same_sound(&self, other: &Self) -> bool {
        self.angular == other.angular && self.gain == other.gain && self.voice == other.voice
    }

    // Designed voices use note duration only in the final release multiplier.
    // Use the same rounding as mix(), not a rounded release length in frames.
    pub fn before_release(&self, remaining: u64) -> bool {
        matches!(self.voice, Voice::Designed(p) if remaining as f32 / RATE as f32 >= p.release)
    }

    pub fn new(voice: Voice, key: u8, step: u8, length: u8, level: f32, pan: f32) -> Self {
        Self::tuned(voice, frequency(key), step, length, level, pan)
    }

    pub fn tuned(voice: Voice, hz: f32, step: u8, length: u8, level: f32, pan: f32) -> Self {
        let (level, pan, resonator) = match voice {
            Voice::Designed(patch) => (
                level * patch.gain,
                (pan + patch.pan).clamp(-1.0, 1.0),
                Some(Box::new(patch.tune(TAU * hz))),
            ),
            _ => (level, pan, None),
        };
        Self {
            voice,
            angular: TAU * hz,
            step,
            end: (step + length).min(16),
            gain: stereo(level, pan),
            resonator,
        }
    }

    // Offset is relative to the beginning of a note, never to the host buffer.
    pub fn mix(&self, out: &mut [[f32; 2]], from: usize, start: usize, end: usize) {
        self.mix_with(out, from, start, end, None)
    }

    pub fn mix_with(
        &self,
        out: &mut [[f32; 2]],
        from: usize,
        start: usize,
        end: usize,
        strike: Option<[f32; 2]>,
    ) {
        let first = start.saturating_sub(from);
        let last = end.saturating_sub(from).min(out.len());
        if first >= last {
            return;
        }
        if let Some(model) = &self.resonator {
            let gain = strike.unwrap_or(self.gain);
            for (i, frame) in out[first..last].iter_mut().enumerate() {
                let at = from + first + i;
                let time = (at - start) as f32 / RATE as f32;
                let remaining = (end - 1 - at) as f32 / RATE as f32;
                model.mix(frame, gain, time, remaining);
            }
            return;
        }
        let duration = (end - start) as f32 / RATE as f32;
        let (attack, release) = match self.voice {
            Voice::Pad => (0.13, 0.12),
            Voice::Reed => (0.038, 0.065),
            Voice::Bass => (0.009, 0.035),
            Voice::Kick | Voice::Snare | Voice::Hat => (0.0015, 0.012),
            _ => (0.004, 0.045),
        };
        let mut sample_index = from + first - start;
        for frame in &mut out[first..last] {
            let t = sample_index as f32 / RATE as f32;
            let fade = ((end - start - 1 - sample_index) as f32 / RATE as f32 / release).min(1.0);
            let level = (t / attack).min(1.0) * fade;
            let value = self.wave(t, duration, sample_index as u32) * level;
            frame[0] += value * self.gain[0];
            frame[1] += value * self.gain[1];
            sample_index += 1;
        }
    }

    fn wave(&self, t: f32, duration: f32, index: u32) -> f32 {
        let phase = self.angular * t;
        match self.voice {
            Voice::Designed(_) => unreachable!("designed voices use a compiled resonator"),
            Voice::Glass => {
                let hit = 0.36 * (phase * 2.004).sin() + 0.18 * (phase * 3.017).sin();
                phase.sin() * (-2.6 * t).exp() + hit * (-9.0 * t).exp()
            }
            Voice::Reed => {
                let p = phase + 0.12 * (TAU * 4.9 * t).sin();
                (p.sin() + 0.24 * (3.0 * p).sin() + 0.08 * (2.0 * p).sin())
                    * (1.0 - 0.45 * t / duration)
            }
            Voice::Pad => {
                0.53 * (phase * 0.998).sin()
                    + 0.47 * (phase * 1.002).sin()
                    + 0.17 * (2.0 * phase).sin()
            }
            Voice::Bass => (phase.sin() + 0.28 * (2.0 * phase).sin()) * (-1.8 * t).exp(),
            Voice::Pluck => {
                (phase + 1.1 * (2.0 * phase).sin() * (-14.0 * t).exp()).sin() * (-7.0 * t).exp()
            }
            // Integrate an exponentially falling pitch instead of multiplying frequency by time.
            Voice::Kick => {
                (TAU * (49.0 * t + 2.6 * (1.0 - (-45.0 * t).exp()))).sin() * (-11.0 * t).exp()
            }
            Voice::Snare => {
                (0.58 * noise(index) + 0.5 * (TAU * 184.0 * t).sin()) * (-16.0 * t).exp()
            }
            Voice::Hat => (noise(index) - noise(index.wrapping_add(1))) * (-41.0 * t).exp(),
        }
    }
}

pub(crate) fn noise(i: u32) -> f32 {
    let mut x = i.wrapping_add(0x9e3779b9);
    x = (x ^ (x >> 16)).wrapping_mul(0x7feb352d);
    x = (x ^ (x >> 15)).wrapping_mul(0x846ca68b);
    (x ^ (x >> 16)) as i32 as f32 / 2147483648.0
}

#[test]
fn voices_one_tuning_matches_windows_before_static_linkage() {
    use sha2::{Digest, Sha256};
    let mut hash = Sha256::new();
    for key in 0..=127 {
        hash.update(frequency(key).to_le_bytes());
    }
    assert_eq!(
        format!("{:x}", hash.finalize()),
        "dcdd410c3f9d8fdd9082c5f8ce9fd67ce559545c112436243131a6e0448cb11e"
    );
}
