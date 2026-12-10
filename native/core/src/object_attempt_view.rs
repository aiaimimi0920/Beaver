//! Compact, project-local execution identity for queries and user controls.
use crate::{
    object_attempt::{Attempt, State, KIND},
    object_framework::{Identity, VERSION},
    object_run_preparation::Preparation,
    object_task_queue::claim,
    object_task_storage::{self as storage, TASK_KIND},
    object_task_types::{valid_id, Granularity, TaskRecord},
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};

// Keep the portable schema unchanged. Do not fetch a different run's payload
// unless the row is too damaged to assign to a run safely.
pub(crate) const RUN_HISTORY_ROWS: &str =
    "SELECT id,value FROM entities WHERE kind=?1 AND CASE
       WHEN typeof(value) <> 'text' OR NOT json_valid(value) THEN 1
       WHEN json_type(value,'$.preparation.run.id') IS NOT 'text' THEN 1
       WHEN json_extract(value,'$.preparation.run.id') IS NOT json_extract(value,'$.preparation.medium.runId')
         OR json_extract(value,'$.preparation.run.id') IS NOT json_extract(value,'$.fine.runId')
         OR json_extract(value,'$.preparation.run.id') IS NOT json_extract(value,'$.fine.identity.runId') THEN 1
       ELSE json_extract(value,'$.preparation.run.id') = ?2
     END ORDER BY rowid DESC";

/// A registered scheduler writer needs its claim identity, not the frozen
/// baseline, task definition or workspace. It does not confer execution rights.
#[derive(Clone)]
pub(crate) struct WriterIdentity {
    pub(crate) project_id: String,
    pub(crate) task_id: String,
    pub(crate) run_id: String,
    pub(crate) object_id: String,
    pub(crate) owner: String,
    pub(crate) claim_token: String,
    pub(crate) generation: u64,
}

