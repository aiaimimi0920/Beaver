//! A single strike, independent of score pitch. Closed-form responses let the
//! two room paths and arbitrary playback blocks evaluate the same contact.
use super::{add_paths, Bank, Model, Palette, Partial, Patch, Resonator};
use crate::{
    synth::{noise, Note, Voice},
    Grid, RATE,
};
use anyhow::{ensure, Result};
use serde::Deserialize;
use std::f32::consts::PI;

#[derive(Clone, Copy, PartialEq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Surface {
    Wood,
    Ceramic,
    Metal,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Contact {
    pub event: String,
    pub grid: Grid,
    impact: Surface,
    hz: u16,
    hardness: u8,
    position: u8,
    decay: u16,
    pan: i8,
    level: u8,
}

pub(crate) struct Impact {
    pub note: Note,
    pub level: f32,
    pub pan: f32,
}

impl Contact {
    pub fn compile(&self, palette: &Palette) -> Result<Impact> {
        ensure!(
            (80..=2400).contains(&self.hz) && (15..=500).contains(&self.decay),
            "敲击 {}：hz 应为 80–2400，decay 为 15–500 ms",
            self.event
        );
        ensure!(
            self.hardness <= 100
                && (1..=99).contains(&self.position)
                && (-100..=100).contains(&self.pan)
                && (1..=100).contains(&self.level),
            "敲击 {}：hardness 应为 0–100，position 1–99，pan −100 至 100，level 1–100",
            self.event
        );
        let hardness = self.hardness as f32 * 0.01;
        let room = palette.room;
        let patch = Patch {
            model: Model::Impact(self.impact, palette.seed),
            vibrato: 0,
            attack: 0.002 - 0.00185 * hardness,
            release: 0.035,
            decay: 1000.0 / self.decay as f32,
            position: self.position as f32 * 0.01,
            material: hardness,
            brightness: 0.22 + 0.78 * hardness,
            gain: 1.0,
            pan: self.pan as f32 * 0.01,
            delay: 2.0 * room.size as f32 / 343.0,
            reflection: room.mix as f32 * 0.0035,
            damping: room.damping as f32 * 0.01,
        };
        let level = self.level as f32 * 0.0019;
        Ok(Impact {
            note: Note::tuned(Voice::Designed(patch), self.hz as f32, 0, 1, level, 0.0),
            level,
            pan: patch.pan,
        })
    }
}

pub(super) struct Body {
    modes: [Partial; 6],
    seed: u32,
    contact: [f32; 3],
    width: f32,
}

impl Body {
    pub(super) fn tune(p: Patch, angular: f32, surface: Surface, seed: u32) -> Self {
        // Designed ratios, not spectra fitted to a recording. Wood sheds its
        // higher modes quickly; a metal plate has a close beating pair.
        let (ratios, loss, high, grit) = match surface {
            Surface::Wood => ([1.0, 2.69, 4.16, 5.34, 7.18, 8.0], 1.55, 0.85, 0.44),
            Surface::Ceramic => ([1.0, 1.63, 2.87, 3.94, 5.13, 6.23], 1.0, 0.43, 0.22),
            Surface::Metal => ([1.0, 1.019, 2.38, 3.62, 5.91, 7.61], 0.72, 0.23, 0.30),
        };
        let modes = std::array::from_fn(|i| {
            let n = i as f32;
            let coupling = (PI * (n + 1.0) * p.position).sin();
            let gain = if i == 0 {
                0.52 + 0.33 * coupling
            } else {
                p.brightness * coupling / (1.0 + 0.75 * n)
            };
            Partial {
                angular: angular * ratios[i],
                gain,
                decay: p.decay * loss * (1.0 + high * n),
                reflection_divisors: [1.0 + p.damping * n, 1.0 + 2.0 * p.damping * n],
            }
        });
        let strength = grit * (0.4 + 0.6 * p.material);
        Self {
            modes,
            seed,
            contact: [
                strength,
                strength / (1.0 + 5.0 * p.damping),
                strength / (1.0 + 10.0 * p.damping),
            ],
            width: 1.0 / (0.016 - 0.012 * p.material),
        }
    }

