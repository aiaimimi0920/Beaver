use anyhow::{Context, Result};
use beaver_core::{
    object_attempt,
    object_run_preparation::{self as preparation, PreparationState},
    object_task_dispatch::{self as dispatch, SetPausedRequest},
    object_task_planning::{
        self as planning, AnswerRequest, RoundKey, SessionRequest, StartRequest,
    },
    object_task_planning_round as round, object_task_queue_view as queue_view,
    object_tasks::{self, AssumptionSource, CommitRequest},
    project_runtime::ProjectRuntime,
    project_storage::ProjectStore,
};
use serde_json::json;
use std::{fs, path::Path};

const PROJECT: &str = "creation-test";
const MEDIUM: &str = "build-gate";
const GOAL: &str = "Make an in-game gate that opens once a button is pressed.";
const CRITERION: &str = "The gate must stay closed until the button is pressed.";
const ANSWER: &str = "A repeated press must keep the gate open.";
const FINE_CRITERION: &str = "The gate exposes an open state.";

fn approve_proposal(runtime: &ProjectRuntime) -> Result<CommitRequest> {
    let started = planning::start(
        runtime,
        &StartRequest {
            project_id: PROJECT.into(),
            request_id: "plan-gate".into(),
            draft_id: "main".into(),
            expected_draft_revision: 0,
            expected_plan_revision: 0,
            goal: GOAL.into(),
            acceptance: CRITERION.into(),
            ask_ratio: 100,
        },
    )?;
    assert!(matches!(
        round::questions(
            runtime,
            &RoundKey::from(&started.session),
            &json!({"questions":[{"id":"repeat","question":"What should a repeated press do?"}]}),
        )?,
        round::Questions::Waiting
    ));
    let waiting = planning::get(runtime, PROJECT, "main")?.context("Waiting plan not saved")?;
    let answered = planning::answer(
        runtime,
        &AnswerRequest {
            project_id: PROJECT.into(),
            session_id: waiting.id,
            expected_revision: waiting.revision,
            request_id: "answer-repeat".into(),
            answers: [("repeat".into(), ANSWER.into())].into(),
        },
    )?;
    // Deterministic planner callback only; no model, engine or application process is started.
    round::propose(
        runtime,
        &RoundKey::from(&answered.session),
        serde_json::from_value(json!({
            "objects":[{"id":"gate","name":"Gate"}],
            "tasks":[
                {"id":MEDIUM,"objectId":"gate","granularity":"medium","title":"Build gate",
                 "prompt":"Create the gate object.","acceptance":"The gate can be opened.",
                 "baseline":{"basePolicy":"empty"}},
                {"id":"gate-state","objectId":"gate","granularity":"fine","title":"Define state",
                 "prompt":"Add an open state.", "acceptance":FINE_CRITERION,
                 "parentTaskId":MEDIUM,"stageId":"script"}
            ],
            "assumptions":[{"id":"style","statement":"Use a simple frame.","basis":"Prototype",
                            "source":"user","sourceDetail":"untrusted planner label"}]
        }))?,
    )?;
    assert!(object_tasks::get_draft(runtime, PROJECT, "main")?.is_none());
    let proposed = planning::get(runtime, PROJECT, "main")?.context("Missing proposal")?;
    let adopted = planning::adopt(
        runtime,
        &SessionRequest {
            project_id: PROJECT.into(),
            session_id: proposed.id,
            expected_revision: proposed.revision,
            request_id: "adopt-gate".into(),
        },
    )?;
    let draft = adopted
        .adopted_draft
        .context("Adoption did not update draft")?;
    assert!(object_tasks::snapshot(runtime, PROJECT)?.runs.is_empty());
    assert!(object_tasks::queue(runtime, PROJECT)?.is_empty());
    Ok(CommitRequest {
        project_id: PROJECT.into(),
        draft_id: draft.id,
        expected_draft_revision: draft.revision,
        expected_plan_revision: draft.plan_revision,
        request_id: "commit-gate".into(),
    })
}

