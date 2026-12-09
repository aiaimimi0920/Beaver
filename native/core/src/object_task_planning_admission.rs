//! A draining project can only replay already-durable planning commands.
use crate::{
    object_task_planning::{
        self as planning, AnswerRequest, Session, SessionRequest, StartRequest, Transition,
    },
    object_task_planning_store as repository,
    project_runtime::ProjectRuntime,
};
use anyhow::{Context, Result};

pub enum RegisteredRound<'a> {
    Start(&'a StartRequest),
    Answer(&'a AnswerRequest),
    Resume(&'a SessionRequest),
}

impl RegisteredRound<'_> {
    pub(super) fn begin(self, runtime: &ProjectRuntime) -> Result<Transition> {
        match self {
            Self::Start(input) => planning::start(runtime, input),
            Self::Answer(input) => planning::answer(runtime, input),
            Self::Resume(input) => planning::resume(runtime, input),
        }
    }

    pub(super) fn replay(self, runtime: &ProjectRuntime) -> Result<Session> {
        let (project, id, operation, value) = match self {
            Self::Start(input) => {
                planning::validate_start(input)?;
                (
                    &input.project_id,
                    &input.request_id,
                    "start",
                    serde_json::to_value(input)?,
                )
            }
            Self::Answer(input) => (
                &input.project_id,
                &input.request_id,
                "answer",
                serde_json::to_value(input)?,
            ),
            Self::Resume(input) => (
                &input.project_id,
                &input.request_id,
                "resume",
                serde_json::to_value(input)?,
            ),
        };
        repository::transact(runtime, project, |db| {
            repository::repeat(db, project, id, operation, &value)?.context("PROJECT_UNAVAILABLE")
        })
    }
}
