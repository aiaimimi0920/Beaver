//! Durable callbacks accept only the currently owned round, never a late model response.
use crate::{
    object_task_planning::{brief, Decision, RoundKey, Status},
    object_task_planning_store as repository,
    object_task_types::{AssumptionSource, Granularity, PlanAssumption, PlanProposal},
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Result};
use serde_json::{json, Value};
use std::collections::BTreeMap;

#[path = "object_task_planning_context_wire.rs"]
mod wire;

#[path = "object_task_planning_brief_wire.rs"]
mod brief_wire;

#[path = "object_task_planning_stage_order.rs"]
mod stage_order;

pub enum Questions {
    Answered(AnsweredQuestions),
    Waiting,
}

#[derive(Default)]
pub struct AnsweredQuestions {
    answers: BTreeMap<String, String>,
    sources: BTreeMap<String, AssumptionSource>,
    replayed: Vec<String>,
}

impl AnsweredQuestions {
    fn add(&mut self, decision: &Decision, replay: bool) {
        let id = decision.question["id"]
            .as_str()
            .expect("validated question");
        self.answers.insert(id.into(), decision.answer.clone());
        self.sources.insert(id.into(), decision.source.clone());
        if replay {
            self.replayed.push(id.into());
        }
    }

    pub(crate) fn reply(&self) -> Value {
        let source = if self
            .sources
            .values()
            .all(|source| *source == AssumptionSource::Automatic)
        {
            "automatic"
        } else if self
            .sources
            .values()
            .all(|source| *source == AssumptionSource::User)
        {
            "user"
        } else {
            "mixed"
        };
        let mut reply = json!({"answers":self.answers,"source":source});
        if !self.replayed.is_empty() {
            reply["sources"] = json!(self.sources);
            reply["replayedQuestionIds"] = json!(self.replayed);
        }
        reply
    }
}

pub fn context(runtime: &ProjectRuntime, key: &RoundKey) -> Result<Value> {
    let prompt = repository::transact(runtime, &key.project_id, |db| {
        let record = repository::active(db, &key.project_id, &key.session_id, &key.round_id)?;
        Ok(json!({
            "goal":record.session.input.goal,"acceptance":record.session.input.acceptance,
            "askRatio":record.session.input.ask_ratio,"draft":record.baseline,
            "project":record.context,"decisions":record.session.decisions
        }))
    })?;
    brief_wire::compact(wire::compact(prompt)?)
}

/// A pending launch needs both the durable round owner and a draft that could
/// still accept its result. Already-started callbacks retain their evidence.
pub(crate) fn require_launchable(runtime: &ProjectRuntime, key: &RoundKey) -> Result<()> {
    repository::transact(runtime, &key.project_id, |db| {
        let record = repository::active(db, &key.project_id, &key.session_id, &key.round_id)?;
        repository::scope(db, &record.session.input).map(|_| ())
    })
}

pub fn bind(
    runtime: &ProjectRuntime,
    key: &RoundKey,
    thread: &str,
    turn: Option<&str>,
) -> Result<()> {
    ensure!(
        !thread.is_empty() && turn.is_none_or(|id| !id.is_empty()),
        "INVALID_PLANNING_RPC_ID"
    );
    repository::transact(runtime, &key.project_id, |db| {
        let mut record = repository::active(db, &key.project_id, &key.session_id, &key.round_id)?;
        ensure!(
            record
                .session
                .thread_id
                .as_deref()
                .is_none_or(|id| id == thread),
            "OBJECT_PLANNING_THREAD_MISMATCH"
        );
        ensure!(
            record
                .session
                .turn_id
                .as_deref()
                .is_none_or(|id| Some(id) == turn),
            "OBJECT_PLANNING_TURN_MISMATCH"
        );
        record.session.thread_id = Some(thread.into());
        record.session.turn_id = turn.map(str::to_owned);
        repository::save(db, &mut record)
    })
}

pub fn questions(runtime: &ProjectRuntime, key: &RoundKey, input: &Value) -> Result<Questions> {
    let questions: Vec<Value> = crate::clarifications::validate_questions(input)?
        .into_iter()
        .map(serde_json::to_value)
        .collect::<std::result::Result<_, _>>()?;
    repository::transact(runtime, &key.project_id, |db| {
        let mut record = repository::active(db, &key.project_id, &key.session_id, &key.round_id)?;
        let mut answers = AnsweredQuestions::default();
        let mut changed = false;
        for question in questions {
            // Only replay the latest answer for this ID if the complete
            // normalized question still matches. Never reuse an older answer
            // after the model changes the question or its choices under an ID.
            if let Some(decision) = record
                .session
                .decisions
                .iter()
                .rev()
                .find(|decision| decision.question["id"] == question["id"])
                .filter(|decision| {
                    decision.question == question
                        && matches!(
                            decision.source,
                            AssumptionSource::User | AssumptionSource::Automatic
                        )
                })
            {
                answers.add(decision, true);
                continue;
            }
            ensure!(
                record.session.decisions.len() + record.session.questions.len() < 36,
                "OBJECT_PLANNING_QUESTION_LIMIT"
            );
            changed = true;
            if crate::autonomy::automatic(record.session.input.ask_ratio, &question)? {
                let answer = crate::autonomy::recommendation(&question)?.to_owned();
                let decision = Decision {
                    id: uuid::Uuid::new_v4().to_string(),
                    question,
                    answer,
                    source: AssumptionSource::Automatic,
                };
                answers.add(&decision, false);
                record.session.decisions.push(decision);
            } else {
                record.session.questions.push(question);
            }
        }
        let waiting = !record.session.questions.is_empty();
        if waiting {
            record.session.status = Status::AwaitingInput;
        }
        if changed {
            repository::save(db, &mut record)?;
        }
        Ok(if waiting {
            Questions::Waiting
        } else {
            Questions::Answered(answers)
        })
    })
}

