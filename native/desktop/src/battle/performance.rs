use super::{Job, Mode, Orchestration, Section, Signal, BLOCK, DEPTH, RATE};
use anyhow::{ensure, Result};
use beaver_music::battle::{Battle, TAIL};
use std::sync::mpsc::Receiver;

#[cfg(test)]
#[path = "performance_tests.rs"]
mod tests;

#[derive(Clone, Debug, PartialEq)]
pub(super) struct Take {
    pub frames: usize,
    inputs: Vec<(usize, Signal)>,
}

impl Take {
    // Gameplay probes, not a score: all positions are external changes of
    // pressure. The same renderer runs with no input until the final cue.
    pub fn scenario(mode: Mode) -> Self {
        use Signal::*;
        let (seconds, events): (usize, &[(usize, Signal)]) = match mode {
            Mode::Compare => (35, &[]),
            Mode::Listen => (90, &[]),
            Mode::Live => (300, &[]),
            Mode::Brief => (24, &[(2, Advance), (6, Press), (15, Ease)]),
            Mode::Siege => (
                180,
                &[
                    (5, Advance),
                    (17, Press),
                    (48, Ease),
                    (63, Advance),
                    (79, Press),
                    (134, Ease),
                    (150, Press),
                ],
            ),
            Mode::Sudden => (12, &[(1, Advance), (4, Press)]),
        };
        let frames = seconds * RATE;
        let mut inputs = Vec::with_capacity(513);
        inputs.extend(events.iter().map(|&(s, e)| (s * RATE, e)));
        if mode != Mode::Live {
            inputs.push((frames - TAIL, Resolve));
        }
        Self { frames, inputs }
    }

    fn through(mut self, played: usize) -> Self {
        self.frames = played;
        self.inputs.retain(|(at, _)| *at < played);
        self
    }
}

#[derive(Clone, Copy)]
struct Stamp {
    frame: usize,
    section: Section,
    changes: usize,
}

impl Stamp {
    // At most the in-flight queue. Stop must confirm returned headers before
    // reset: headers handed back by reset itself are not played blocks.
    fn drain(
        &mut self,
        rendered: usize,
        stamps: &[Self; DEPTH],
        mut returned: impl FnMut(usize) -> Result<bool>,
    ) -> Result<()> {
        while self.frame < rendered {
            let slot = (self.frame / BLOCK) % DEPTH;
            if !returned(slot)? {
                break;
            }
            *self = stamps[slot];
        }
        Ok(())
    }
}

struct Performance {
    music: Battle,
    track: Take,
    live: Option<Receiver<Signal>>,
    frame: usize,
    cursor: usize,
}

impl Performance {
    fn new(
        track: Take,
        live: Option<Receiver<Signal>>,
        cues: bool,
        orchestration: Orchestration,
    ) -> Self {
        Self {
            music: Battle::with_orchestration(cues, orchestration),
            track,
            live,
            frame: 0,
            cursor: 0,
        }
    }

    fn render(&mut self, out: &mut [[f32; 2]; BLOCK]) -> Result<Stamp> {
        if let Some(rx) = &self.live {
            let input = if self.frame + TAIL == self.track.frames {
                Some(Signal::Resolve)
            } else {
                rx.try_recv().ok()
            };
            if let Some(signal) = input {
                ensure!(
                    self.cursor < 512 || signal == Signal::Resolve,
                    "自由演奏输入超过 512 次"
                );
                self.track.inputs.push((self.frame, signal));
                if signal == Signal::Resolve {
                    self.track.frames = self.frame + TAIL;
                    self.live = None;
                }
            }
        }
        if let Some(&(at, signal)) = self.track.inputs.get(self.cursor) {
            if at == self.frame {
                self.music.signal(signal);
                self.cursor += 1;
            }
        }
        self.music.render(out);
        ensure!(!self.music.exhausted(), "演奏超过声部上限");
        self.frame += BLOCK;
        Ok(Stamp {
            frame: self.frame,
            section: self.music.section(),
            changes: self.cursor,
        })
    }
}

#[cfg(windows)]
pub(super) fn play(
    job: &Job,
    track: Take,
    live: Option<Receiver<Signal>>,
    cues: bool,
    orchestration: Orchestration,
) -> Result<Take> {
    use super::device::Device;
    use std::{
        sync::atomic::Ordering,
        time::{Duration, Instant},
    };
    let mut device = Device::open()?;
    let recording = live.is_some();
    let mut p = Performance::new(track, live, cues, orchestration);
    let mut pcm = [[0.; 2]; BLOCK];
    let mut played = Stamp {
        frame: 0,
        section: Section::Call,
        changes: 0,
    };
    let mut stamps = [played; DEPTH];
    let mut running = false;
    let mut last = Instant::now();
    loop {
        if running {
            if !job.cancel.load(Ordering::Acquire) {
                device.wait()?;
            }
            let before = played.frame;
            let result = played.drain(p.frame, &stamps, |slot| device.returned(slot));
            if played.frame != before {
                last = Instant::now();
                let mut report = job.report.lock().unwrap_or_else(|e| e.into_inner());
                report.status.played = played.frame;
                report.status.section = played.section;
                report.status.changes = played.changes;
                report.status.total = p.track.frames;
            }
            result?;
            if job.cancel.load(Ordering::Acquire) || played.frame == p.track.frames {
                break;
            }
            ensure!(
                last.elapsed() < Duration::from_secs(3),
                "试听设备长时间未归还音频块"
            );
            ensure!(
                played.frame < p.frame,
                "原生队列欠载，已停止（第 {} 帧）",
                played.frame
            );
        }
        while p.frame < p.track.frames && p.frame - played.frame < BLOCK * DEPTH {
            if job.cancel.load(Ordering::Acquire) {
                break;
            }
            let slot = (p.frame / BLOCK) % DEPTH;
            stamps[slot] = p.render(&mut pcm)?;
            device.queue(slot, &pcm)?;
        }
        if !running {
            if job.cancel.load(Ordering::Acquire) {
                break;
            }
            device.resume()?;
            last = Instant::now();
            running = true;
            job.report
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .status
                .ready = true;
        }
    }
    device.close()?;
    // Manual stop keeps only the whole blocks actually returned by WinMM.
    // The unheard queue and its controls cannot appear during a replay.
    if recording {
        return Ok(p.track.through(played.frame));
    }
    Ok(p.track)
}

#[cfg(not(windows))]
pub(super) fn play(
    _: &Job,
    _: Take,
    _: Option<Receiver<Signal>>,
    _: bool,
    _: Orchestration,
) -> Result<Take> {
    super::unsupported()
}
