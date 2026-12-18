//! Streaming analysis, never called in the audio path. No frame history or FFT dumps.
use crate::RATE;
use serde::Serialize;

#[derive(Default)]
struct Filter(f64, f64);

impl Filter {
    fn apply(&mut self, input: f64, b: [f64; 3], a: [f64; 2]) -> f64 {
        let out = input * b[0] + self.0;
        self.0 = input * b[1] - out * a[0] + self.1;
        self.1 = input * b[2] - out * a[1];
        out
    }
}

#[derive(Default)]
struct KWeight {
    shelf: Filter,
    highpass: Filter,
}

impl KWeight {
    // ITU-R BS.1770-5 Annex 1, Tables 1 and 2, at exactly 48 kHz.
    fn apply(&mut self, x: f64) -> f64 {
        let y = self.shelf.apply(
            x,
            [1.53512485958697, -2.69169618940638, 1.19839281085285],
            [-1.69065929318241, 0.73248077421585],
        );
        self.highpass
            .apply(y, [1.0, -2.0, 1.0], [-1.99004745483398, 0.99007225036621])
    }
}

#[derive(Default)]
pub(super) struct Loudness {
    filters: [KWeight; 2],
    frames: usize,
    quarters: [f64; 4],
    energies: Vec<f64>,
}

impl Loudness {
    // Sum channel energies, 400 ms windows at 75% overlap. Discard incomplete tails.
    pub fn push(&mut self, left: f64, right: f64) {
        const STEP: usize = RATE / 10;
        let slot = (self.frames / STEP) % 4;
        let a = self.filters[0].apply(left);
        let b = self.filters[1].apply(right);
        self.quarters[slot] += a * a + b * b;
        self.frames += 1;
        if self.frames % STEP == 0 {
            if self.frames >= 4 * STEP {
                self.energies
                    .push(self.quarters.iter().sum::<f64>() / (4 * STEP) as f64);
            }
            self.quarters[(slot + 1) % 4] = 0.0;
        }
    }

    pub fn integrated(&self) -> Option<f64> {
        let mean_above = |threshold: f64| {
            let mut count = 0;
            let mut sum = 0.0;
            for &energy in &self.energies {
                if energy > threshold {
                    sum += energy;
                    count += 1;
                }
            }
            (count > 0).then(|| sum / count as f64)
        };
        let absolute = 10.0_f64.powf((-70.0 + 0.691) / 10.0);
        let relative = mean_above(absolute)? * 0.1;
        Some(-0.691 + 10.0 * mean_above(absolute.max(relative))?.log10())
    }
}

#[derive(Default)]
pub(super) struct Channel {
    frames: usize,
    sum: f64,
    energy: f64,
    peak: f64,
    low: f64,
    body: f64,
    bands: [f64; 3],
    clipped: usize,
}

#[derive(Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct Signal {
    pub peak: f64,
    pub rms: f64,
    pub dc: f64,
    pub clipped: usize,
    pub band_rms: [f64; 3],
}

impl Channel {
    pub fn push(&mut self, x: f64) {
        self.frames += 1;
        self.sum += x;
        self.energy += x * x;
        self.peak = self.peak.max(x.abs());
        self.clipped += usize::from(x.abs() >= 1.0);
        // Approximate low/body/air with complementary one-pole splits at
        // 200/4000 Hz: alpha = 1-exp(-2*pi*frequency/48000). Not brick-wall bands.
        self.low += 0.0258402153 * (x - self.low);
        self.body += 0.407615152 * (x - self.body);
        for (sum, v) in self
            .bands
            .iter_mut()
            .zip([self.low, self.body - self.low, x - self.body])
        {
            *sum += v * v;
        }
    }

    pub fn signal(&self) -> Signal {
        let n = self.frames as f64;
        Signal {
            peak: self.peak,
            rms: (self.energy / n).sqrt(),
            dc: self.sum / n,
            clipped: self.clipped,
            band_rms: self.bands.map(|v| (v / n).sqrt()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reference_tone_and_absolute_gate() {
        let mut silence = Loudness::default();
        let mut stereo = Loudness::default();
        let mut mono = Loudness::default();
        let mut channel = Channel::default();
        for i in 0..RATE * 2 {
            let sample = (std::f64::consts::TAU * i as f64 / 48.0).sin() * 0.1;
            silence.push(sample * 0.0001, 0.0);
            stereo.push(sample, sample);
            mono.push(sample, 0.0);
            channel.push(sample);
        }
        assert_eq!(silence.integrated(), None);
        let level = stereo.integrated().unwrap();
        assert!((level + 20.0).abs() < 0.1);
        assert!((level - mono.integrated().unwrap() - 3.0103).abs() < 0.001);
        let signal = channel.signal();
        assert!((signal.rms - 0.1 / 2.0_f64.sqrt()).abs() < 1e-8);
        assert!(signal.dc.abs() < 1e-9);
        let [low, mid, high] = signal.band_rms;
        assert!(mid > low && mid > high);
    }
}
