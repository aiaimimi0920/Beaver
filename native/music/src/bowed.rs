//! A continuously driven string, not an extended pluck. The string and body
//! are evaluated from note age so seeks and different block sizes agree.
use super::{smooth, Patch, PI, RATE, TAU};

const HARMONICS: usize = 16;

pub(super) struct Bow {
    angular: f64,
    modulation: f64,
    rate: f64,
    weights: [[f32; HARMONICS]; 3],
    grit: u32,
}

// Broad resonances of a fictional hollow body. Their centres depend on the
// material, not the played note. No spectrum or impulse is read from a file.
fn radiation(hz: f32, material: f32) -> f32 {
    let f = hz / (0.78 + 0.44 * material);
    let peak = |centre, width| {
        let x: f32 = (f - centre) / width;
        1.0 / (1.0 + x * x)
    };
    0.53 + 0.55 * peak(430.0, 115.0) + 0.44 * peak(1080.0, 245.0) + 0.72 * peak(2730.0, 525.0)
}

impl Bow {
    pub(super) fn tune(p: Patch, angular: f32) -> Self {
        let hz = angular / TAU;
        let mut weights = [[0.0; HARMONICS]; 3];
        // Approximate a periodic stick/slip velocity ramp with a finite
        // return stroke. A wider slip fraction rounds off more harmonics.
        let slip = 0.035 + 0.245 * p.position;
        for i in 0..HARMONICS {
            let n = (i + 1) as f32;
            let frequency = n * hz;
            // Leave headroom for vibrato and smoothly taper the last octave.
            let band = ((18_000.0 - frequency) / 9000.0).clamp(0.0, 1.0);
            if band == 0.0 {
                break;
            }
            let x = PI * n * slip;
            let tilt = 1.0 / (1.0 + (1.0 - p.brightness) * (n - 1.0) * 0.8);
            let gain = band * (x.sin() / x) * tilt * radiation(frequency, p.material) / n;
            for (path, line) in weights.iter_mut().enumerate() {
                line[i] = gain / (1.0 + p.damping * path as f32 * i as f32);
            }
        }
        let angular = f64::from(angular);
        Self {
            angular,
            modulation: angular * ((f64::from(p.vibrato) / 1200.0).exp2() - 1.0),
            rate: std::f64::consts::TAU * (5.0 + 0.7 * f64::from(p.material)),
            weights,
            grit: hz.to_bits() ^ 0x84b2_2fa1,
        }
    }

    fn phase(&self, t: f32, attack: f32) -> f64 {
        let base = self.angular * f64::from(t);
        let age = f64::from(t - attack - 0.045);
        if age <= 0.0 || self.modulation == 0.0 {
            return base;
        }
        // Integrate (1-exp(-a*u))*sin(w*u). Multiplying time by the
        // instantaneous frequency instead would widen vibrato indefinitely.
        let a = 8.0;
        let w = self.rate;
        let (sin, cos) = (w * age).sin_cos();
        let rise = (w - (-a * age).exp() * (a * sin + w * cos)) / (a * a + w * w);
        base + self.modulation * ((1.0 - cos) / w - rise)
    }

    #[inline]
    pub(super) fn response<const PATH: usize>(&self, p: &Patch, t: f32, attack: f32) -> f32 {
        let (sin, cos) = self.phase(t, p.attack).sin_cos();
        let mut previous = 0.0;
        let mut current = sin as f32;
        let twice_cos = 2.0 * cos as f32;
        let mut tone = 0.0;
        // Sine addition recurrence resets every frame. There is no oscillator
        // state to warm up when seeking or rendering a delayed reflection.
        for weight in self.weights[PATH] {
            tone += weight * current;
            (previous, current) = (current, twice_cos * current - previous);
        }
        let at = (t * RATE as f32).round() as u64;
        let pressure = 0.74 + 0.26 * (-t * p.decay).exp() + 0.035 * smooth(at, 3751, self.grit);
        let scrape = smooth(at, 6, !self.grit) - smooth(at, 15, self.grit);
        let friction = (0.006 + 0.012 * p.brightness + 0.035 * (1.0 - attack))
            / (1.0 + 4.0 * p.damping * PATH as f32);
        let drive = attack * attack * (3.0 - 2.0 * attack);
        drive * (pressure * tone + scrape * friction)
    }
}
