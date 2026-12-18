//! Three transient synthesis lanes. Envelope time is measured in rendered
//! frames, not host blocks, so a queued cue cannot duck the backing early.
use crate::{performance::Intensity, Song, RATE};
use anyhow::{ensure, Result};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Deserialize, Debug, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Bus {
    Music,
    Ambience,
    Effects,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MixChange {
    pub bus: Bus,
    #[serde(deserialize_with = "crate::bindings::normalized")]
    pub value: f32,
}

#[derive(Deserialize, Clone, Copy)]
#[serde(deny_unknown_fields)]
pub(crate) struct MixSpec {
    music: u8,
    ambience: u8,
    effects: u8,
    duck: u8,
    recover: u16,
}

impl MixSpec {
    pub fn validate(self) -> Result<Self> {
        ensure!(
            [self.music, self.ambience, self.effects, self.duck]
                .into_iter()
                .all(|n| n <= 100),
            "performance.mixer 的 music、ambience、effects、duck 须为 0–100"
        );
        ensure!(
            (50..=2000).contains(&self.recover),
            "performance.mixer.recover 须为 50–2000 ms"
        );
        Ok(self)
    }

    pub fn effects_gain(self) -> f32 {
        f32::from(self.effects) / 100.0
    }
}

impl Song {
    pub(crate) fn mix_spec(&self) -> Option<MixSpec> {
        self.performance.as_ref()?.mixer
    }
}

/// Absolute peaks after each fader and ducking, before the final soft limiter.
#[derive(Clone, Copy, Default, Serialize, Debug, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct MixLevels {
    pub music: f32,
    pub ambience: f32,
    pub effects: f32,
    pub max_duck: f32,
    pub current_duck: f32,
}

#[derive(Clone)]
pub(crate) struct Mixer {
    music: Intensity,
    ambience: Intensity,
    effects: Intensity,
    envelope: Intensity,
    depth: f32,
    recovery: usize,
    pub levels: MixLevels,
}

impl Mixer {
    pub fn new(spec: MixSpec) -> Self {
        Self {
            music: Intensity::new(f32::from(spec.music) / 100.0),
            ambience: Intensity::new(f32::from(spec.ambience) / 100.0),
            effects: Intensity::new(spec.effects_gain()),
            envelope: Intensity::new(0.0),
            depth: f32::from(spec.duck) / 100.0,
            recovery: usize::from(spec.recover) * RATE / 1000,
            levels: MixLevels::default(),
        }
    }

    pub fn set(&mut self, bus: Bus, value: f32) {
        match bus {
            Bus::Music => self.music.set(value),
            Bus::Ambience => self.ambience.set(value),
            Bus::Effects => self.effects.set(value),
        }
    }

    pub fn gain(&self, bus: Bus) -> f32 {
        match bus {
            Bus::Music => self.music.current(),
            Bus::Ambience => self.ambience.current(),
            Bus::Effects => self.effects.current(),
        }
    }

    pub fn combine(
        &mut self,
        output: &mut [[f32; 2]],
        ambience: &[[f32; 2]],
        effects: &[[f32; 2]],
        active: &[bool],
    ) {
        let levels = &mut self.levels;
        for (i, pair) in output.iter_mut().enumerate() {
            let wet = self.effects.next();
            if wet == 0.0 {
                // A muted cue must not leave a latent release on unmute.
                self.envelope = Intensity::new(0.0);
            } else if active[i] {
                self.envelope.ramp(self.depth, RATE / 125);
            } else {
                self.envelope.ramp(0.0, self.recovery);
            }
            let duck = self.envelope.next() * wet;
            let bed = self.music.next() * (1.0 - duck);
            let air = self.ambience.next();
            levels.current_duck = duck;
            levels.max_duck = levels.max_duck.max(duck);
            for (side, sample) in pair.iter_mut().enumerate() {
                let music = *sample * bed;
                let weather = ambience[i][side] * air;
                let cues = effects[i][side] * wet;
                levels.music = levels.music.max(music.abs());
                levels.ambience = levels.ambience.max(weather.abs());
                levels.effects = levels.effects.max(cues.abs());
                *sample = music + weather + cues;
            }
        }
    }
}
