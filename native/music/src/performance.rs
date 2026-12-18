//! Compile named sections, algorithmic layers and game cues into bounded note banks.
use crate::{
    cues::{CueBank, Effect},
    score::Object,
    studio::Palette,
    synth::{Note, Voice},
    State, RATE,
};
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use std::collections::BTreeSet;

#[derive(Clone, Copy, Deserialize, serde::Serialize, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Grid {
    Now,
    Beat,
    Bar,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Variation {
    Fixed,
    Seeded,
    Stream,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Layer {
    Both,
    Explore,
    Tension,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Section {
    name: String,
    bars: u8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Track {
    voice: String,
    section: String,
    layer: Layer,
    variation: Variation,
    pulses: u8,
    rotation: u8,
    length: u8,
    degrees: Vec<u8>,
    register: u8,
    level: u8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Program {
    sections: Vec<Object<Section>>,
    tracks: Vec<Object<Track>>,
    cues: Vec<Object<Effect>>,
    intensity: u8,
    #[serde(default)]
    bindings: Vec<Object<crate::bindings::Binding>>,
    #[serde(default, deserialize_with = "crate::score::present")]
    mixer: Option<Object<crate::mixer::MixSpec>>,
    #[serde(default, deserialize_with = "crate::score::present")]
    pub backing: Option<Object<crate::arrangement::Backing>>,
}

pub(crate) struct Performance {
    sections: Vec<(String, usize)>,
    tracks: Vec<TrackBank>,
    pub cues: Vec<CueBank>,
    pub bindings: Vec<crate::bindings::Binding>,
    pub mixer: Option<crate::mixer::MixSpec>,
    pub intensity: f32,
    bars: usize,
}

struct TrackBank {
    rules: Track,
    seed: u32,
    notes: Vec<[Note; 3]>,
    steps: Vec<u8>,
}

pub(crate) fn identifier(text: &str) -> bool {
    (1..=24).contains(&text.len()) && text.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
}

// Evenly distribute pulses around a 16-step cycle, then rotate.
pub(crate) fn pulse_steps(pulses: u8, rotation: u8) -> impl Iterator<Item = u8> {
    (0..16).filter(move |s| ((s + 16 - rotation) % 16) * pulses % 16 < pulses)
}

impl Program {
    pub(crate) fn compile(self, palette: &Palette, chords: &[[u8; 3]]) -> Result<Performance> {
        ensure!(self.intensity <= 100, "performance.intensity 应为 0–100");
        ensure!(
            (1..=16).contains(&self.sections.len())
                && self.tracks.len() <= 6
                && self.cues.len() <= 8,
            "需要 1–16 个乐段、至多 6 个附加轨和 8 个事件"
        );
        let mut sections = Vec::new();
        let mut seen = BTreeSet::new();
        let mut total = 0;
        for Object(section) in self.sections {
            ensure!(
                section.bars > 0
                    && identifier(&section.name)
                    && section.name != "all"
                    && seen.insert(section.name.clone()),
                "乐段名称无效、重复或长度为零"
            );
            total += section.bars as usize;
            sections.push((section.name, total));
        }
        ensure!(total == chords.len(), "乐段总长度必须与 bars 数量一致");
        let mut tracks = Vec::new();
        for (i, Object(track)) in self.tracks.into_iter().enumerate() {
            let number = i + 1;
            ensure!(
                track.section == "all" || seen.contains(&track.section),
                "第 {number} 轨的乐段不存在"
            );
            ensure!(
                (1..=16).contains(&track.pulses)
                    && track.rotation < 16
                    && (1..=16).contains(&track.length)
                    && (1..=16).contains(&track.degrees.len())
                    && track.degrees.iter().all(|d| *d <= 2),
                "第 {number} 轨的节奏或和弦索引越界"
            );
            ensure!(
                track.register <= 2 && (1..=100).contains(&track.level),
                "第 {number} 轨音域或音量越界"
            );
            ensure!(
                u16::from(track.length) * u16::from(track.pulses) <= 32,
                "第 {number} 轨超出复音预算：length × pulses 不得超过 32"
            );
            let patch = *palette
                .patches
                .get(&track.voice)
                .with_context(|| format!("第 {number} 轨的乐器不存在"))?;
            let notes = chords
                .iter()
                .map(|chord| {
                    chord.map(|key| {
                        Note::new(
                            Voice::Designed(patch),
                            key + 12 * track.register,
                            0,
                            1,
                            track.level as f32 * 0.0009,
                            0.0,
                        )
                    })
                })
                .collect();
            let steps = pulse_steps(track.pulses, track.rotation).collect();
            tracks.push(TrackBank {
                rules: track,
                notes,
                steps,
                seed: palette.seed ^ (number as u32).wrapping_mul(0x9e3779b9),
            });
        }
        let mut cues = Vec::new();
        seen.clear();
        for Object(effect) in self.cues {
            let bank = effect.compile(palette, chords)?;
            ensure!(
                identifier(&bank.name) && bank.name != "pickup" && seen.insert(bank.name.clone()),
                "事件名称无效或重复，pickup 为保留名称"
            );
            cues.push(bank);
        }
        let mixer = self.mixer.map(|Object(spec)| spec.validate()).transpose()?;
        Ok(Performance {
            bindings: crate::bindings::compile(self.bindings, &seen, &sections, mixer.is_some())?,
            mixer,
            sections,
            tracks,
            cues,
            intensity: self.intensity as f32 * 0.01,
            bars: total,
        })
    }
}

impl Performance {
    pub fn section(&self, bar: u32) -> &str {
        let index = bar as usize % self.bars;
        &self
            .sections
            .iter()
            .find(|(_, end)| index < *end)
            .expect("validated section span")
            .0
    }

    pub fn mix(
        &self,
        block: &mut [[f32; 2]],
        (bar, score_bar): (u32, u32),
        state: State,
        offset: usize,
        at: impl Fn(u8) -> usize,
        intensity: &mut Intensity,
    ) {
        let index = score_bar as usize;
        let section = self.section(score_bar);
        let mut scratch = [[0.0; 2]; 512];
        for (chunk, out) in block.chunks_mut(512).enumerate() {
            let temp = &mut scratch[..out.len()];
            temp.fill([0.0; 2]);
            let from = offset + chunk * 512;
            // A 512-frame block crosses at most one grid step. The Euclidean
            // distribution and pulses * length <= 32 bound each layer to
            // two simultaneous tones plus one new attack (18 slots in all).
            let mut tones = crate::tone_mix::Batch::default();
            for track in &self.tracks {
                let rule = &track.rules;
                if rule.section != "all" && rule.section != section {
                    continue;
                }
                if matches!(
                    (&rule.layer, state),
                    (Layer::Explore, State::Tension) | (Layer::Tension, State::Explore)
                ) {
                    continue;
                }
                for (i, &step) in track.steps.iter().enumerate() {
                    let start = at(step);
                    let end = at((step + rule.length).min(16));
                    if start >= from + temp.len() || end <= from {
                        continue;
                    }
                    let choice = match rule.variation {
                        Variation::Fixed => i,
                        Variation::Seeded => pick(track.seed, index as u32, step),
                        Variation::Stream => pick(track.seed, bar, step),
                    };
                    let tone = rule.degrees[choice % rule.degrees.len()] as usize;
                    tones.push(&track.notes[index][tone], start as u64, end - start);
                }
            }
            tones.mix(temp, from as u64);
            for (dst, src) in out.iter_mut().zip(temp) {
                let gain = intensity.next();
                dst[0] += src[0] * gain;
                dst[1] += src[1] * gain;
            }
        }
    }
}

fn pick(seed: u32, bar: u32, step: u8) -> usize {
    let input = seed ^ bar.wrapping_mul(0x85ebca6b) ^ u32::from(step);
    let x = (input ^ (input >> 16)).wrapping_mul(0x7feb352d);
    (x ^ (x >> 15)) as usize
}

#[derive(Clone)]
pub(crate) struct Intensity {
    current: f32,
    target: f32,
    remaining: usize,
}

impl Intensity {
    pub fn new(value: f32) -> Self {
        Self {
            current: value,
            target: value,
            remaining: 0,
        }
    }
    pub fn set(&mut self, value: f32) {
        self.ramp(value, RATE / 40);
    }
    pub fn ramp(&mut self, value: f32, frames: usize) {
        if self.target != value {
            self.target = value;
            self.remaining = frames;
        }
    }
    pub fn current(&self) -> f32 {
        self.current
    }
    pub fn next(&mut self) -> f32 {
        if self.remaining != 0 {
            self.current += (self.target - self.current) / self.remaining as f32;
            self.remaining -= 1;
        }
        self.current
    }
}
