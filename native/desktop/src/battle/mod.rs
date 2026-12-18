//! Private main-window transport, with one active device owner. Only
//! controls and progress cross IPC; a replay never depends on UI timing.
use anyhow::{ensure, Context, Result};
use beaver_music::{
    battle::{Orchestration, Section, Signal},
    RATE,
};
use serde::{Deserialize, Serialize};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    mpsc::{sync_channel, SyncSender},
    Arc, Mutex,
};

#[cfg(windows)]
mod device;
mod performance;
use performance::Take;
#[cfg(test)]
mod tests;

const BLOCK: usize = RATE / 40;
const DEPTH: usize = 10;

#[derive(Clone, Copy, Deserialize, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Mode {
    Compare,
    Listen,
    Live,
    Brief,
    Siege,
    Sudden,
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub(crate) enum Request {
    Start {
        mode: Mode,
        cues: bool,
        orchestration: Orchestration,
    },
    Replay {
        id: u32,
        cues: bool,
        orchestration: Orchestration,
    },
    Control {
        id: u32,
        signal: Signal,
    },
    Watch {
        id: u32,
    },
    Stop {
        id: u32,
    },
    Forget {
        id: u32,
    },
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Status {
    id: u32,
    orchestration: Orchestration,
    ready: bool,
    done: bool,
    played: usize,
    total: usize,
    section: Section,
    changes: usize,
    can_replay: bool,
    error: Option<String>,
}

struct Report {
    status: Status,
    take: Option<Take>,
}

enum Source {
    Scenario(Mode),
    Replay(Take),
}

impl Report {
    fn finish(&mut self, result: Result<Take>, source: Source, released: bool) {
        self.take = match result {
            Ok(track) => Some(track),
            Err(error) => {
                self.status.error = Some(format!("{error:#}"));
                // A failed replay never replaces its input with a partial run.
                match source {
                    Source::Replay(track) => Some(track),
                    Source::Scenario(_) => None,
                }
            }
        }
        .filter(|track| !released && track.frames > 0);
        self.status.can_replay = self.take.is_some();
        self.status.done = true;
    }
}

struct Job {
    cancel: AtomicBool,
    released: AtomicBool,
    control: SyncSender<Signal>,
    report: Mutex<Report>,
}

struct Studio {
    next: u32,
    job: Option<Arc<Job>>,
}
static STUDIO: Mutex<Studio> = Mutex::new(Studio { next: 0, job: None });

pub(crate) fn stop() {
    if let Some(job) = &STUDIO.lock().unwrap_or_else(|e| e.into_inner()).job {
        job.cancel.store(true, Ordering::Release);
    }
}

#[tauri::command]
pub(crate) fn beaver_battle(
    window: tauri::WebviewWindow,
    request: Request,
) -> Result<Status, String> {
    if window.label() != "main" {
        return Err("仅主窗口可试听".into());
    }
    if matches!(request, Request::Start { .. } | Request::Replay { .. })
        && (!window.is_visible().map_err(|e| e.to_string())?
            || window.is_minimized().map_err(|e| e.to_string())?)
    {
        return Err("请先显示试听窗口".into());
    }
    STUDIO
        .lock()
        .map_err(|_| "试听控制器不可用")?
        .dispatch(request)
        .map_err(|e| format!("{e:#}"))
}

impl Studio {
    fn dispatch(&mut self, req: Request) -> Result<Status> {
        let id = match req {
            Request::Start {
                mode,
                cues,
                orchestration,
            } => return self.start(Source::Scenario(mode), cues, orchestration),
            Request::Watch { id }
            | Request::Control { id, .. }
            | Request::Replay { id, .. }
            | Request::Stop { id }
            | Request::Forget { id } => id,
        };
        let job = self.job.as_ref().context("试听已结束")?.clone();
        let mut report = job
            .report
            .lock()
            .map_err(|_| anyhow::anyhow!("试听状态不可用"))?;
        ensure!(report.status.id == id, "试听编号已过期");
        match req {
            Request::Replay {
                cues,
                orchestration,
                ..
            } => {
                let take = report.take.clone().context("没有可重听的输入")?;
                drop(report);
                return self.start(Source::Replay(take), cues, orchestration);
            }
            Request::Control { signal, .. } => {
                ensure!(
                    report.status.ready
                        && !report.status.done
                        && !job.cancel.load(Ordering::Acquire),
                    "试听未就绪"
                );
                job.control
                    .try_send(signal)
                    .map_err(|_| anyhow::anyhow!("不是自由演奏、正在收束或输入过密"))?;
            }
            Request::Stop { .. } | Request::Forget { .. } => {
                job.cancel.store(true, Ordering::Release);
                if matches!(req, Request::Forget { .. }) {
                    job.released.store(true, Ordering::Release);
                    report.take = None;
                    report.status.can_replay = false;
                }
            }
            Request::Watch { .. } => {}
            Request::Start { .. } => unreachable!(),
        }
        Ok(report.status.clone())
    }

    fn start(
        &mut self,
        source: Source,
        cues: bool,
        orchestration: Orchestration,
    ) -> Result<Status> {
        if let Some(old) = &self.job {
            ensure!(
                old.report
                    .lock()
                    .map_err(|_| anyhow::anyhow!("试听状态不可用"))?
                    .status
                    .done,
                "请先停止正在播放的音乐"
            );
        }
        let (take, live) = match &source {
            Source::Scenario(mode) => (Take::scenario(*mode), *mode == Mode::Live),
            Source::Replay(take) => (take.clone(), false),
        };
        self.next = self.next.checked_add(1).context("试听编号耗尽")?;
        let status = Status {
            id: self.next,
            orchestration,
            ready: false,
            done: false,
            played: 0,
            total: take.frames,
            section: Section::Call,
            changes: 0,
            can_replay: false,
            error: None,
        };
        let (control, receiver) = sync_channel(8);
        let job = Arc::new(Job {
            cancel: AtomicBool::new(false),
            released: AtomicBool::new(false),
            control,
            report: Mutex::new(Report {
                status: status.clone(),
                take: None,
            }),
        });
        let worker = job.clone();
        let rx = live.then_some(receiver);
        std::thread::Builder::new()
            .name("beaver-battle".into())
            .spawn(move || {
                let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                    performance::play(&worker, take, rx, cues, orchestration)
                }))
                .unwrap_or_else(|_| Err(anyhow::anyhow!("原生试听线程异常结束")));
                let mut r = worker.report.lock().unwrap_or_else(|e| e.into_inner());
                r.finish(result, source, worker.released.load(Ordering::Acquire));
            })
            .context("无法启动试听线程")?;
        self.job = Some(job);
        Ok(status)
    }
}

#[cfg(not(windows))]
fn unsupported() -> Result<Take> {
    anyhow::bail!("此原生播放器仅支持 Windows")
}
