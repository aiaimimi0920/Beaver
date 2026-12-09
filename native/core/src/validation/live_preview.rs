//! Ephemeral viewer ownership; no task or acceptance state is mutated.
use super::{
    live_preview_worker, operations, repository,
    service::{State, ToolContext},
    settings,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread::JoinHandle,
    time::Instant,
};

#[derive(Clone, Debug, Default, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Camera {
    pub yaw: f64,
    pub pitch: f64,
    pub pan_x: f64,
    pub pan_y: f64,
    pub zoom: f64,
}
impl Camera {
    fn validate(&self) -> Result<()> {
        ensure!(
            [self.yaw, self.pitch, self.pan_x, self.pan_y, self.zoom]
                .iter()
                .all(|v| v.is_finite()),
            "PREVIEW_CAMERA_INVALID"
        );
        ensure!(
            self.yaw.abs() <= 360.0
                && self.pitch.abs() <= 85.0
                && self.pan_x.abs() <= 10.0
                && self.pan_y.abs() <= 10.0
                && self.zoom.abs() <= 4.0,
            "PREVIEW_CAMERA_OUT_OF_RANGE"
        );
        Ok(())
    }
}
pub(super) struct View {
    pub touched: Instant,
    pub revision: u64,
    pub frozen: bool,
    pub camera: Camera,
    pub width: u32,
    pub height: u32,
    pub status: String,
    pub error: Option<String>,
    pub frame: Value,
    pub pick_request: Value,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum WorkerEnd {
    Settled,
    ProcessExitUnconfirmed,
}

impl WorkerEnd {
    fn from_result(result: &Result<()>) -> Self {
        if result.as_ref().is_err_and(crate::process::exit_unconfirmed) {
            Self::ProcessExitUnconfirmed
        } else {
            Self::Settled
        }
    }
}

struct Session {
    id: String,
    project: String,
    run: String,
    request: String,
    snapshot: String,
    stop: Arc<AtomicBool>,
    view: Arc<Mutex<View>>,
    worker: Option<JoinHandle<WorkerEnd>>,
    close_error: Option<String>,
    close_confirmed: bool,
}

impl Session {
    fn confirm_finished(&mut self) -> Result<bool> {
        if let Some(error) = &self.close_error {
            anyhow::bail!("{error}");
        }
        if self
            .worker
            .as_ref()
            .is_some_and(|worker| !worker.is_finished())
        {
            return Ok(false);
        }
        self.join_worker()?;
        Ok(true)
    }

    fn join_worker(&mut self) -> Result<()> {
        if let Some(worker) = self.worker.take() {
            match worker.join() {
                Ok(WorkerEnd::Settled) => {}
                Ok(WorkerEnd::ProcessExitUnconfirmed) => {
                    self.close_error = Some("PREVIEW_PROCESS_EXIT_UNCONFIRMED".into());
                }
                Err(_) => self.close_error = Some("PREVIEW_WORKER_FAILED".into()),
            }
        }
        if let Some(error) = &self.close_error {
            anyhow::bail!("{error}");
        }
        Ok(())
    }
}
#[derive(Default)]
pub(super) struct Sessions(Mutex<Option<Session>>);

impl Sessions {
    pub(super) fn with_closed<T>(
        &self,
        project: &str,
        work: impl FnOnce() -> Result<T>,
    ) -> Result<T> {
        let slot = self
            .0
            .lock()
            .map_err(|_| anyhow::anyhow!("Preview lock unavailable"))?;
        if let Some(session) = slot.as_ref().filter(|session| session.project == project) {
            if let Some(error) = &session.close_error {
                anyhow::bail!("{error}");
            }
            ensure!(
                session.close_confirmed,
                "Close the project preview before upgrading dependencies"
            );
        }
        // Keep the slot locked until the operation completes, so a fresh open
        // cannot start another preview in the middle of it.
        work()
    }

