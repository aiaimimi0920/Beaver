//! Same streaming meter for a score rehearsal and an exact, possibly partial take.
use super::Pass;
use crate::{
    meter::{Channel, Loudness},
    RATE,
};
use anyhow::{ensure, Result};

#[derive(Default)]
struct Window {
    sum: [f64; 2],
    square: [f64; 2],
    peak: [f64; 2],
    frames: usize,
}

impl Window {
    fn push(&mut self, pair: [f64; 2]) {
        self.frames += 1;
        for (i, sample) in pair.into_iter().enumerate() {
            self.sum[i] += sample;
            self.square[i] += sample * sample;
            self.peak[i] = self.peak[i].max(sample.abs());
        }
    }

    fn issues(&self, label: &str, bar: usize, out: &mut Vec<String>) {
        for (i, side) in ["左", "右"].iter().enumerate() {
            let n = self.frames as f64;
            let reason = if self.peak[i] >= 1.0 {
                "达到满幅，检查叠加增益"
            } else if self.peak[i] > 0.95 {
                "峰值余量偏小"
            } else if self.frames < RATE / 10 {
                // A short final fragment is not enough to judge DC or silence.
                continue;
            } else if (self.sum[i] / n).abs() > 0.01 {
                "直流偏置较大"
            } else if (self.square[i] / n).sqrt() < 0.001 {
                "接近静音，确认是否有意休止"
            } else {
                continue;
            };
            out.push(format!("{label}第 {bar} 小节{side}声道：{reason}"));
        }
    }
}

#[derive(Default)]
pub(crate) struct Analysis<'a> {
    label: &'a str,
    channels: [Channel; 2],
    loudness: Loudness,
    window: Window,
    warnings: Vec<String>,
    bar: usize,
    frames: u64,
    quiet: u64,
    longest: u64,
    previous: [f32; 2],
    boundary_delta: f64,
    boundary_bar: usize,
}

impl<'a> Analysis<'a> {
    pub fn new(label: &'a str) -> Self {
        Self {
            label,
            boundary_bar: 1,
            ..Self::default()
        }
    }

    pub fn begin_bar(&mut self) {
        if self.bar > 0 {
            self.window.issues(self.label, self.bar, &mut self.warnings);
        }
        self.window = Window::default();
        self.bar += 1;
    }

    fn boundary(&mut self, frame: [f32; 2], bar: usize) -> f64 {
        let [l, r] = self.previous;
        let jump = f64::from((l - frame[0]).abs().max((r - frame[1]).abs()));
        if jump > self.boundary_delta {
            self.boundary_delta = jump;
            self.boundary_bar = bar;
        }
        jump
    }

    pub fn consume(&mut self, samples: &[[f32; 2]]) -> Result<()> {
        if self.window.frames == 0 && self.frames > 0 && !samples.is_empty() {
            self.boundary(samples[0], self.bar);
        }
        for &sample in samples {
            let [l, r] = sample.map(f64::from);
            ensure!(
                l.is_finite() && r.is_finite(),
                "{}第 {} 小节第 {} 帧出现非有限信号",
                self.label,
                self.bar,
                self.window.frames
            );
            self.channels[0].push(l);
            self.channels[1].push(r);
            self.loudness.push(l, r);
            self.window.push([l, r]);
            self.quiet = if l.abs().max(r.abs()) < 0.0001 {
                self.quiet + 1
            } else {
                0
            };
            self.longest = self.longest.max(self.quiet);
            self.previous = sample;
        }
        self.frames += samples.len() as u64;
        Ok(())
    }

    pub fn finish(mut self, next: Option<[f32; 2]>, warnings: &mut Vec<String>) -> Pass {
        self.window.issues(self.label, self.bar, &mut self.warnings);
        warnings.append(&mut self.warnings);
        let loop_delta = next.map(|sample| self.boundary(sample, 1));
        if self.boundary_delta > 0.04 {
            warnings.push(format!(
                "{}进入第 {} 小节时帧间跳变较大，请试听接缝",
                self.label, self.boundary_bar
            ));
        }
        Pass {
            frames: self.frames,
            left: self.channels[0].signal(),
            right: self.channels[1].signal(),
            lufs: self.loudness.integrated(),
            boundary_delta: self.boundary_delta,
            boundary_bar: self.boundary_bar,
            loop_delta,
            quiet_ms: self.longest * 1000 / RATE as u64,
        }
    }
}
