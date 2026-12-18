//! Rehearse both complete arrangements and a live transition under the production clock.
pub use crate::meter::Signal;
use crate::{Song, State, RATE};
use anyhow::{ensure, Result};
use serde::Serialize;

#[path = "cue_quality.rs"]
mod cues;
pub use cues::CueReport;
#[path = "binding_quality.rs"]
mod bindings;
pub use bindings::BindingReport;
#[path = "pass_meter.rs"]
mod pass_meter;
pub(crate) use pass_meter::Analysis;

#[derive(Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct Report {
    pub rate: usize,
    pub bars: usize,
    pub bpm: u16,
    pub explore: Pass,
    pub tension: Pass,
    pub live: Pass,
    pub cues: Vec<CueReport>,
    pub bindings: Vec<BindingReport>,
    pub mix: Option<crate::MixLevels>,
    pub warnings: Vec<String>,
}

#[derive(Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct Pass {
    pub frames: u64,
    pub left: Signal,
    pub right: Signal,
    pub lufs: Option<f64>,
    pub boundary_delta: f64,
    pub boundary_bar: usize,
    pub loop_delta: Option<f64>,
    pub quiet_ms: u64,
}

impl Song {
    pub fn inspect(&self, cancelled: impl Fn() -> bool) -> Result<Report> {
        let mut warnings = Vec::new();
        let mut pass = |name, mode, live| self.measure(name, mode, live, &cancelled, &mut warnings);
        let (explore, _) = pass("探索", State::Explore, false)?;
        let (tension, _) = pass("紧张", State::Tension, false)?;
        let (live, mix) = pass("切换", State::Explore, true)?;
        Ok(Report {
            rate: RATE,
            bars: self.bar_count(),
            bpm: self.bpm(),
            explore,
            tension,
            live,
            mix,
            cues: cues::inspect(self, &cancelled, &mut warnings)?,
            bindings: bindings::inspect(self, &cancelled, &mut warnings)?,
            warnings,
        })
    }

    fn measure(
        &self,
        label: &str,
        mode: State,
        live: bool,
        cancelled: &impl Fn() -> bool,
        warnings: &mut Vec<String>,
    ) -> Result<(Pass, Option<crate::MixLevels>)> {
        let mut player = self.player(0, mode);
        let mut analysis = Analysis::new(label);
        let mut buffer = [[0.0; 2]; 1024];
        let bars = if live { 3 } else { self.bar_count() };
        for index in 0..bars {
            let length = self.bar_frames(index as u32);
            let mut offset = 0;
            analysis.begin_bar();
            let expected = if live && index == 1 {
                State::Tension
            } else {
                mode
            };
            // In the live rehearsal trigger 100 ms before each change, so the
            // release crosses the seam and the old chord has to be retained.
            let cue_at = if live && index < 2 {
                length - RATE / 10
            } else {
                length
            };
            while offset < length {
                ensure!(!cancelled(), "乐谱质检已取消");
                if offset == cue_at {
                    player.request(if index == 0 {
                        State::Tension
                    } else {
                        State::Explore
                    });
                    ensure!(player.pickup(), "拾取事件被拒绝");
                }
                let end = if offset < cue_at { cue_at } else { length };
                let count = buffer.len().min(end - offset);
                player.render(&mut buffer[..count]);
                if offset == 0 {
                    ensure!(
                        player.position().2 == expected,
                        "{label}第 {} 小节状态不符",
                        index + 1
                    );
                }
                analysis.consume(&buffer[..count])?;
                offset += count;
            }
        }
        let next = (!live).then(|| {
            player.render(&mut buffer[..1]);
            buffer[0]
        });
        Ok((analysis.finish(next, warnings), player.mix_levels()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn check_follows_the_real_clock_and_honors_cancellation() -> Result<()> {
        let raw = r#"{"format":"beaver.music/1","bpm":137,"tonic":48,"scale":"major","lead":"glass","bars":[{"root":1,"melody":[],"drums":"k...h...s...h..."}]}"#;
        let song = Song::compile(raw)?;
        assert!(song.inspect(|| true).is_err());
        let report = song.inspect(|| false)?;
        assert_eq!(report.explore.frames, (240 * RATE / 137) as u64);
        assert_eq!(report.live.frames, (720 * RATE / 137) as u64);
        assert_eq!(report.tension.loop_delta, Some(0.0));
        assert!(report.live.loop_delta.is_none());
        assert!(report.tension.lufs > report.explore.lufs);
        assert!(report.warnings.is_empty(), "{report:?}");
        Ok(())
    }

    #[test]
    fn warnings_locate_the_channel_and_bar() {
        let mut analysis = Analysis::new("紧张");
        for _ in 0..4 {
            analysis.begin_bar();
            analysis.consume(&[[0.01, 0.01], [-0.01, -0.01]]).unwrap();
        }
        analysis.begin_bar();
        analysis.consume(&[[1.0, 0.0]; 4800]).unwrap();
        let mut messages = vec![];
        analysis.finish(None, &mut messages);
        assert!(messages[0].contains("第 5 小节左声道：达到满幅"));
        assert!(messages[1].contains("右声道：接近静音"));
    }
}
