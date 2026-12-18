//! Sample-free, host-independent continuous sound worlds and score rendering.
#![forbid(unsafe_code)]

pub mod after_rain;
mod arrangement;
pub mod battle;
mod bindings;
mod cues;
mod meter;
mod mixer;
pub use mixer::{Bus, MixChange, MixLevels};
mod performance;
pub use performance::Grid;
pub mod quality;
mod render;
mod room;
mod score;
mod studio;
mod synth;
mod take;
mod tone_mix;

pub use bindings::Dispatch;
pub use cues::Strike;
pub use render::{Beat, Player, State, MAX_CUES, PICKUP_FRAMES, RATE};
pub use score::{Song, MAX_BYTES};
pub use take::{Action, Session, TakeReport, MAX_TAKE_BYTES};

#[cfg(test)]
mod backing_tests;
#[cfg(test)]
mod binding_tests;
#[cfg(test)]
mod impact_tests;
#[cfg(test)]
mod mixer_tests;
#[cfg(test)]
mod performance_tests;
#[cfg(test)]
mod studio_tests;
#[cfg(test)]
mod take_tests;
#[cfg(test)]
mod tests;
