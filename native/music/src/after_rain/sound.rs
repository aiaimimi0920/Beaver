//! Dry ceramic contact, slow sympathetic body and a small diffuse stereo room.
use crate::RATE;
use std::f64::consts::{FRAC_PI_4, TAU};

struct Mode {
    re: f64,
    im: f64,
    cos: f64,
    sin: f64,
}

impl Mode {
    fn new(hz: f64) -> Self {
        let (sin, cos) = (TAU * hz / RATE as f64).sin_cos();
        Self {
            re: 1.0,
            im: 0.0,
            cos,
            sin,
        }
    }

    #[inline]
    fn next(&mut self) -> f64 {
        let x = self.re * self.cos - self.im * self.sin;
        self.im = self.im * self.cos + self.re * self.sin;
        self.re = x;
        self.im
    }
}

pub(super) struct Body {
    base: Mode,
    shadow: Mode,
    rim: Mode,
    glaze: Mode,
    air: Mode,
    gains: [f64; 2],
    loss: f64,
    drive: f64,
    edge: f64,
    surface: f64,
    tint: f64,
    distant: f64,
    resonance: f64,
}

impl Body {
    pub fn new(hz: f64, pan: f64, life: f64) -> Self {
        let (right, left) = ((1.0 + pan) * FRAC_PI_4).sin_cos();
        Self {
            base: Mode::new(hz),
            shadow: Mode::new(hz * 1.0019),
            rim: Mode::new(hz * 2.001),
            glaze: Mode::new(hz * 3.014),
            air: Mode::new(hz * 5.137),
            gains: [left, right],
            loss: (-1.0 / (RATE as f64 * life)).exp(),
            drive: 0.0,
            edge: 0.0,
            surface: 0.0,
            tint: 0.0,
            distant: 0.0,
            resonance: 0.0,
        }
    }

    pub fn excite(&mut self, charge: f64, force: f64) {
        self.drive += charge * (1.0 - self.drive);
        self.edge += force * force * (1.0 - self.edge);
    }

    pub fn bloom(&mut self, energy: f64) {
        self.distant = energy;
    }

    #[inline]
    pub fn add_to(&mut self, out: &mut [f64; 2]) {
        // Smooth the stepped energy controls in the sample domain. Phase is
        // continuous even when a hand touches an already vibrating vessel.
        self.surface += 0.0016 * (self.drive - self.surface);
        self.tint += 0.004 * (self.edge - self.tint);
        self.resonance += 0.00055 * (self.distant - self.resonance);
        self.drive *= self.loss;
        self.edge *= 0.99986;
        let body = self.base.next();
        let other = self.shadow.next();
        let rim = self.rim.next();
        let glaze = self.glaze.next();
        let air = self.air.next();
        let close = self.surface * (0.114 * rim + 0.047 * body + 0.016 * glaze)
            + self.tint * (0.039 * glaze + 0.019 * air);
        let far = self.resonance * (0.44 * body + 0.28 * other + 0.055 * rim);
        out[0] += self.gains[0] * close + self.gains[1] * far;
        out[1] += self.gains[1] * close + self.gains[0] * far;
    }
}