    pub fn call(&self, state: &State, method: &str, input: &Value) -> Result<Value> {
        let project = operations::string(input, "projectId")?;
        if method == "validation.preview.close" {
            return self.close(project, operations::string(input, "sessionId")?);
        }
        if matches!(
            method,
            "validation.preview.capture" | "validation.preview.saved"
        ) {
            if let Some(result) = super::preview_frames::call(state, method, input, None)? {
                return Ok(result);
            }
        }
        let mut slot = self
            .0
            .lock()
            .map_err(|_| anyhow::anyhow!("Preview lock unavailable"))?;
        if method == "validation.preview.open" {
            let run_id = operations::string(input, "runId")?;
            let request = operations::string(input, "requestId")?;
            ensure!(!request.is_empty(), "PREVIEW_REQUEST_REQUIRED");
            if let Some(session) = slot.as_mut() {
                if session.project == project && session.run == run_id && session.request == request
                {
                    return response(session, true, None);
                }
                ensure!(session.confirm_finished()?, "PREVIEW_SESSION_LIMIT");
            }
            let storage = (state.storage)(project)?;
            ensure!(!storage.draining, "PROJECT_UNAVAILABLE");
            let permit = storage
                .work_gate
                .acquire()?
                .context("PROJECT_UNAVAILABLE")?;
            let (run, context) = {
                let store = storage
                    .store
                    .lock()
                    .map_err(|_| anyhow::anyhow!("Store unavailable"))?;
                let run = operations::owned_run(&store, input)?;
                ensure!(
                    run.kind == "objectPreview" && run.status == "completed",
                    "PREVIEW_REQUIRES_COMPLETED_CAPTURE"
                );
                ensure!(
                    !super::gltf_preview::is_model_run(&run),
                    "PREVIEW_STATIC_MODEL_ONLY: glTF 仅提供静态预览"
                );
                super::evidence::validate_capture(&storage.files, &run)?;
                let context = ToolContext {
                    engine: super::blender_preview::engine(&run),
                    project: repository::project(&store, project)?,
                    settings: settings::read(&store, project)?,
                };
                (run, context)
            };
            drop(permit);
            let tools = (state.resolve)(&context)?;
            let config = &run
                .flow
                .as_ref()
                .context("PREVIEW_FLOW_MISSING")?
                .definition
                .config;
            let stop = Arc::new(AtomicBool::new(false));
            let view = Arc::new(Mutex::new(View {
                touched: Instant::now(),
                revision: 0,
                frozen: false,
                camera: Camera::default(),
                width: config.width,
                height: config.height,
                status: "starting".into(),
                error: None,
                frame: Value::Null,
                pick_request: Value::Null,
            }));
            let id = repository::id();
            let session_id = id.clone();
            let worker_view = view.clone();
            let worker_stop = stop.clone();
            let snapshot = run.snapshot_id.clone();
            let worker = std::thread::Builder::new()
                .name("scene-preview".into())
                .spawn(move || {
                    let result = live_preview_worker::execute(
                        &storage.files,
                        &tools.engine,
                        &run,
                        &session_id,
                        &worker_stop,
                        &worker_view,
                    );
                    let end = WorkerEnd::from_result(&result);
                    if let Ok(mut view) = worker_view.lock() {
                        view.status = "closed".into();
                        if let Err(error) = result {
                            if end == WorkerEnd::ProcessExitUnconfirmed
                                || !worker_stop.load(Ordering::SeqCst)
                            {
                                view.error = Some(error.to_string());
                            }
                        }
                    }
                    end
                })?;
            *slot = Some(Session {
                id,
                project: project.into(),
                run: run_id.into(),
                request: request.into(),
                snapshot,
                stop,
                view,
                worker: Some(worker),
                close_error: None,
                close_confirmed: false,
            });
            return response(slot.as_ref().unwrap(), true, None);
        }
        let id = operations::string(input, "sessionId")?;
        let session = slot.as_ref().context("PREVIEW_SESSION_NOT_FOUND")?;
        ensure!(
            session.id == id && session.project == project,
            "PREVIEW_SESSION_MISMATCH"
        );
        match method {
            "validation.preview.pick" => {
                ensure!(
                    !session.stop.load(Ordering::SeqCst),
                    "PREVIEW_SESSION_CLOSED"
                );
                let mut view = session
                    .view
                    .lock()
                    .map_err(|_| anyhow::anyhow!("Preview view unavailable"))?;
                super::live_preview_pick::request(&mut view, input)
            }
            "validation.preview.capture" => {
                ensure!(input["runId"] == session.run, "PREVIEW_SESSION_MISMATCH");
                let view = session
                    .view
                    .lock()
                    .map_err(|_| anyhow::anyhow!("Preview view unavailable"))?;
                ensure!(
                    view.status == "ready" && !session.stop.load(Ordering::SeqCst),
                    "PREVIEW_SESSION_NOT_READY"
                );
                ensure!(
                    view.frame["revision"] == view.revision,
                    "PREVIEW_VIEW_PENDING"
                );
                ensure!(
                    input["revision"] == view.revision,
                    "PREVIEW_REVISION_CONFLICT"
                );
                let frame = view.frame.clone();
                drop(view);
                super::preview_frames::call(state, method, input, Some(frame))?
                    .context("PREVIEW_SAVE_FAILED")
            }
            "validation.preview.read" => {
                let known = KnownFrame::from_input(input)?;
                response(session, true, known.as_ref())
            }
            "validation.preview.view" => {
                let revision = input["revision"]
                    .as_u64()
                    .context("PREVIEW_REVISION_REQUIRED")?;
                let camera: Camera = serde_json::from_value(input["camera"].clone())?;
                let frozen = match input.get("frozen") {
                    Some(value) => value.as_bool().context("PREVIEW_FREEZE_INVALID")?,
                    None => false,
                };
                camera.validate()?;
                let width = input["width"]
                    .as_u64()
                    .context("PREVIEW_RESOLUTION_REQUIRED")?;
                let height = input["height"]
                    .as_u64()
                    .context("PREVIEW_RESOLUTION_REQUIRED")?;
                let mut view = session
                    .view
                    .lock()
                    .map_err(|_| anyhow::anyhow!("Preview view unavailable"))?;
                ensure!(
                    matches!((width, height), (960, 540) | (1280, 720) | (1920, 1080))
                        || (width == u64::from(view.width) && height == u64::from(view.height)),
                    "PREVIEW_RESOLUTION_INVALID"
                );
                ensure!(
                    view.status != "closed" && !session.stop.load(Ordering::SeqCst),
                    "PREVIEW_SESSION_CLOSED"
                );
                ensure!(
                    revision > view.revision
                        || (revision == view.revision
                            && camera == view.camera
                            && frozen == view.frozen
                            && width == u64::from(view.width)
                            && height == u64::from(view.height)),
                    "PREVIEW_REVISION_CONFLICT"
                );
                if revision != view.revision {
                    view.pick_request = Value::Null;
                }
                view.revision = revision;
                view.frozen = frozen;
                view.camera = camera;
                view.width = width as u32;
                view.height = height as u32;
                Ok(json!({"revision":revision}))
            }
            _ => anyhow::bail!("Unknown preview operation"),
        }
    }
    fn close(&self, project: &str, id: &str) -> Result<Value> {
        let mut slot = self
            .0
            .lock()
            .map_err(|_| anyhow::anyhow!("Preview lock unavailable"))?;
        let closed = match slot.as_mut().filter(|session| session.id == id) {
            Some(session) => {
                ensure!(session.project == project, "PREVIEW_SESSION_MISMATCH");
                session.stop.store(true, Ordering::SeqCst);
                let closed = session.confirm_finished()?;
                session.close_confirmed |= closed;
                closed
            }
            // An old retry cannot stop the replacement session.
            None => true,
        };
        Ok(json!({"closed":closed,"projectId":project,"sessionId":id}))
    }
    pub fn shutdown(&self) -> Result<()> {
        let mut slot = self
            .0
            .lock()
            .map_err(|_| anyhow::anyhow!("Preview lock unavailable"))?;
        if let Some(mut session) = slot.take() {
            session.stop.store(true, Ordering::SeqCst);
            session.join_worker()?;
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "live_preview_close_tests.rs"]
mod close_tests;
#[cfg(test)]
#[path = "live_preview_response_tests.rs"]
mod response_tests;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct KnownFrame {
    revision: u64,
    sequence: u64,
    sha256: String,
}

impl KnownFrame {
    fn from_input(input: &Value) -> Result<Option<Self>> {
        let Some(raw) = input.get("knownFrame") else {
            return Ok(None);
        };
        let known = Self::deserialize(raw).context("PREVIEW_FRAME_CURSOR_INVALID")?;
        ensure!(
            known.sequence > 0
                && known.sha256.len() == 64
                && known
                    .sha256
                    .bytes()
                    .all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f')),
            "PREVIEW_FRAME_CURSOR_INVALID"
        );
        Ok(Some(known))
    }

    fn matches(&self, session_id: &str, frame: &Value) -> bool {
        frame["sessionId"] == session_id
            && frame["sequence"].as_u64() == Some(self.sequence)
            && frame["revision"].as_u64() == Some(self.revision)
            && frame["sha256"].as_str() == Some(self.sha256.as_str())
            && frame["dataUrl"].is_string()
    }
}

fn response(session: &Session, touch: bool, known: Option<&KnownFrame>) -> Result<Value> {
    let mut view = session
        .view
        .lock()
        .map_err(|_| anyhow::anyhow!("Preview view unavailable"))?;
    if touch {
        view.touched = Instant::now();
    }
    // Pick receipts may change while a frozen image keeps its identity. Omit
    // only the already-received PNG, not the frame metadata or session state.
    if view.status == "ready"
        && !session.stop.load(Ordering::SeqCst)
        && known.is_some_and(|cursor| cursor.matches(&session.id, &view.frame))
    {
        let frame: serde_json::Map<_, _> = view
            .frame
            .as_object()
            .context("PREVIEW_FRAME_INVALID")?
            .iter()
            .filter(|(key, _)| *key != "dataUrl")
            .map(|(key, value)| (key.clone(), value.clone()))
            .collect();
        return Ok(json!({
            "sessionId":session.id, "projectId":session.project, "runId":session.run,
            "snapshotId":session.snapshot, "status":view.status, "error":view.error,
            "frame":frame, "frameImageUnchanged":true,
        }));
    }
    Ok(
        json!({"sessionId":session.id,"projectId":session.project,"runId":session.run,
        "snapshotId":session.snapshot,"status":view.status,"error":view.error,"frame":view.frame}),
    )
}