pub fn propose(runtime: &ProjectRuntime, key: &RoundKey, mut proposal: PlanProposal) -> Result<()> {
    repository::transact(runtime, &key.project_id, |db| {
        let mut record = repository::active(db, &key.project_id, &key.session_id, &key.round_id)?;
        // The model may reference existing IDs, but may only define new entities.
        for object in &proposal.objects {
            ensure!(
                crate::object_catalog::read(db, &object.id)?.is_none(),
                "OBJECT_PLANNING_EXISTING_OBJECT"
            );
        }
        for task in &proposal.tasks {
            ensure!(
                crate::object_task_storage::read::<Value>(db, "object_task", &task.id)?.is_none(),
                "OBJECT_PLANNING_EXISTING_TASK"
            );
        }
        let state = crate::object_task_storage::plan_state(db, &key.project_id)?;
        for assumption in &mut proposal.assumptions {
            ensure!(
                !state
                    .assumptions
                    .iter()
                    .any(|item| item.id == assumption.id),
                "OBJECT_PLANNING_EXISTING_ASSUMPTION"
            );
            assumption.source = AssumptionSource::Codex;
            assumption.source_detail = Some(format!("planning:{}", key.session_id));
        }
        proposal
            .assumptions
            .extend(record.session.decisions.iter().map(|decision| {
                PlanAssumption {
                    id: format!("decision-{}", decision.id),
                    statement: format!(
                        "{}\n{}",
                        excerpt(
                            decision.question["question"].as_str().unwrap_or("Decision"),
                            900
                        ),
                        excerpt(&decision.answer, 1000)
                    ),
                    basis: excerpt(
                        decision.question["reason"]
                            .as_str()
                            .unwrap_or("Explicit planning answer"),
                        4000,
                    ),
                    source: decision.source.clone(),
                    source_detail: Some(format!(
                        "planning:{}/decision:{}",
                        key.session_id, decision.id
                    )),
                }
            }));
        crate::object_task_types::validate_plan(&proposal, false)?;
        // Only new planner output is held to this contract. Manual drafts and
        // previously saved proposals retain their original acceptance text.
        for task in proposal
            .tasks
            .iter()
            .filter(|task| task.granularity == Granularity::Fine)
        {
            ensure!(
                !task.acceptance
                    .trim_matches(|ch: char| ch.is_whitespace() || matches!(ch, '\u{feff}' | '\u{200b}'))
                    .is_empty(),
                "OBJECT_PLANNING_FINE_ACCEPTANCE_REQUIRED: Set acceptance for fine task {} to an observable result of that stage, not the whole-plan acceptance. Correct the proposal in this same round.",
                task.id,
            );
        }
        brief::attach(
            &mut proposal,
            &record.session.input,
            &record.session.decisions,
        )?;
        let plan = repository::merged(&record, &proposal);
        crate::object_task_types::validate_plan(&plan, false)?;
        let conflict = repository::scope(db, &record.session.input).err();
        if conflict.is_none() {
            crate::object_task_validation::validate_plan(db, &key.project_id, &plan, false)?;
            stage_order::validate(db, &plan, &proposal)?;
        }
        record.session.conflict = conflict.map(|error| error.to_string());
        record.session.proposal = Some(proposal);
        record.session.status = Status::Proposed;
        repository::save(db, &mut record)
    })
}

pub fn finish(runtime: &ProjectRuntime, key: &RoundKey, status: Status, error: &str) -> Result<()> {
    ensure!(
        matches!(status, Status::Failed | Status::Interrupted),
        "INVALID_PLANNING_TERMINAL_STATUS"
    );
    repository::transact(runtime, &key.project_id, |db| {
        let mut record = repository::read(db, &key.project_id, &key.session_id)?;
        if record.session.status != Status::Running || record.session.round_id != key.round_id {
            return Ok(());
        }
        record.session.status = status;
        record.session.error = Some(excerpt(error, 4000));
        repository::save(db, &mut record)
    })
}

fn excerpt(value: &str, max: usize) -> String {
    if value.len() <= max {
        return value.into();
    }
    let mut end = max - 3;
    while !value.is_char_boundary(end) {
        end -= 1;
    }
    format!("{}...", &value[..end])
}

#[cfg(test)]
#[path = "object_task_planning_fine_acceptance_tests.rs"]
mod fine_acceptance_tests;
