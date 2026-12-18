//! Version 2 synthesis rules. No embedded assets, paths or executable expressions.
use crate::{score::Object, synth::noise, RATE};
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use std::f32::consts::{PI, TAU};

#[path = "bowed.rs"]
mod bowed;
#[cfg(test)]
#[path = "bowed_tests.rs"]
mod bowed_tests;
#[path = "impact.rs"]
pub(crate) mod impact;

#[derive(Clone, Copy, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Model {
    String,
    Bell,
    Fm,
    Bowed,
    // Only an impact cue can construct this internal patch.
    #[serde(skip)]
    Impact(impact::Surface, u32),
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Instrument {
    id: String,
    model: Model,
    #[serde(default, deserialize_with = "crate::score::non_null")]
    vibrato: Option<u8>,
    attack: u16,
    release: u16,
    decay: u16,
    position: u8,
    material: u8,
    brightness: u8,
    gain: u8,
    pan: i8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Pickup {
    instrument: String,
    octave: u8,
    tones: [u8; 3],
    spacing: u8,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(deny_unknown_fields)]
struct Room {
    size: u8,
    damping: u8,
    mix: u8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Studio {
    seed: u32,
    instruments: Vec<Object<Instrument>>,
    pickup: Object<Pickup>,
    room: Object<Room>,
    wind: u8,
    rain: u8,
}

pub(crate) struct Palette {
    room: Room,
    pub seed: u32,
    pub patches: std::collections::BTreeMap<String, Patch>,
    pub lead: Patch,
    pub effect: Patch,
    pub tones: [u8; 3],
    pub octave: u8,
    pub spacing: usize,
    pub weather: Weather,
}

impl Palette {
    pub fn has_bow(&self) -> bool {
        self.patches.values().any(|p| p.model == Model::Bowed)
    }
}

#[derive(Clone, Copy, PartialEq)]
pub(crate) struct Patch {
    model: Model,
    vibrato: u8,
    pub attack: f32,
    pub release: f32,
    decay: f32,
    position: f32,
    material: f32,
    brightness: f32,
    pub gain: f32,
    pub pan: f32,
    delay: f32,
    reflection: f32,
    damping: f32,
}

impl Studio {
    pub fn compile(self, lead: &str) -> Result<Palette> {
        let room = self.room.0;
        let cue = self.pickup.0;
        ensure!(
            self.wind <= 100 && self.rain <= 100,
            "wind 和 rain 应为 0–100"
        );
        ensure!(
            (1..=60).contains(&room.size) && room.damping <= 100 && room.mix <= 100,
            "room 的 size 应为 1–60 米，damping 与 mix 应为 0–100"
        );
        ensure!(
            cue.octave <= 2 && cue.spacing <= 120 && cue.tones.iter().all(|d| *d <= 2),
            "pickup 的 octave 和三个 tones 均应为 0–2，spacing 应为 0–120 ms"
        );
        ensure!(
            (1..=12).contains(&self.instruments.len()),
            "studio 需要 1–12 个乐器"
        );
        let mut patches = std::collections::BTreeMap::new();
        for (i, Object(inst)) in self.instruments.into_iter().enumerate() {
            let id = &inst.id;
            ensure!(
                (1..=24).contains(&id.len())
                    && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'),
                "第 {} 个乐器 id 需要 1–24 个英文字母、数字或下划线",
                i + 1
            );
            ensure!(
                (1..=400).contains(&inst.attack)
                    && (4..=600).contains(&inst.release)
                    && (25..=6000).contains(&inst.decay),
                "乐器 {id}：attack 应为 1–400，release 4–600，decay 25–6000 ms"
            );
            ensure!(
                (1..=99).contains(&inst.position) && inst.material <= 100 && inst.brightness <= 100,
                "乐器 {id}：position 应为 1–99，material 和 brightness 为 0–100"
            );
            ensure!(
                (1..=150).contains(&inst.gain) && (-100..=100).contains(&inst.pan),
                "乐器 {id}：gain 应为 1–150，pan 为 −100 至 100"
            );
            ensure!(
                inst.vibrato
                    .is_none_or(|v| inst.model == Model::Bowed && v <= 40),
                "乐器 {id}：仅 bowed 可指定 vibrato，范围为 0–40 音分"
            );
            let patch = Patch {
                model: inst.model,
                vibrato: inst.vibrato.unwrap_or(18),
                attack: inst.attack as f32 / 1000.0,
                release: inst.release as f32 / 1000.0,
                decay: 1000.0 / inst.decay as f32,
                position: inst.position as f32 * 0.01,
                material: inst.material as f32 * 0.01,
                brightness: inst.brightness as f32 * 0.01,
                gain: inst.gain as f32 * 0.01,
                pan: inst.pan as f32 * 0.01,
                delay: 2.0 * room.size as f32 / 343.0,
                reflection: room.mix as f32 * 0.0035,
                damping: room.damping as f32 * 0.01,
            };
            ensure!(
                patches.insert(inst.id, patch).is_none(),
                "重复的乐器 id，第 {} 项",
                i + 1
            );
        }
        Ok(Palette {
            room,
            seed: self.seed,
            lead: *patches.get(lead).context("lead 未引用已定义的乐器")?,
            effect: *patches
                .get(&cue.instrument)
                .context("pickup.instrument 未引用已定义的乐器")?,
            tones: cue.tones,
            octave: cue.octave,
            spacing: cue.spacing as usize * RATE / 1000,
            weather: Weather {
                seed: self.seed,
                wind: self.wind as f32 * 0.00055,
                rain: self.rain as f32 * 0.00032,
            },
            patches,
        })
    }
}

#[derive(Clone, Copy, Default)]
struct Partial {
    angular: f32,
    gain: f32,
    decay: f32,
    reflection_divisors: [f32; 2],
}

pub(crate) struct Resonator {
    patch: Patch,
    bank: Bank,
}

enum Bank {
    Modes([Partial; 6]),
    Bow(bowed::Bow),
    Impact(impact::Body),
}

impl Patch {
    pub fn tune(self, angular: f32) -> Resonator {
        if let Model::Impact(surface, seed) = self.model {
            return Resonator {
                patch: self,
                bank: Bank::Impact(impact::Body::tune(self, angular, surface, seed)),
            };
        }
        if self.model == Model::Bowed {
            return Resonator {
                patch: self,
                bank: Bank::Bow(bowed::Bow::tune(self, angular)),
            };
        }
        let modes = std::array::from_fn(|i| {
            let n = (i + 1) as f32;
            // Stiff-string dispersion, normalized to keep the fundamental fixed.
            let ratio = match self.model {
                Model::String => n * (1.0 + self.material * 0.0008 * (n * n - 1.0)).sqrt(),
                Model::Bell => {
                    [1.0, 2.01, 2.73, 3.98, 5.42, 6.81][i]
                        * (1.0 + 0.006 * self.material * (n - 1.0))
                }
                Model::Fm => 1.0,
                Model::Bowed => unreachable!("bowed strings use a driven harmonic bank"),
                Model::Impact(..) => unreachable!("impacts use a contact impulse"),
            };
            let shape = (PI * self.position * n).sin() / (PI * self.position).sin();
            let weight = if i == 0 {
                1.0
            } else {
                self.brightness * shape / (n * n)
            };
            Partial {
                angular: ratio * angular,
                gain: if ratio * angular < TAU * 19500.0 {
                    weight
                } else {
                    0.0
                },
                decay: self.decay * (1.0 + (n - 1.0) * (1.1 - self.material) * 0.45),
                reflection_divisors: [
                    1.0 + self.damping * i as f32,
                    1.0 + self.damping * 2.0 * i as f32,
                ],
            }
        });
        Resonator {
            patch: self,
            bank: Bank::Modes(modes),
        }
    }
}

impl Resonator {
    // Specialize the direct and reflected paths. Keep division and the
    // accumulation order of voices/1; reciprocal multiplication would drift.
    #[inline(always)]
    fn response<const PATH: usize>(&self, time: f32) -> f32 {
        if time <= 0.0 {
            return 0.0;
        }
        let p = &self.patch;
        let excitation = (time / p.attack).min(1.0);
        let modes = match &self.bank {
            Bank::Impact(body) => return body.response::<PATH>(time, excitation, None),
            Bank::Bow(bow) => return bow.response::<PATH>(p, time, excitation),
            Bank::Modes(modes) => modes,
        };
        if matches!(p.model, Model::Fm) {
            let damping = [0.0, p.damping, p.damping * 2.0][PATH];
            let carrier = modes[0].angular * time;
            let env = (-time * p.decay).exp();
            let index = p.brightness * 2.0 * env * p.position / (1.0 + damping);
            return (carrier + index * (carrier * (1.0 + p.material * 2.0)).sin()).sin()
                * env
                * excitation;
        }
        let mut sum = 0.0;
        for m in modes {
            if m.gain != 0.0 {
                let mode = m.gain * (time * m.angular).sin() * (-m.decay * time).exp();
                sum += if PATH == 0 {
                    mode
                } else {
                    mode / m.reflection_divisors[PATH - 1]
                };
            }
        }
        sum * excitation
    }

    pub fn mix(&self, frame: &mut [f32; 2], gain: [f32; 2], t: f32, remaining: f32) {
        let p = &self.patch;
        let fade = (remaining / p.release).min(1.0);
        let dry = self.response::<0>(t);
        let (early, late) = if p.reflection > 0.0 {
            (
                p.reflection * self.response::<1>(t - p.delay),
                p.reflection * 0.62 * self.response::<2>(t - p.delay * 1.41),
            )
        } else {
            (0.0, 0.0)
        };
        add_paths(frame, gain, fade, [dry, early, late]);
    }
}

#[inline]
fn add_paths(frame: &mut [f32; 2], gain: [f32; 2], fade: f32, [dry, early, late]: [f32; 3]) {
    frame[0] += fade * (dry * gain[0] + early * gain[1] + 0.5 * late * gain[0]);
    frame[1] += fade * (dry * gain[1] + late * gain[0] + 0.5 * early * gain[1]);
}

#[derive(Clone, Copy)]
pub(crate) struct Weather {
    seed: u32,
    wind: f32,
    rain: f32,
}

// Counter-based noise: smooth gusts and individual resonant droplets do
// not need a recording, mutable RNG, or a previous buffer after seeking.
fn smooth(frame: u64, period: u64, seed: u32) -> f32 {
    let i = (frame / period) as u32;
    let f = (frame % period) as f32 / period as f32;
    let a = noise(i ^ seed);
    a + (noise(i.wrapping_add(1) ^ seed) - a) * f * f * (3.0 - 2.0 * f)
}

impl Weather {
    pub fn mix(&self, block: &mut [[f32; 2]], start: u64) {
        if self.wind == 0.0 && self.rain == 0.0 {
            return;
        }
        for (i, frame) in block.iter_mut().enumerate() {
            let at = start + i as u64;
            let gust = 0.6 + 0.35 * smooth(at, 36_000, self.seed);
            for (side, sample) in frame.iter_mut().enumerate() {
                let seed = self.seed ^ [0x68ab293f, 0xace1344a][side];
                let air = smooth(at, 87, seed) + 0.34 * smooth(at, 13, !seed);
                let phase = (at % 2437) as f32 / RATE as f32;
                let drop = noise((at / 2437) as u32 ^ seed);
                let ping =
                    (TAU * (1420.0 + 580.0 * drop) * phase).sin() * (-190.0 * phase).exp() * drop;
                let rain = noise(at as u32 ^ seed) * 0.35 + ping;
                *sample += self.wind * gust * air + self.rain * rain;
            }
        }
    }
}
