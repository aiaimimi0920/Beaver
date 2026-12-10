//! The sole acceptance transaction for object, stages, queue and command history.
use super::{Published, State, Stored};
use crate::{
    object_catalog::{self, ObjectRecord, ObjectVersion},
    object_command_receipt::{Command, MAX_REVISION},
    object_task_queue::{QueueEntry, QUEUE_KIND},
    object_task_storage::{self as store, RUN_KIND, STATE_KIND, TASK_KIND},
    object_task_types::{RunRecord, TaskRecord},
    object_version_acceptance::AcceptanceRequest,
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use rusqlite::Connection;

fn increment(value: u64) -> Result<u64> {
    value
        .checked_add(1)
        .filter(|value| *value <= MAX_REVISION)
        .context("OBJECT_PUBLICATION_REVISION_EXHAUSTED")
}

pub(super) fn acceptance(saved: &Stored) -> AcceptanceRequest {
    let request = &saved.operation.request;
    AcceptanceRequest {
        project_id: request.project_id.clone(),
        request_id: request.request_id.clone(),
        object_id: saved.source.records.object.id.clone(),
        version_id: saved.operation.version_id.clone(),
        expected_revision: saved.source.records.object.revision,
    }
}

pub(super) fn command(runtime: &ProjectRuntime, saved: &Stored) -> Result<Command> {
    let request = acceptance(saved);
    Command::new(
        runtime,
        &request.project_id,
        &request.request_id,
        "accept",
        &request,
    )
}

pub(super) fn object(saved: &Stored) -> Result<ObjectRecord> {
    let mut object = saved.source.records.object.clone();
    object.revision = increment(object.revision)?;
    object.files = saved.operation.preview.files.clone();
    object.versions.push(ObjectVersion {
        version_id: saved.operation.version_id.clone(),
        manifest: serde_json::to_value(&saved.manifest)?,
    });
    Ok(object)
}

pub(super) fn records(saved: &Stored) -> Result<(TaskRecord, TaskRecord, RunRecord, QueueEntry)> {
    let source = &saved.source.records;
    let fine = super::super::super::resume::advance::accepted(
        source
            .attempt
            .as_ref()
            .context("OBJECT_ATTEMPT_NOT_FOUND")?,
    )?;
    ensure!(
        fine.revision <= MAX_REVISION,
        "OBJECT_PUBLICATION_REVISION_EXHAUSTED"
    );
    let mut medium = source.medium.clone();
    let mut run = source.run.clone();
    let mut queue = source.queue.clone();
    medium.status = "accepted".into();
    medium.revision = increment(medium.revision)?;
    run.status = "accepted".into();
    run.revision = increment(run.revision)?;
    queue.state = "accepted".into();
    queue.owner = None;
    queue.claim_token = None;
    Ok((fine, medium, run, queue))
}

pub(super) fn validate_headroom(db: &Connection, saved: &Stored) -> Result<()> {
    object(saved)?;
    records(saved)?;
    let plan = store::plan_state(db, &saved.operation.request.project_id)?;
    ensure!(
        plan.project_id == saved.operation.request.project_id,
        "OBJECT_TASK_PROJECT_MISMATCH"
    );
    let mut revision = increment(plan.revision)?;
    for _ in saved
        .operation
        .preview
        .feedback
        .iter()
        .filter(|f| f.later.is_some())
    {
        revision = increment(revision)?;
    }
    Ok(())
}

// Borrow the full receipt for its final write, with a temporary terminal
// header. Restore the pending header before commit, including on unwind.
struct FinalTransition<'a> {
    saved: &'a mut Stored,
    previous: Option<(State, Option<String>, Option<Published>)>,
}

impl<'a> FinalTransition<'a> {
    fn stage(saved: &'a mut Stored, result: Published) -> Self {
        let operation = &mut saved.operation;
        let previous = Some((
            std::mem::replace(&mut operation.state, State::Published),
            operation.error.take(),
            operation.result.replace(result),
        ));
        Self { saved, previous }
    }
}

impl Drop for FinalTransition<'_> {
    fn drop(&mut self) {
        if let Some((state, error, result)) = self.previous.take() {
            let operation = &mut self.saved.operation;
            operation.state = state;
            operation.error = error;
            operation.result = result;
        }
    }
}

pub(super) fn commit(
    runtime: &ProjectRuntime,
    saved: &mut Stored,
    preflight: impl FnOnce(&Connection, &Stored) -> Result<()>,
) -> Result<()> {
    let result = super::transact(runtime, |db| {
        preflight(db, saved)?;
        write_acceptance(runtime, db, saved)
    })?;
    saved.operation.state = State::Published;
    saved.operation.error = None;
    saved.operation.result = Some(result);
    Ok(())
}

fn write_acceptance(
    runtime: &ProjectRuntime,
    db: &Connection,
    saved: &mut Stored,
) -> Result<Published> {
    let command = command(runtime, saved)?;
    ensure!(command.replay(db)?.is_none(), "OBJECT_REQUEST_CONFLICT");
    let object = object(saved)?;
    let (fine, medium, run, queue) = records(saved)?;
    let mut plan = store::plan_state(db, &object.project_id)?;
    plan.revision = increment(plan.revision)?;
    object_catalog::validate_write(db, &object)?;
    let version = object.versions.last().context("OBJECT_VERSION_NOT_FOUND")?;
    store::insert(
        db,
        "object_version",
        &version.version_id,
        &(&object.id, version),
    )?;
    object_catalog::update_projection(db, &object)?;
    store::replace(db, TASK_KIND, &fine.id, &fine)?;
    store::replace(db, TASK_KIND, &medium.id, &medium)?;
    store::replace(db, RUN_KIND, &run.id, &run)?;
    store::replace(db, QUEUE_KIND, &queue.id, &queue)?;
    store::replace(db, STATE_KIND, &plan.project_id, &plan)?;
    command.save(db, object.clone(), Some(version.version_id.clone()))?;
    super::deferred::commit(db, &saved.operation)?;
    plan = store::plan_state(db, &object.project_id)?;
    let result = Published {
        version_id: version.version_id.clone(),
        object_revision: object.revision,
        task_revision: medium.revision,
        run_revision: run.revision,
        plan_revision: plan.revision,
    };
    let transition = FinalTransition::stage(saved, result.clone());
    super::storage::save(db, transition.saved)?;
    Ok(result)
}
