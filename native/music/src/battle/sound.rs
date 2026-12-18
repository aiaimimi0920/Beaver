//! Synthetic drum skins, split plucked strings, bowed section and cue.
//! All tables are analytic single cycles. No samples, file access or score.
use crate::{room::Room, RATE};
use std::f64::consts::{FRAC_PI_4, TAU};

const N: usize = 2048;
const DT: f64 = 1.0 / RATE as f64;

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Part {
    Great,
    Side,
    Rim,
    Wash,
    Lute,
    Bow,
    Strings,
    Bass,
    Cue,
}

struct Waves {
    sine: Vec<f64>,
    gut: Vec<f64>,
    bow: Vec<f64>,
}

impl Waves {
    fn new() -> Self {
        let table = |weights: &[f64]| {
            (0..N)
                .map(|i| {
                    let p = TAU * i as f64 / N as f64;
                    weights
                        .iter()
                        .enumerate()
                        .map(|(h, w)| w * (p * (h + 1) as f64).sin())
                        .sum()
                })
                .collect()
        };
        Self {
            sine: table(&[1.0]),
            gut: table(&[
                0.51, 0.53, 0.31, 0.09, -0.07, -0.13, -0.08, 0.02, 0.06, 0.045, 0.02,
            ]),
            bow: table(&[0.74, 0.29, 0.22, 0.11, 0.11, 0.09, 0.045, 0.028, 0.03]),
        }
    }
}

#[inline]
fn sample(wave: &[f64], phase: &mut f64, delta: f64) -> f64 {
    *phase += delta;
    if *phase >= N as f64 {
        *phase -= N as f64;
    }
    let i = *phase as usize;
    let a = wave[i];
    a + (wave[(i + 1) & (N - 1)] - a) * (*phase - i as f64)
}

fn loss(seconds: f64) -> f64 {
    (-DT / seconds).exp()
}

struct Voice {
    kind: Part,
    delay: usize,
    left: usize,
    release: usize,
    phases: [f64; 3],
    speed: f64,
    gains: [f64; 2],
    level: f64,
    attack: f64,
    onset: f64,
    fall: f64,
    color: f64,
    dull: f64,
    noise: u32,
    low: f64,
}

impl Voice {
    fn new(kind: Part, hz: f64, gain: f64, pan: f64, span: usize, seed: u32) -> Self {
        use Part::*;
        // Amplitude and brightness decay independently. A drum head
        // relaxes in pitch, while a string keeps a much longer body.
        let (rise, life, edge, tail) = match kind {
            Great => (0.0016, 0.255, 0.048, 0.075),
            Side => (0.0009, 0.146, 0.035, 0.055),
            Rim => (0.0004, 0.065, 0.017, 0.025),
            Wash => (0.018, 0.34, 0.135, 0.120),
            Lute => (0.0014, 0.34, 0.083, 0.061),
            Bow => (0.073, 3.4, 0.26, 0.235),
            Strings => (0.104, 3.7, 0.32, 0.198),
            Bass => (0.012, 0.42, 0.08, 0.110),
            Cue => (0.002, 0.09, 0.024, 0.036),
        };
        let (r, l) = ((1.0 + pan) * FRAC_PI_4).sin_cos();
        let release = (tail * RATE as f64) as usize;
        Self {
            kind,
            delay: 0,
            left: span + release,
            release,
            phases: [
                0.0,
                (seed % 641) as f64,
                if kind == Strings {
                    (seed % N as u32) as f64
                } else {
                    0.0
                },
            ],
            speed: hz * DT * N as f64,
            gains: [gain * l, gain * r],
            level: 1.0,
            attack: loss(rise),
            onset: 1.0,
            fall: loss(life),
            color: 1.0,
            dull: loss(edge),
            noise: seed,
            low: 0.0,
        }
    }

    #[inline]
    fn grain(&mut self, pass: f64) -> f64 {
        self.noise = self.noise.wrapping_mul(1664525).wrapping_add(1013904223);
        let x = self.noise as i32 as f64 / i32::MAX as f64;
        let old = self.low;
        self.low += pass * (x - self.low);
        self.low - old * 0.72
    }

