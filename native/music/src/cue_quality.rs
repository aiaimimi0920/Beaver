//! Difference between two complete, identically clocked mixes, not a solo voice.
use crate::{Grid, Player, Song, State, PICKUP_FRAMES, RATE};
use anyhow::{ensure, Context, Result};
use serde::Serialize;

const ATTACK_WINDOW: u64 = RATE as u64 / 10;

#[derive(Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct CueReport {
    pub event: String,
    pub grid: Grid,
    pub request_frame: u64,
    pub attack_frame: u64,
    pub response_frame: Option<u64>,
    pub delta_rms: f64,
    pub backing_rms: f64,
    pub delta_peak: f64,
    pub effects_peak: Option<f32>,
    pub effects_response_frame: Option<u64>,
    pub effects_rms: Option<f64>,
}

struct Probe {
    player: Player,
    report: CueReport,
}

impl Probe {
    fn new(base: &Player, name: &str, grid: Grid) -> Result<Self> {
        let mut player = base.clone();
        let request_frame = base.frame_position();
        let attack_frame = player.trigger(name).context("质检事件被拒绝")?;
        Ok(Self {
            player,
            report: CueReport {
                event: name.into(),
                grid,
                request_frame,
                attack_frame,
                response_frame: None,
                delta_rms: 0.0,
                backing_rms: 0.0,
                delta_peak: 0.0,
                effects_peak: None,
                effects_response_frame: None,
                effects_rms: None,
            },
        })
    }

    fn compare(&mut self, start: u64, base: &[[f32; 2]]) -> Result<()> {
        let r = &mut self.report;
        let end = r.attack_frame + PICKUP_FRAMES as u64;
        if start >= end {
            return Ok(());
        }
        let mut mix = [[0.0; 2]; 1024];
        let count = base.len().min((end - start) as usize);
        self.player.render(&mut mix[..count]);
        for (i, (backing, output)) in base.iter().zip(&mix[..count]).enumerate() {
            let frame = start + i as u64;
            for side in 0..2 {
                let x = f64::from(backing[side]);
                let change = (f64::from(output[side]) - x).abs();
                ensure!(change.is_finite(), "事件 {} 第 {frame} 帧信号无效", r.event);
                if frame < r.attack_frame {
                    ensure!(change == 0.0, "事件 {} 在计划帧前发声", r.event);
                    continue;
                }
                if change >= 0.0001 && r.response_frame.is_none() {
                    r.response_frame = Some(frame);
                }
                r.delta_peak = r.delta_peak.max(change);
                if frame - r.attack_frame < ATTACK_WINDOW {
                    r.delta_rms += change * change;
                    r.backing_rms += x * x;
                }
            }
        }
        Ok(())
    }

    // Measure the authored effects lane before the limiter. The backing can
    // change on the first frame of a slow attack solely because of ducking.
    fn isolate(&mut self, song: &Song, cancelled: &impl Fn() -> bool) -> Result<()> {
        let r = &mut self.report;
        let Some(mix) = self.player.mix_levels() else {
            return Ok(());
        };
        let (bank, grid) = song.effect(&r.event).context("缺少质检事件")?;
        let (_, chord) = song.onset(grid, 0, r.request_frame as usize);
        let mut energy = 0.0;
        let mut peak = 0.0_f32;
        let mut scratch = [[0.0; 2]; 1024];
        for offset in (0..PICKUP_FRAMES).step_by(scratch.len()) {
            ensure!(!cancelled(), "音效质检已取消");
            let count = scratch.len().min(PICKUP_FRAMES - offset);
            let block = &mut scratch[..count];
            block.fill([0.0; 2]);
            song.mix_cue(bank, chord, offset, block);
            for (i, pair) in block.iter().enumerate() {
                let at = (offset + i) as u64;
                for sample in pair {
                    let value = f64::from(*sample);
                    ensure!(value.is_finite(), "事件 {} 的音效组信号无效", r.event);
                    peak = peak.max(sample.abs());
                    if value.abs() >= 0.0001 && r.effects_response_frame.is_none() {
                        r.effects_response_frame = Some(r.attack_frame + at);
                    }
                    if at < ATTACK_WINDOW {
                        energy += value * value;
                    }
                }
            }
        }
        ensure!(mix.effects == peak, "事件 {} 独奏与实演峰值不一致", r.event);
        r.effects_peak = Some(peak);
        r.effects_rms = Some((energy / (2.0 * ATTACK_WINDOW as f64)).sqrt());
        Ok(())
    }

