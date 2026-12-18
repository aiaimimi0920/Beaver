use super::Session;
use crate::{
    quality::{Analysis, Pass},
    RATE,
};
use anyhow::{ensure, Result};
use serde::Serialize;

#[derive(Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct TakeReport {
    pub rate: usize,
    pub revision: String,
    pub events: usize,
    pub beats: usize,
    pub bars: usize,
    pub changes: usize,
    pub unplayed: Vec<String>,
    pub replay: Pass,
    pub mix: Option<crate::MixLevels>,
    pub warnings: Vec<String>,
}

impl Session {
    pub fn inspect_take(raw: &str, cancelled: impl Fn() -> bool) -> Result<TakeReport> {
        let mut session = Self::replay(raw)?;
        let mut analysis = Analysis::new("实演");
        let mut buffer = [[0.0; 2]; 1024];
        let (mut bars, mut beats, mut changes) = (0, 0, 0);
        let mut state = None;
        while session.frame() < session.take.frames {
            ensure!(!cancelled(), "演奏记录质检已取消");
            let start = session.frame();
            // At 180 BPM the shortest bar is 64000 frames, far larger than a block.
            let mut boundary = None;
            let count = session.render(&mut buffer, |beat| {
                beats += 1;
                if beat.beat == 0 {
                    boundary = Some((beat.frame - start) as usize);
                    bars += 1;
                    if state.is_some_and(|s| s != beat.state) {
                        changes += 1;
                    }
                    state = Some(beat.state);
                }
            });
            let block = &buffer[..count]; // exclude zero padding at the end of replay
            if let Some(at) = boundary {
                analysis.consume(&block[..at])?;
                analysis.begin_bar();
                analysis.consume(&block[at..])?;
            } else {
                analysis.consume(block)?;
            }
        }
        let mut warnings = Vec::new();
        let replay = analysis.finish(None, &mut warnings);
        let unplayed = session.player.unplayed_cues();
        for name in &unplayed {
            warnings.push(format!("事件 {name}：记录结束时尚未到计划起音帧"));
        }
        if warnings.len() > 128 {
            let hidden = warnings.len() - 127;
            warnings.truncate(127);
            warnings.push(format!("另有 {hidden} 条提示未列出"));
        }
        Ok(TakeReport {
            mix: session.mix_levels(),
            rate: RATE,
            revision: session.take.revision,
            events: session.take.events.len(),
            beats,
            bars,
            changes,
            unplayed,
            replay,
            warnings,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Action, State};

    #[test]
    fn exact_end_pending_attack_and_actual_state_changes() -> Result<()> {
        let mut live = Session::live(include_str!("../../../resources/music/rain.bmus"))?;
        let mut output = vec![[0.0; 2]; 106667];
        live.render(&mut output[..1], |_| {});
        let first = live.snapshot()?;
        let tiny = Session::inspect_take(&first, || false)?;
        assert_eq!(tiny.replay.frames, 1);
        assert_eq!(tiny.replay.lufs, None);
        assert!(tiny.warnings.is_empty());
        assert!(Session::inspect_take(&first, || true).is_err());
        live.input(Action::State(State::Tension)).unwrap();
        assert_eq!(live.input(Action::Trigger("arrival".into())), Some(106666));
        live.render(&mut output[1..106666], |_| {});
        let prefix = Session::inspect_take(&live.snapshot()?, || false)?;
        assert_eq!(prefix.unplayed, ["arrival"]);
        assert_eq!((prefix.bars, prefix.beats, prefix.changes), (1, 4, 0));
        live.render(&mut output[106666..], |_| {});
        let report = Session::inspect_take(&live.snapshot()?, || false)?;
        assert_eq!((report.bars, report.beats, report.changes), (2, 5, 1));
        assert!(report.unplayed.is_empty());
        assert_eq!(report.replay.frames, output.len() as u64);
        let rms = (output.iter().map(|s| f64::from(s[0]).powi(2)).sum::<f64>()
            / output.len() as f64)
            .sqrt();
        assert!((rms - report.replay.left.rms).abs() < 1e-12);
        Ok(())
    }
}
