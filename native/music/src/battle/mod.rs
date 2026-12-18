//! 朔风行 — a generative battle cue. The pulse belongs to this work,
//! not to the engine. There is no score parser, timeline or audio asset.
use crate::RATE;
use serde::{Deserialize, Serialize};
use sound::{Band, Part};

mod ensemble;
#[cfg(test)]
mod ensemble_tests;
mod players;
mod sound;
#[cfg(test)]
mod tests;

pub const REVISION: &str = "north-wind/1";
pub const ENSEMBLE_REVISION: &str = "north-wind/ensemble/1";
pub const SEED: u32 = 0xc018_6bd9;
pub const TAIL: usize = RATE * 3;
const STEP: usize = RATE / 15; // one subdivision at a 112.5 bpm walking pulse
const PHRASE: usize = 64;
const ROOT: f64 = 73.416_191_98;

#[derive(Clone, Copy, PartialEq, Debug, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Orchestration {
    Original,
    Ensemble,
}

impl Orchestration {
    pub fn revision(self) -> &'static str {
        match self {
            Self::Original => REVISION,
            Self::Ensemble => ENSEMBLE_REVISION,
        }
    }
}

#[derive(Clone, Copy, PartialEq, Debug, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Signal {
    Ease,
    Advance,
    Press,
    Resolve,
}

#[derive(Clone, Copy, PartialEq, Debug, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Section {
    Call,
    Theme,
    Answer,
    Rush,
    Space,
    Return,
    End,
}

pub struct Battle {
    band: Band,
    orchestration: Orchestration,
    random: u32,
    section: Section,
    step: usize,
    until: usize,
    energy: f64,
    demand: Option<f64>,
    rounds: u32,
    turn: u32,
    rushes: u8,
    ending: Option<usize>,
    cue_wait: usize,
    with_cues: bool,
}

impl Battle {
    pub fn new(with_cues: bool) -> Self {
        Self::with_orchestration(with_cues, Orchestration::Original)
    }

    pub fn with_orchestration(with_cues: bool, orchestration: Orchestration) -> Self {
        Self {
            band: Band::new(),
            orchestration,
            random: SEED,
            section: Section::Call,
            step: 0,
            until: 0,
            energy: 0.38,
            demand: None,
            rounds: 0,
            turn: 0,
            rushes: 0,
            ending: None,
            cue_wait: 0,
            with_cues,
        }
    }

    pub fn section(&self) -> Section {
        self.section
    }
    pub fn exhausted(&self) -> bool {
        self.band.overflow
    }

    pub fn signal(&mut self, signal: Signal) {
        if self.ending.is_some() {
            return;
        }
        if self.with_cues && self.cue_wait == 0 {
            self.cue_wait = RATE / 4;
            self.band.play(Part::Cue, 1174.66, 0.119, 0., RATE / 12, 0);
            self.band
                .play(Part::Cue, 1567.98, 0.086, 0., RATE / 9, RATE / 13);
        }
        let target = match signal {
            Signal::Ease => 0.1,
            Signal::Advance => 0.54,
            Signal::Press => 1.0,
            Signal::Resolve => {
                self.ending = Some(TAIL);
                return;
            }
        };
        // A brief fluctuation cannot restart the theme or jump sections.
        self.demand = Some(target);
    }

    fn next_section(&mut self) {
        use Section::*;
        self.random ^= self.random << 13;
        self.random ^= self.random >> 17;
        self.random ^= self.random << 5;
        self.turn = self.random % 4;
        self.section = match self.section {
            Call => Theme,
            Theme | Return => Answer,
            Answer if self.energy > 0.31 => {
                self.rushes = 0;
                Rush
            }
            Answer => Space,
            Rush if self.energy > 0.74 && self.rushes < 1 => {
                self.rushes += 1;
                Rush
            }
            Rush => Space,
            Space => {
                self.rounds += 1;
                Return
            }
            End => End,
        };
    }

    fn conduct(&mut self) {
        use Section::*;
        if self.ending.is_some() {
            if self.section != End {
                self.section = End;
                self.band.damp();
                self.land();
            }
            return;
        }
        if self.step == PHRASE {
            self.step = 0;
            self.next_section();
        }
        let desired = self.demand.unwrap_or(match self.section {
            Call => 0.51,
            Theme => 0.56,
            Answer => 0.73,
            Rush => 0.93,
            Space => 0.16,
            Return => {
                if self.rounds % 2 == 0 {
                    0.42
                } else {
                    0.67
                }
            }
            End => unreachable!(),
        });
        self.energy += 0.059 * (desired - self.energy);
        self.perform();
        self.step += 1;
    }

    /// Output is frame deterministic. Resolution produces a final gesture
    /// on the next subdivision, then a bounded tail, then exact silence.
    pub fn render(&mut self, dst: &mut [[f32; 2]]) {
        for frame in dst {
            if self.ending == Some(0) {
                *frame = [0.0; 2];
                continue;
            }
            if self.until == 0 {
                self.conduct();
                self.until = STEP;
            }
            self.until -= 1;
            self.cue_wait = self.cue_wait.saturating_sub(1);
            let fade = if let Some(left) = &mut self.ending {
                *left -= 1;
                (*left as f64 / (RATE / 2) as f64).min(1.)
            } else {
                1.0
            };
            *frame = self.band.next().map(|x| {
                let v = 0.86 * x;
                (fade * v / (1.0 + v.abs())) as f32
            });
        }
    }
}
