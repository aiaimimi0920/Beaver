//! Compare both endpoints against an untouched player across the next downbeat.
use crate::{bindings::Binding, Dispatch, Player, Song, State, PICKUP_FRAMES, RATE};
use anyhow::{ensure, Context, Result};
use serde::Serialize;

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BindingReport {
    pub signal: String,
    pub state: Option<State>,
    pub section: Option<String>,
    pub score_bar: u32,
    pub cue: Option<String>,
    pub request_frame: u64,
    pub attack_frame: Option<u64>,
    pub boundary_frame: u64,
    pub intensity: Option<[u8; 2]>,
    pub target: Option<crate::Bus>,
    pub delta_peak: [f64; 2],
}

pub(super) fn inspect(
    song: &Song,
    cancelled: &impl Fn() -> bool,
    warnings: &mut Vec<String>,
) -> Result<Vec<BindingReport>> {
    let mut reports = Vec::new();
    if song.bindings().is_empty() {
        return Ok(reports);
    }
    let boundary = song.bar_frames(0);
    let start = boundary - RATE / 10;
    let mut bases = [State::Explore, State::Tension].map(|mode| song.player(0, mode));
    for base in &mut bases {
        let mut scratch = [[0.0; 2]; 1024];
        while base.frame_position() < start as u64 {
            ensure!(!cancelled(), "游戏绑定质检已取消");
            let n = scratch.len().min(start - base.frame_position() as usize);
            base.render(&mut scratch[..n]);
        }
    }
    for rule in song.bindings() {
        // Start in the opposite arrangement so a missing transition cannot pass.
        let base = &bases[usize::from(rule.state == Some(State::Explore))];
        let report = measure(base, rule, boundary as u64, cancelled)?;
        if report.delta_peak.iter().all(|v| *v < 0.0001) {
            warnings.push(format!(
                "绑定 {}：两端输入在测试窗口内均无明显混音变化，请核对当前轨道和段落",
                rule.signal
            ));
        }
        reports.push(report);
    }
    Ok(reports)
}

fn measure(
    base: &Player,
    rule: &Binding,
    boundary: u64,
    cancelled: &impl Fn() -> bool,
) -> Result<BindingReport> {
    let mut reference = base.clone();
    // A gain-only binding is inaudible without a signal on that bus.
    // Send the same immediate cue on both sides, not as a recorded input.
    if matches!(rule.target, Some(crate::Bus::Effects)) && rule.cue.is_none() {
        ensure!(reference.pickup(), "音效组质检拾取被拒绝");
    }
    let mut players = [reference.clone(), reference.clone()];
    let mut destinations = [None; 2];
    let mut at = [0; 2];
    for (i, player) in players.iter_mut().enumerate() {
        at[i] = player
            .dispatch(&Dispatch {
                signal: rule.signal.clone(),
                value: i as f32,
            })
            .context("质检绑定被拒绝")?;
    }
    ensure!(at[0] == at[1], "绑定两端的起音时序不一致");
    let mut clean = [[0.0; 2]; 1024];
    let mut out = [[0.0; 2]; 1024];
    let mut delta_peak = [0.0_f64; 2];
    let end = boundary + PICKUP_FRAMES as u64;
    while reference.frame_position() < end {
        ensure!(!cancelled(), "游戏绑定质检已取消");
        let frame = reference.frame_position();
        let stop = if frame < boundary { boundary } else { end };
        let n = out.len().min((stop - frame) as usize);
        reference.render(&mut clean[..n]);
        for (i, player) in players.iter_mut().enumerate() {
            player.render_events(&mut out[..n], |beat| {
                if beat.frame == boundary && beat.bar == 1 && beat.beat == 0 {
                    destinations[i] = Some(beat.score_bar);
                }
            });
            let expected = if frame < boundary {
                base.position().2
            } else {
                rule.state.unwrap_or(base.position().2)
            };
            ensure!(
                player.position().2 == expected,
                "绑定 {} 第 {frame} 帧状态不符",
                rule.signal
            );
            for (x, y) in out[..n]
                .as_flattened()
                .iter()
                .zip(clean[..n].as_flattened())
            {
                let delta = (f64::from(*x) - f64::from(*y)).abs();
                ensure!(
                    delta.is_finite(),
                    "绑定 {} 第 {frame} 帧附近信号无效",
                    rule.signal
                );
                delta_peak[i] = delta_peak[i].max(delta);
            }
        }
    }
    let measured = players
        .each_ref()
        .map(|p| (p.current_level(rule.target) * 100.0).round() as u8);
    let score_bar = destinations[0].context("绑定缺少第 2 小节节拍")?;
    ensure!(
        destinations[1] == Some(score_bar)
            && rule.destination.is_none_or(|bar| bar == score_bar)
            && rule
                .section
                .as_deref()
                .is_none_or(|name| base.section(score_bar) == Some(name)),
        "绑定 {} 的目标乐段不符",
        rule.signal
    );
    if let Some(range) = rule.range {
        ensure!(measured == range, "绑定 {} 强度未到达目标", rule.signal);
    }
    Ok(BindingReport {
        signal: rule.signal.clone(),
        state: rule.state,
        section: rule.section.clone(),
        score_bar,
        cue: rule.cue.clone(),
        request_frame: base.frame_position(),
        attack_frame: rule.cue.as_ref().map(|_| at[0]),
        boundary_frame: boundary,
        intensity: rule.range.map(|_| measured),
        target: rule.target,
        delta_peak,
    })
}