    fn finish(mut self, warnings: &mut Vec<String>) -> CueReport {
        let r = &mut self.report;
        let samples = 2.0 * ATTACK_WINDOW as f64;
        r.delta_rms = (r.delta_rms / samples).sqrt();
        r.backing_rms = (r.backing_rms / samples).sqrt();
        if r.effects_peak.is_some() && r.effects_response_frame.is_none() {
            warnings.push(format!(
                "事件 {}：音效组信号接近静音，检查推子和音色；混音变化可能来自伴奏闪避",
                r.event
            ));
        } else if r.effects_rms.is_some_and(|rms| rms * 16.0 < r.backing_rms) {
            warnings.push(format!(
                "事件 {}：头 100 ms 音效组偏弱，混音差包含配乐避让，请复听起音",
                r.event
            ));
        } else if r.response_frame.is_none() {
            warnings.push(format!(
                "事件 {}：600 ms 内未检测到明显信号变化，检查音量与音色",
                r.event
            ));
        } else if r.delta_rms * 16.0 < r.backing_rms {
            warnings.push(format!(
                "事件 {}：起音后 100 ms 内混音变化比伴奏低逾 24 dB，请复听是否被掩盖",
                r.event
            ));
        }
        self.report
    }
}

pub(super) fn inspect(
    song: &Song,
    cancelled: &impl Fn() -> bool,
    warnings: &mut Vec<String>,
) -> Result<Vec<CueReport>> {
    let mut base = song.player(0, State::Tension);
    // Halfway between beats 3 and 4: now, next beat and next bar all differ.
    let request = song.bar_frames(0) * 5 / 8;
    let mut block = [[0.0; 2]; 1024];
    let mut left = request;
    while left > 0 {
        ensure!(!cancelled(), "乐谱质检已取消");
        let count = left.min(block.len());
        base.render(&mut block[..count]);
        left -= count;
    }
    let mut probes = vec![Probe::new(&base, "pickup", Grid::Now)?];
    if let Some(program) = &song.performance {
        for effect in &program.cues {
            probes.push(Probe::new(&base, &effect.name, effect.grid)?);
        }
    }
    let last = probes.iter().map(|p| p.report.attack_frame).max().unwrap() + PICKUP_FRAMES as u64;
    while base.frame_position() < last {
        ensure!(!cancelled(), "乐谱质检已取消");
        let start = base.frame_position();
        let count = block.len().min((last - start) as usize);
        base.render(&mut block[..count]);
        for p in &mut probes {
            p.compare(start, &block[..count])?;
        }
    }
    probes
        .into_iter()
        .map(|mut p| {
            p.isolate(song, cancelled)?;
            Ok(p.finish(warnings))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    #[test]
    fn ducking_does_not_disguise_a_weak_slow_attack() -> Result<()> {
        let mut score: Value =
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?;
        score["performance"]["mixer"] =
            json!({"music":100,"ambience":90,"effects":100,"duck":100,"recover":200});
        score["performance"]["cues"][0]["level"] = json!(2);
        score["studio"]["instruments"][0]["attack"] = json!(400);
        let mut warnings = Vec::new();
        let rows = inspect(
            &Song::compile(&score.to_string())?,
            &|| false,
            &mut warnings,
        )?;
        let step = &rows[1];
        assert!(step.response_frame.unwrap() < step.effects_response_frame.unwrap());
        assert!(step.delta_rms * 16.0 > step.backing_rms);
        assert!(step.effects_rms.unwrap() * 16.0 < step.backing_rms);
        assert!(warnings
            .iter()
            .any(|w| w.contains("step") && w.contains("偏弱")));
        Ok(())
    }

    #[test]
    fn rehearsal_measures_the_live_mix_with_quantization_and_warns_on_quiet_attacks() -> Result<()>
    {
        let mut score: Value =
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?;
        score["performance"]["cues"][0]["level"] = json!(1);
        let song = Song::compile(&score.to_string())?;
        let mut warnings = Vec::new();
        let rows = inspect(&song, &|| false, &mut warnings)?;
        assert_eq!(
            rows.iter().map(|row| row.attack_frame).collect::<Vec<_>>(),
            [66666, 66666, 80000, 106666]
        );
        assert!(warnings.iter().any(|s| s.contains("step")));
        let mut reference = vec![[0.0; 2]; 135466];
        song.player(0, State::Tension).render(&mut reference);
        let mut actual = reference.clone();
        let mut live = song.player(0, State::Tension);
        live.render(&mut actual[..66666]);
        live.trigger("arrival").unwrap();
        live.render(&mut actual[66666..]);
        let delta = actual.iter().zip(&reference).map(|(a, b)| {
            (f64::from(a[0]) - f64::from(b[0]))
                .abs()
                .max((f64::from(a[1]) - f64::from(b[1])).abs())
        });
        assert_eq!(
            delta.clone().position(|v| v >= 0.0001),
            rows[3].response_frame.map(|n| n as usize)
        );
        assert_eq!(delta.fold(0.0, f64::max), rows[3].delta_peak);
        assert!(inspect(&song, &|| true, &mut warnings).is_err());
        Ok(())
    }
}