impl From<&Preparation> for WriterIdentity {
    fn from(record: &Preparation) -> Self {
        Self {
            project_id: record.project_id.clone(),
            task_id: record.medium.id.clone(),
            run_id: record.run.id.clone(),
            object_id: record.run.object_id.clone(),
            owner: record.owner.clone(),
            claim_token: record.claim_token.clone(),
            generation: record.generation,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Target {
    pub task_id: String,
    pub fine_task_id: String,
    pub object_id: String,
    pub run_id: String,
    pub attempt_id: String,
    pub owner: String,
    pub claim_token: String,
    pub generation: u64,
    // Explicit null identifies an unbound target; omission must not do so.
    #[serde(deserialize_with = "Option::<String>::deserialize")]
    pub thread_id: Option<String>,
    #[serde(deserialize_with = "Option::<String>::deserialize")]
    pub turn_id: Option<String>,
}

impl Target {
    pub(crate) fn from_record(record: &Attempt) -> Self {
        let prepared = &record.preparation;
        Self {
            task_id: prepared.medium.id.clone(),
            fine_task_id: record.fine.id.clone(),
            object_id: prepared.run.object_id.clone(),
            run_id: prepared.run.id.clone(),
            attempt_id: record.id.clone(),
            owner: prepared.owner.clone(),
            claim_token: prepared.claim_token.clone(),
            generation: prepared.generation,
            thread_id: record.thread_id.clone(),
            turn_id: record.turn_id.clone(),
        }
    }

    pub(crate) fn matches_writer(&self, project: &str, writer: &WriterIdentity) -> bool {
        writer.project_id == project
            && writer.task_id == self.task_id
            && writer.run_id == self.run_id
            && writer.object_id == self.object_id
            && writer.owner == self.owner
            && writer.claim_token == self.claim_token
            && writer.generation == self.generation
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct View {
    pub project_id: String,
    pub target: Target,
    pub task_revision: u64,
    pub state: State,
    pub output_captured: bool,
    pub error: Option<String>,
}

pub(crate) fn read(connection: &Connection, project: &str, id: &str) -> Result<Attempt> {
    let record: Attempt =
        storage::read(connection, KIND, id)?.context("OBJECT_ATTEMPT_NOT_FOUND")?;
    validate_identity(&record, project, id)?;
    Ok(record)
}

fn validate_identity(record: &Attempt, project: &str, id: &str) -> Result<()> {
    let prepared = &record.preparation;
    let fine = &record.fine;
    ensure!(
        record.id == id
            && record.schema_version == 1
            && prepared.schema_version == 1
            && prepared.project_id == project
            && prepared.medium.project_id == project
            && prepared.run.project_id == project
            && fine.project_id == project
            && prepared.medium.granularity == Granularity::Medium
            && prepared.medium.run_id.as_deref() == Some(prepared.run.id.as_str())
            && prepared.run.medium_task_id == prepared.medium.id
            && prepared.medium.object_id.as_deref() == Some(prepared.run.object_id.as_str())
            && fine.granularity == Granularity::Fine
            && fine.run_id.as_deref() == Some(prepared.run.id.as_str())
            && fine.parent_task_id.as_deref() == Some(prepared.medium.id.as_str())
            && fine.object_id == prepared.medium.object_id
            && matches!(&fine.identity, Identity::Fine { schema_version, object_id, medium_task_id, run_id, stage_id }
                if *schema_version == VERSION && object_id == &prepared.run.object_id
                    && medium_task_id == &prepared.medium.id && run_id == &prepared.run.id
                    && fine.stage_id.as_deref() == Some(stage_id.as_str())),
        "OBJECT_ATTEMPT_IDENTITY_MISMATCH"
    );
    Ok(())
}

pub(crate) fn view(connection: &Connection, record: &Attempt) -> Result<View> {
    if let Some(view) = crate::object_run_recovery::resume::retained_attempt(connection, record)? {
        return Ok(view);
    }
    current_or_published_view(connection, record)
}

fn current_or_published_view(connection: &Connection, record: &Attempt) -> Result<View> {
    if let Some(view) =
        crate::object_run_recovery::candidate::publication::retained_attempt(connection, record)?
    {
        return Ok(view);
    }
    let prepared = &record.preparation;
    let (_, medium, run) = claim::owned_claim(
        connection,
        &prepared.project_id,
        &prepared.medium.id,
        &prepared.owner,
        &prepared.claim_token,
        prepared.generation,
    )?;
    let fine: TaskRecord = storage::read(connection, TASK_KIND, &record.fine.id)?
        .context("OBJECT_ATTEMPT_IDENTITY_MISMATCH")?;
    ensure!(
        run.id == prepared.run.id
            && fine.id == record.fine.id
            && fine.project_id == prepared.project_id
            && fine.identity == record.fine.identity
            && fine.run_id == record.fine.run_id
            && fine.object_id == record.fine.object_id
            && fine.parent_task_id == record.fine.parent_task_id
            && fine.status == medium.status,
        "OBJECT_ATTEMPT_IDENTITY_MISMATCH"
    );
    let status = match record.state {
        State::Running => "running",
        State::AwaitingGate => "awaitingAcceptance",
        State::Failed | State::Interrupted => "failed",
    };
    ensure!(medium.status == status, "OBJECT_ATTEMPT_STATE_MISMATCH");
    Ok(View {
        project_id: prepared.project_id.clone(),
        target: Target::from_record(record),
        task_revision: medium.revision,
        state: record.state.clone(),
        output_captured: record.output.is_some(),
        error: record.error.clone(),
    })
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Definition {
    pub title: String,
    pub prompt: String,
    pub acceptance: String,
    pub revision: u64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Checkpoints {
    pub input: crate::files::Snapshot,
    pub output: Option<crate::files::Snapshot>,
}

pub fn list(runtime: &ProjectRuntime, run_id: &str) -> Result<Vec<View>> {
    Ok(list_with_details(runtime, run_id)?
        .into_iter()
        .map(|(view, _, _)| view)
        .collect())
}

pub(crate) fn list_with_details(
    runtime: &ProjectRuntime,
    run_id: &str,
) -> Result<Vec<(View, Definition, Checkpoints)>> {
    ensure!(valid_id(run_id), "INVALID_OBJECT_RUN_ID");
    let handle = runtime.store();
    let store = handle
        .lock()
        .map_err(|_| anyhow::anyhow!("object attempt store lock poisoned"))?;
    let connection = &store.connection;
    let mut statement = connection.prepare_cached(RUN_HISTORY_ROWS)?;
    let rows = statement.query_map(params![KIND, run_id], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
    })?;
    rows.map(|row| {
        let (id, payload) = row?;
        let record: Attempt = serde_json::from_str(&payload)?;
        validate_identity(&record, runtime.project_id(), &id)?;
        ensure!(
            record.preparation.run.id == run_id,
            "OBJECT_ATTEMPT_RUN_SCOPE_MISMATCH"
        );
        let view = history_view(connection, &record)?;
        // Move the frozen payload; do not copy checkpoint maps or read the live fine.
        let definition = Definition {
            title: record.fine.title,
            prompt: record.fine.prompt,
            acceptance: record.fine.acceptance,
            revision: record.fine.revision,
        };
        let checkpoints = Checkpoints {
            input: record.input,
            output: record.output,
        };
        Ok((view, definition, checkpoints))
    })
    .collect()
}

fn history_view(connection: &Connection, record: &Attempt) -> Result<View> {
    if let Some(view) = crate::object_run_recovery::resume::retained_attempt(connection, record)? {
        return Ok(view);
    }
    if let Some(view) =
        crate::object_run_recovery::disposition::retained_attempt(connection, record)?
    {
        return Ok(view);
    }
    current_or_published_view(connection, record)
}