    #[inline]
    fn next(&mut self, w: &Waves) -> f64 {
        use Part::*;
        let s = self.speed;
        let c = self.color;
        let x = match self.kind {
            Great | Side | Rim => {
                let v = s * (1.0 + 0.39 * c * c);
                let body = sample(&w.sine, &mut self.phases[0], v);
                let skin = sample(&w.sine, &mut self.phases[1], v * 1.594);
                let shell = sample(&w.gut, &mut self.phases[2], s * 2.146);
                let stick = self.grain(0.56) * c * c;
                0.73 * body + (0.24 + 0.19 * c) * skin + 0.32 * c * shell + 1.06 * stick
            }
            Wash => self.grain(0.86),
            Lute => {
                let pick = self.grain(0.68);
                let s = s * (1.0 + 0.009 * c * c);
                let body = sample(&w.sine, &mut self.phases[0], s);
                let twin = sample(&w.sine, &mut self.phases[1], s * 1.003);
                let wire = sample(&w.gut, &mut self.phases[2], s * 1.0008);
                0.58 * body + 0.18 * twin + (0.19 + 0.91 * c) * wire + 0.25 * c * c * c * pick
            }
            Strings => {
                // Two desks with independent bow changes and a slow pitch
                // drift. Bright harmonics bloom after the leading pluck.
                let drift = sample(
                    &w.sine,
                    &mut self.phases[2],
                    (4.75 + 0.14 * s) * DT * N as f64,
                );
                let a = sample(&w.bow, &mut self.phases[0], s * (0.997 + 0.0033 * drift));
                let b = sample(&w.gut, &mut self.phases[1], s * (1.002 - 0.0016 * drift));
                0.78 * a + (0.47 - 0.21 * c) * b
            }
            Bow | Bass => {
                let a = sample(&w.bow, &mut self.phases[0], s * 0.9976);
                let b = sample(&w.bow, &mut self.phases[1], s * 1.0029);
                let base = sample(&w.sine, &mut self.phases[2], s);
                0.47 * (a + b) + 0.32 * base
            }
            Cue => {
                sample(&w.sine, &mut self.phases[0], s)
                    + 0.17 * c * sample(&w.sine, &mut self.phases[1], s * 2.0)
            }
        };
        let fade = (self.left as f64 / self.release as f64).min(1.0);
        self.left -= 1;
        self.onset *= self.attack;
        self.level *= self.fall;
        self.color *= self.dull;
        x * self.level * (1.0 - self.onset) * fade
    }
}

pub(super) struct Band {
    waves: Waves,
    voices: Vec<Voice>,
    room: Room,
    seed: u32,
    pub overflow: bool,
}

impl Band {
    pub fn new() -> Self {
        Self {
            waves: Waves::new(),
            voices: Vec::with_capacity(48),
            room: Room::new(),
            seed: 9761,
            overflow: false,
        }
    }

    pub fn play(&mut self, kind: Part, hz: f64, gain: f64, pan: f64, frames: usize, delay: usize) {
        if self.voices.len() == 48 {
            self.overflow = true;
            return;
        }
        // Adding desks or monitoring a cue must never advance the seed
        // used for the original players.
        if !matches!(kind, Part::Cue | Part::Strings) {
            self.seed = self.seed.wrapping_mul(48271).wrapping_add(1);
        }
        let seed = if kind == Part::Strings {
            self.seed ^ (delay as u32).wrapping_mul(0x9e37_79b9)
        } else {
            self.seed
        };
        let mut v = Voice::new(kind, hz, gain, pan, frames, seed);
        v.delay = delay;
        self.voices.push(v);
    }

    pub fn damp(&mut self) {
        self.voices.retain(|v| v.delay == 0 || v.kind == Part::Cue);
        for v in &mut self.voices {
            if v.kind != Part::Cue {
                v.left = v.left.min(v.release);
            }
        }
    }

    #[inline]
    pub fn next(&mut self) -> [f64; 2] {
        let mut dry = [0.0; 2];
        let mut cue = 0.0;
        let mut i = 0;
        while i < self.voices.len() {
            let v = &mut self.voices[i];
            if v.delay > 0 {
                v.delay -= 1;
            } else {
                let x = v.next(&self.waves);
                if v.kind == Part::Cue {
                    cue += x * v.gains[0];
                } else {
                    dry[0] += x * v.gains[0];
                    dry[1] += x * v.gains[1];
                }
                if v.left == 0 {
                    self.voices.swap_remove(i);
                    continue;
                }
            }
            i += 1;
        }
        self.room.mix(dry).map(|y| y + cue)
    }
}
