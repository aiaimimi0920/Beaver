//! Distinct score shapes: pitched gestures follow the onset chord, contacts
//! have one fixed resonator. Neither can silently absorb the other's fields.
use crate::{
    studio::{
        impact::{Contact, Impact},
        Palette,
    },
    synth::{stereo, Note, Voice},
    Grid, Song, RATE,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};

/// Narrow only after checking the original host/JSON values. Store exactly
/// the single-precision controls the renderer will use, not resolved gains.
#[derive(Serialize, Deserialize)]
#[serde(try_from = "StrikeInput")]
pub struct Strike {
    event: String,
    force: f32,
    pan: f32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct StrikeInput {
    event: String,
    force: f64,
    pan: f64,
}

impl TryFrom<StrikeInput> for Strike {
    type Error = &'static str;
    fn try_from(input: StrikeInput) -> Result<Self, Self::Error> {
        Self::new(input.event, input.force, input.pan)
            .ok_or("敲击力度须为 (0,1]，声像偏移须为 −1 至 1")
    }
}

impl Strike {
    pub fn new(event: String, force: f64, pan: f64) -> Option<Self> {
        if !(force <= 1.0 && (force as f32) > 0.0 && (-1.0..=1.0).contains(&pan)) {
            return None;
        }
        Some(Self {
            event,
            force: force as f32,
            pan: pan as f32,
        })
    }
}

impl Song {
    pub(crate) fn strike(&self, hit: &Strike) -> Option<(usize, Grid, [f32; 2])> {
        let (Some(id), grid) = self.effect(&hit.event)? else {
            return None;
        };
        let Sound::Impact(body) = &self.performance.as_ref()?.cues[id].sound else {
            return None;
        };
        let pan = (body.pan + hit.pan).clamp(-1.0, 1.0);
        Some((id, grid, stereo(body.level * hit.force, pan)))
    }
}

#[derive(Deserialize)]
#[serde(untagged, expecting = "三音事件或单次敲击事件（字段不可混用）")]
pub(crate) enum Effect {
    Gesture(Gesture),
    Contact(Contact),
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Gesture {
    event: String,
    voice: String,
    grid: Grid,
    degrees: [u8; 3],
    register: u8,
    gap: u8,
    level: u8,
}

enum Sound {
    Chords(Vec<[Note; 3]>, usize),
    Impact(Box<Impact>),
}

pub(crate) struct CueBank {
    pub name: String,
    pub grid: Grid,
    sound: Sound,
}

impl CueBank {
    pub fn is_impact(&self) -> bool {
        matches!(self.sound, Sound::Impact(_))
    }

    pub fn tones(&self, bar: usize) -> (&[Note], usize) {
        match &self.sound {
            Sound::Chords(rows, spacing) => (&rows[bar], *spacing),
            Sound::Impact(hit) => (std::slice::from_ref(&hit.note), 0),
        }
    }
}

impl Effect {
    pub fn compile(self, palette: &Palette, chords: &[[u8; 3]]) -> Result<CueBank> {
        let effect = match self {
            Self::Contact(contact) => {
                let note = contact.compile(palette)?;
                return Ok(CueBank {
                    name: contact.event,
                    grid: contact.grid,
                    sound: Sound::Impact(Box::new(note)),
                });
            }
            Self::Gesture(gesture) => gesture,
        };
        ensure!(
            effect.register <= 2
                && effect.gap <= 120
                && (1..=100).contains(&effect.level)
                && effect.degrees.iter().all(|d| *d <= 2),
            "事件 {} 的和弦索引、音域、间隔或音量越界",
            effect.event
        );
        let patch = *palette
            .patches
            .get(&effect.voice)
            .with_context(|| format!("事件 {} 的乐器不存在", effect.event))?;
        let notes = chords
            .iter()
            .map(|chord| {
                effect.degrees.map(|degree| {
                    Note::new(
                        Voice::Designed(patch),
                        chord[degree as usize] + 12 * effect.register,
                        0,
                        1,
                        effect.level as f32 * 0.0011,
                        0.0,
                    )
                })
            })
            .collect();
        Ok(CueBank {
            name: effect.event,
            grid: effect.grid,
            sound: Sound::Chords(notes, effect.gap as usize * RATE / 1000),
        })
    }
}
