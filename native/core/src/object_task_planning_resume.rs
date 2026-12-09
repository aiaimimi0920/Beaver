//! Explicitly restart an interrupted planning round, preserving the owner's decisions.
use crate::{
    object_task_planning::{brief, SessionRequest, Status, Transition, MAX_ROUNDS},
    object_task_planning_store as repository,
    object_task_planning_types::Head,
    object_task_storage as storage,
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Result};

pub fn resume(runtime: &ProjectRuntime, input: &SessionRequest) -> Result<Transition> {
    repository::transact(runtime, &input.project_id, |db| {
        let value = serde_json::to_value(input)?;
        if let Some(session) =
            repository::repeat(db, &input.project_id, &input.request_id, "resume", &value)?
        {
            return Ok(Transition {
                session,
                launch: false,
            });
        }

        let mut record = repository::read(db, &input.project_id, &input.session_id)?;
        let session = &mut record.session;
        let head = storage::read::<Head>(db, repository::HEAD_KIND, &session.input.draft_id)?;
        ensure!(
            head.is_some_and(|head| {
                head.project_id == input.project_id && head.session_id == session.id
            }),
            "OBJECT_PLANNING_STALE_SESSION"
        );
        ensure!(
            session.revision == input.expected_revision,
            "OBJECT_PLANNING_REVISION_CONFLICT"
        );
        ensure!(
            session.status == Status::Interrupted
                && session.questions.is_empty()
                && session.proposal.is_none()
                && session.adopted_draft.is_none(),
            "OBJECT_PLANNING_NOT_INTERRUPTED"
        );
        ensure!(session.round < MAX_ROUNDS, "OBJECT_PLANNING_ROUND_LIMIT");
        repository::scope(db, &session.input)?;
        brief::owner_text(&session.input, &session.decisions)?;

        // There is no connection to the historical Codex thread. Preserve the
        // frozen inputs and decision evidence, and launch from a fresh identity.
        session.status = Status::Running;
        session.round += 1;
        session.round_id = uuid::Uuid::new_v4().to_string();
        session.thread_id = None;
        session.turn_id = None;
        session.error = None;
        session.conflict = None;
        repository::save(db, &mut record)?;
        repository::receipt(db, &record.session, &input.request_id, "resume", value)?;
        Ok(Transition {
            session: record.session,
            launch: true,
        })
    })
}

#[cfg(test)]
#[path = "object_task_planning_resume_tests.rs"]
mod tests;
