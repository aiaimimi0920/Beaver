//! Reserve scheduler capacity before scanning; receipt delivery never owns the worker.
use super::{Active, Message, Scheduler};
use crate::{
    object_attempt_view::WriterIdentity,
    object_run_recovery::resume,
    project_runtime::ProjectRuntime,
    scheduler_runtime::TaskRuntime,
    scheduler_work::{object_key, Finished},
};
use std::{
    collections::HashMap,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};
use tokio::{
    sync::{mpsc, oneshot},
    task::JoinSet,
};

type Reply = oneshot::Sender<Result<resume::Operation, String>>;
pub(super) struct Request(pub ProjectRuntime, pub resume::Request, pub Reply);

impl Request {
    pub(super) fn reject(self, error: impl Into<String>) {
        let _ = self.2.send(Err(error.into()));
    }
}

impl Scheduler {
    pub async fn resume_object_recovery(
        &self,
        runtime: ProjectRuntime,
        request: resume::Request,
    ) -> Result<resume::Operation, String> {
        let (reply, receiver) = oneshot::channel();
        if self
            .sender
            .send(Message::Resume(Request(
                runtime.clone(),
                request.clone(),
                reply,
            )))
            .is_err()
        {
            return resume::replay(&runtime, &request)
                .map_err(|error| error.to_string())?
                .ok_or_else(|| "OBJECT_RECOVERY_SCHEDULER_STOPPED".into());
        }
        receiver
            .await
            .map_err(|_| "OBJECT_RECOVERY_CONTROL_UNAVAILABLE".to_string())?
    }
}

pub(super) struct Context<'a> {
    pub active: &'a mut HashMap<String, Active>,
    pub jobs: &'a mut JoinSet<(String, Finished)>,
    pub factory: &'a crate::object_attempt_launch::Factory,
    pub changed: &'a Arc<dyn Fn() + Send + Sync>,
}

pub(super) fn precheck(
    Request(project, request, reply): Request,
    active: &HashMap<String, Active>,
    closing: bool,
    enabled: bool,
) -> Option<Request> {
    match resume::replay(&project, &request) {
        Ok(Some(operation)) => {
            let _ = reply.send(Ok(operation));
            return None;
        }
        Err(error) => {
            let _ = reply.send(Err(error.to_string()));
            return None;
        }
        Ok(None) => {}
    }
    let unavailable = if closing {
        Some("OBJECT_RECOVERY_SCHEDULER_STOPPED")
    } else if !enabled {
        Some("OBJECT_ATTEMPT_EXECUTOR_UNAVAILABLE")
    } else if active.contains_key(&object_key(&request.project_id, &request.target.task_id)) {
        Some("OBJECT_RECOVERY_WRITER_ACTIVE")
    } else {
        None
    };
    let command = Request(project, request, reply);
    if let Some(error) = unavailable {
        command.reject(error);
        None
    } else {
        Some(command)
    }
}

pub(super) struct Selected {
    command: Request,
    runtime: TaskRuntime,
    writer: WriterIdentity,
}

impl Selected {
    pub(super) fn reject(self, error: impl Into<String>) {
        self.command.reject(error);
    }
}

pub(super) fn select(command: Request, visible: &[TaskRuntime]) -> Option<Selected> {
    let Request(project, request, _) = &command;
    let store = project.store();
    let Some(runtime) = visible.iter().find(|runtime| {
        !runtime.draining
            && runtime
                .project
                .as_ref()
                .is_some_and(|candidate| candidate.project_id() == project.project_id())
            && Arc::ptr_eq(&runtime.store, &store)
    }) else {
        command.reject("OBJECT_RECOVERY_PROJECT_UNAVAILABLE");
        return None;
    };
    let preparation = store
        .lock()
        .map_err(|_| "OBJECT_STORE_UNAVAILABLE".to_string())
        .and_then(|store| {
            crate::object_run_preparation::read_record(
                &store.connection,
                project.project_id(),
                &request.target.run_id,
            )
            .map_err(|error| error.to_string())
            .and_then(|record| record.ok_or_else(|| "OBJECT_RUN_PREPARATION_MISSING".into()))
        });
    match preparation {
        Ok(preparation) => Some(Selected {
            command,
            runtime: runtime.clone(),
            writer: WriterIdentity::from(&preparation),
        }),
        Err(error) => {
            command.reject(error);
            None
        }
    }
}

pub(super) fn start(selected: Selected, context: Context<'_>) {
    let Selected {
        command: Request(project, request, reply),
        runtime: selected,
        writer,
    } = selected;
    // Keep dispatch, query and interrupt ownership scoped to the same project.
    let id = object_key(&request.project_id, &request.target.task_id);
    let (controls, input) = mpsc::channel(16);
    let cancelled = Arc::new(AtomicBool::new(false));
    context.active.insert(
        id.clone(),
        Active {
            runtime: selected.clone(),
            object: Some(writer),
            worker: None,
            controls,
            cancelled: cancelled.clone(),
            waiters: vec![],
        },
    );
    let work_id = id.clone();
    let factory = context.factory.clone();
    let changed = context.changed.clone();
    let worker = context.jobs.spawn(async move {
        let scan_project = project.clone();
        let stop = cancelled.clone();
        let result = tokio::task::spawn_blocking(move || {
            let _permit = selected
                .work_gate
                .acquire()
                .map_err(|error| error.to_string())?
                .ok_or_else(|| "OBJECT_RECOVERY_PROJECT_UNAVAILABLE".to_string())?;
            resume::execute(&scan_project, &request, &stop).map_err(|error| error.to_string())
        })
        .await;
        let (operation, lease) = match result {
            Ok(Ok(value)) => value,
            Ok(Err(error)) => {
                let _ = reply.send(Err(error));
                return (work_id, Finished::Object(Ok(())));
            }
            Err(error) => {
                let _ = reply.send(Err(error.to_string()));
                return (
                    work_id,
                    Finished::Object(Err("OBJECT_RECOVERY_WORKER_FAILED".into())),
                );
            }
        };
        changed();
        let _ = reply.send(Ok(operation));
        let result = if let Some(lease) = lease {
            crate::object_attempt_worker::execute_lease(project, lease, factory, cancelled, input)
                .await
        } else {
            Ok(())
        };
        (work_id, Finished::Object(result))
    });
    context.active.get_mut(&id).unwrap().worker = Some(worker.id());
}