    #[inline(always)]
    pub(super) fn response<const PATH: usize>(
        &self,
        t: f32,
        excitation: f32,
        shared: Option<&[f32; 6]>,
    ) -> f32 {
        // Finite contact interval, indexed from the original strike. Reflections
        // repeat the *same* excitation, not a fresh random impact.
        let weight = 1.0 - self.width * t;
        let mut sum = if weight > 0.0 {
            let i = (t * RATE as f32).round() as u32;
            noise(i ^ self.seed) * weight * weight * self.contact[PATH]
        } else {
            0.0
        };
        for (i, mode) in self.modes.iter().enumerate() {
            let envelope = shared.map_or_else(|| decay(mode, t), |values| values[i]);
            if envelope != 0.0 {
                let vibration = mode.gain * (t * mode.angular).sin() * envelope;
                sum += if PATH == 0 {
                    vibration
                } else {
                    vibration / mode.reflection_divisors[PATH - 1]
                };
            }
        }
        sum * excitation
    }
}

#[inline]
fn decay(mode: &Partial, t: f32) -> f32 {
    let loss = mode.decay * t;
    if loss < 22.0 {
        (-loss).exp()
    } else {
        0.0
    }
}

#[derive(Clone, Copy)]
pub(crate) struct Hit<'a> {
    body: &'a Body,
    patch: &'a Patch,
    gain: [f32; 2],
}

impl Resonator {
    pub(crate) fn hit(&self, gain: [f32; 2]) -> Option<Hit<'_>> {
        let Bank::Impact(body) = &self.bank else {
            return None;
        };
        Some(Hit {
            body,
            patch: &self.patch,
            gain,
        })
    }
}

// Only the six exponential factors at this instant are common to different
// pitches. Excitation, contact noise, mode weights and stereo stay per hit.
struct Path {
    t: f32,
    envelopes: [f32; 6],
}

impl Path {
    fn new(t: f32, body: &Body) -> Self {
        let envelopes = if t > 0.0 {
            std::array::from_fn(|i| decay(&body.modes[i], t))
        } else {
            [0.0; 6]
        };
        Self { t, envelopes }
    }

    #[inline(always)]
    fn response<const P: usize>(&self, hit: Hit<'_>) -> f32 {
        if self.t <= 0.0 {
            return 0.0;
        }
        let excitation = (self.t / hit.patch.attack).min(1.0);
        hit.body
            .response::<P>(self.t, excitation, Some(&self.envelopes))
    }
}

impl Hit<'_> {
    pub fn compatible(self, other: Self) -> bool {
        self.patch.release == other.patch.release
            && self.patch.delay == other.patch.delay
            && self.patch.reflection == other.patch.reflection
            && self
                .body
                .modes
                .iter()
                .zip(&other.body.modes)
                .all(|(a, b)| a.decay == b.decay)
    }

    pub fn mix(hits: &[Self], out: &mut [[f32; 2]], offset: usize, length: usize) {
        let first = hits[0];
        let p = first.patch;
        for (i, frame) in out.iter_mut().enumerate() {
            let t = (offset + i) as f32 / RATE as f32;
            let fade = ((length - 1 - offset - i) as f32 / RATE as f32 / p.release).min(1.0);
            let dry = Path::new(t, first.body);
            let room = (p.reflection > 0.0).then(|| {
                (
                    Path::new(t - p.delay, first.body),
                    Path::new(t - p.delay * 1.41, first.body),
                )
            });
            let mut last = None;
            let mut paths = [0.0; 3];
            for &hit in hits {
                // Repeated strikes on the same body can also share the modes,
                // never the pan or the addition into the running stereo sum.
                if last.is_none_or(|body| !std::ptr::eq(body, hit.body)) {
                    let (early, late) = match &room {
                        Some((a, b)) => (
                            p.reflection * a.response::<1>(hit),
                            p.reflection * 0.62 * b.response::<2>(hit),
                        ),
                        None => (0.0, 0.0),
                    };
                    paths = [dry.response::<0>(hit), early, late];
                    last = Some(hit.body);
                }
                add_paths(frame, hit.gain, fade, paths);
            }
        }
    }
}
