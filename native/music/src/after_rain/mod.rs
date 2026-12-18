//! 雨停以后 / After Rain. The work is a set of initial conditions and
//! interactions. No score, timeline, tempo, named notes or recorded sound.
use crate::{room::Room, RATE};
use serde::Deserialize;
use sound::Body;

mod sound;
#[cfg(test)]
mod tests;

pub const REVISION: &str = "after-rain/1";
const SEED: u32 = 0x937a_014d;
const STEP: usize = RATE / 200;
const COUNT: usize = 6;

// Rest frequencies of the six vessels, stereo locations and damping times.
// These all resonate at once; the table has no temporal ordering.
const VESSELS: [(f64, f64, f64); COUNT] = [
    (121.0, -0.16, 1.62),
    (181.8, 0.29, 1.47),
    (242.4, -0.53, 1.24),
    (272.1, 0.61, 1.13),
    (302.9, -0.34, 0.94),
    (405.1, 0.44, 0.80),
];

#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Touch {
    Light,
    Firm,
}

#[derive(Default, Clone, Copy)]
struct Surface {
    charge: f64,
    memory: f64,
    distance: f64,
    feed: f64,
}

pub struct AfterRain {
    bodies: [Body; COUNT],
    surface: [Surface; COUNT],
    room: Room,
    coupled: bool,
    seed: u32,
    until_update: usize,
    pressure: f64,
    threshold: f64,
    swell: f64,
    drift: f64,
    focus: usize,
    target_gain: f64,
    gain: f64,
    #[cfg(test)]
    drops: u32,
}

impl AfterRain {
    pub fn new(coupled: bool) -> Self {
        Self {
            bodies: VESSELS.map(|(hz, pan, life)| Body::new(hz, pan, life)),
            room: Room::new(),
            surface: [Surface::default(); COUNT],
            coupled,
            seed: SEED,
            until_update: 0,
            pressure: 0.0,
            threshold: 0.0,
            swell: 0.62,
            drift: 0.0,
            focus: 1,
            target_gain: 1.0,
            gain: 1.0,
            #[cfg(test)]
            drops: 0,
        }
    }

    fn random(&mut self) -> f64 {
        let mut x = self.seed;
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        self.seed = x;
        f64::from(x) / 4294967296.0
    }

    fn excite(&mut self, index: usize, strength: f64) {
        let s = &mut self.surface[index];
        // Absorb less as the vessel fills. A burst never queues unbounded voices.
        s.charge += (1.0 - s.charge) * strength;
        s.memory += (1.0 - s.memory) * strength;
        self.focus = index;
        self.bodies[index].excite(s.charge, strength);
    }

    /// Excitation starts at the next rendered sample. No change of clock or RNG.
    pub fn touch(&mut self, touch: Touch) {
        let (offset, strength) = match touch {
            Touch::Light => (1, 0.38),
            Touch::Firm => (2, 0.95),
        };
        self.excite((self.focus + offset) % COUNT, strength);
    }

    // Time constants in this control loop are for a fixed 5 ms integration
    // interval, independent of both caller block size and UI event rate.
    fn evolve(&mut self) {
        let mut energy = 0.0;
        let prev = self.surface;
        for (i, s) in self.surface.iter_mut().enumerate() {
            let left = prev[(i + COUNT - 1) % COUNT];
            let right = prev[(i + 1) % COUNT];
            // The wet branch diverts a fraction of the decaying excitation
            // into nearby shells. A convex mix followed by loss, not additive
            // feedback. Far resonances have their own, much slower build-up.
            let local = if self.coupled {
                0.42 * s.charge + 0.42 * left.charge + 0.16 * right.charge
            } else {
                s.charge
            };
            s.feed += 0.013 * (local - s.feed);
            s.distance += 0.004 * (s.feed - s.distance);
            s.charge *= 0.987;
            s.memory = 0.9998 * (s.memory * 0.99945 + local * 0.00055);
            energy += s.charge + 0.55 * s.distance;
            self.bodies[i].bloom(s.distance);
        }
        // A hand can fill all six vessels. Ease back the whole field rather
        // than clipping the attacks. Isolated bodies concentrate energy:
        // trim their monitor by ~1.2 dB when sparse, less as they fill up.
        let load = (energy - 1.0).max(0.0);
        self.target_gain = 1.0 / (1.0 + 0.47 * load);
        if !self.coupled {
            self.target_gain *= 1.0 - 0.135 / (1.0 + load);
        }
        // A slow, damped, randomly driven tide. A recent cluster holds back
        // further excitation without stopping the free decay of the room.
        self.drift =
            (self.drift * 0.998 + (self.random() - 0.5) * 0.00019 + (0.5 - self.swell) * 0.000006)
                .clamp(-0.002, 0.002);
        self.swell = (self.swell + self.drift).clamp(0.0, 1.0);
        self.pressure += (0.0024 + 0.011 * self.swell) / (1.0 + 3.7 * energy * energy);
        if self.pressure >= self.threshold {
            let weights = self
                .surface
                .map(|s| (0.16 + 1.8 * s.memory + 0.7 * s.distance) / (1.0 + 15.0 * s.charge));
            let mut target = self.random() * weights.iter().sum::<f64>();
            let mut index = 0;
            while index + 1 < COUNT && target >= weights[index] {
                target -= weights[index];
                index += 1;
            }
            let strength = 0.26 + 0.38 * self.random() + 0.16 * self.swell;
            self.excite(index, strength);
            self.pressure = 0.0;
            self.threshold = 0.27 + self.random().powi(2) * 1.04;
            #[cfg(test)]
            {
                self.drops += 1;
            }
        }
    }

    /// Writes the entire stereo block without allocation or host calls.
    pub fn render(&mut self, output: &mut [[f32; 2]]) {
        for frame in output {
            if self.until_update == 0 {
                self.evolve();
                self.until_update = STEP;
            }
            self.until_update -= 1;
            let mut sum = [0.0; 2];
            for body in &mut self.bodies {
                body.add_to(&mut sum);
            }
            self.gain += 0.0005 * (self.target_gain - self.gain);
            *frame = self.room.mix(sum).map(|x| {
                let y = self.gain * x;
                (y / (1.0 + y.abs())) as f32
            });
        }
    }
}