#[test]
fn owner_brief_and_acceptance_survive_adopt_commit_and_claim_preparation() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let marker = "config_version=5\n";
    fs::write(root.join("project.godot"), marker)?;
    let runtime = ProjectStore::initialize(root, PROJECT)?.into_runtime();
    runtime.store().lock().unwrap().put(
        "project",
        PROJECT,
        &json!({"id":PROJECT,"name":"Gate demo"}),
    )?;

    let commit = approve_proposal(&runtime)?;
    let receipt = object_tasks::commit(&runtime, &commit)?;
    assert_eq!(receipt.runs.len(), 1);
    let run = &receipt.runs[0];
    let planned = object_tasks::snapshot(&runtime, PROJECT)?;
    let medium = planned.tasks.iter().find(|t| t.id == MEDIUM).unwrap();
    let fine = planned.tasks.iter().find(|t| t.id == "gate-state").unwrap();
    for requirement in [GOAL, CRITERION, ANSWER] {
        assert_eq!(medium.prompt.matches(requirement).count(), 1);
        assert!(!fine.prompt.contains(requirement));
    }
    assert_eq!(fine.acceptance, FINE_CRITERION);
    assert!(planned
        .assumptions
        .iter()
        .any(|item| { item.source == AssumptionSource::User && item.statement.contains(ANSWER) }));
    assert!(planned.assumptions.iter().any(|item| {
        item.id == "style"
            && item.source == AssumptionSource::Codex
            && item.source_detail.as_deref() == Some("planning:plan-gate")
    }));
    assert!(preparation::claim_next(&runtime, PROJECT, "worker")?.is_none());

    let pause = SetPausedRequest {
        project_id: PROJECT.into(),
        object_id: run.object_id.clone(),
        task_id: MEDIUM.into(),
        run_id: run.id.clone(),
        request_id: "pause-gate".into(),
        expected_task_revision: medium.revision,
        expected_control_revision: 0,
        paused: true,
    };
    let paused = dispatch::set_paused(&runtime, &pause)?;
    object_tasks::enqueue(&runtime, PROJECT, &[MEDIUM.into()])?;
    let blocked = queue_view::get(&runtime, PROJECT)?;
    assert_eq!(blocked.items[0].blockers, ["paused"]);
    assert!(preparation::claim_next(&runtime, PROJECT, "worker")?.is_none());
    dispatch::set_paused(
        &runtime,
        &SetPausedRequest {
            request_id: "resume-gate".into(),
            expected_control_revision: paused.result.revision,
            paused: false,
            ..pause
        },
    )?;
    assert_ne!(queue_view::get(&runtime, PROJECT)?.version, blocked.version);
    assert!(preparation::claim_next(&runtime, PROJECT, "  ").is_err());
    let claim =
        preparation::claim_next(&runtime, PROJECT, "worker")?.context("Run was not claimed")?;
    let prepared = preparation::prepare(&runtime, claim)?;
    assert_eq!(prepared.state, PreparationState::Ready);
    assert_eq!(prepared.medium.prompt, medium.prompt);
    assert_eq!(prepared.medium.acceptance, medium.acceptance);
    assert_eq!(prepared.owner, "worker");
    let workspace = runtime
        .files()
        .resolve_workspace(&run.id, Path::new(&prepared.workspace))?;
    assert!(workspace.starts_with(runtime.project_root().join(".beaver/workspaces")));
    assert!(workspace.is_dir());
    assert_eq!(fs::read_to_string(root.join("project.godot"))?, marker);
    assert!(object_attempt::list(&runtime, &run.id)?.is_empty());

    drop(runtime);
    let reopened = ProjectStore::open(root, PROJECT)?.into_runtime();
    assert_eq!(object_tasks::commit(&reopened, &commit)?, receipt);
    assert_eq!(
        preparation::get(&reopened, PROJECT, &run.id)?,
        Some(prepared)
    );
    assert!(preparation::claim_next(&reopened, PROJECT, "other-worker")?.is_none());
    Ok(())
}
