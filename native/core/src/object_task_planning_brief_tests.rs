use super::*;
use crate::{
    object_attempt, object_attempt_callback,
    object_catalog_test_fixture::Fixture,
    object_framework::Baseline,
    object_run_preparation,
    object_task_planning_fixture::{command, input, proposal, question, session},
    object_task_planning_round as round,
    object_tasks::{self, CommitReceipt, CommitRequest, PlanProposal},
};

fn staged_proposal() -> PlanProposal {
    let mut plan = proposal();
    plan.tasks[0].baseline = Some(Baseline::Empty {});
    plan.tasks.push(
        serde_json::from_value(json!({
            "id": "shape", "granularity": "fine", "objectId": "hero",
            "parentTaskId": "make-hero", "stageId": "mesh",
            "title": "Refine the mesh", "prompt": "Refine the eye mesh",
            "acceptance": "Save the editable face mesh"
        }))
        .unwrap(),
    );
    plan
}

fn adopt_and_commit(f: &Fixture, session: &Session) -> Result<CommitReceipt> {
    let request = command(session, "adopt-brief");
    let adopted = adopt(&f.runtime, &request)?;
    assert_eq!(adopt(&f.runtime, &request)?, adopted);
    let draft = adopted.adopted_draft.unwrap();
    object_tasks::commit(
        &f.runtime,
        &CommitRequest {
            project_id: draft.project_id,
            request_id: "commit-brief".into(),
            draft_id: draft.id,
            expected_draft_revision: draft.revision,
            expected_plan_revision: draft.plan_revision,
        },
    )
}

fn execution_context(f: &Fixture) -> Result<serde_json::Value> {
    object_tasks::enqueue(&f.runtime, "project-1", &["make-hero".into()])?;
    let claim = object_run_preparation::claim_next(&f.runtime, "project-1", "fixture")?
        .expect("committed medium is claimable");
    let lease = object_attempt::start(&f.runtime, claim)?.expect("fine task is executable");
    object_attempt_callback::context(&f.runtime, &lease)
}

#[test]
fn owner_goal_criteria_and_full_answer_reach_actual_fine_execution_once() -> Result<()> {
    let f = Fixture::new()?;
    let mut input = input();
    input.goal = "只修整眼窝，头发轮廓不动。".into();
    input.acceptance = "对比五个角度，头发轮廓一致。".into();
    input.ask_ratio = 30;
    let started = start(&f.runtime, &input)?;
    let mut low = question("auto", 10);
    low["question"] = json!("Planner's automatic styling choice?");
    let mut high = question("side", 90);
    high["question"] = json!("细化哪一侧？");
    assert!(matches!(
        round::questions(
            &f.runtime,
            &RoundKey::from(&started.session),
            &json!({"questions": [low, high]})
        )?,
        round::Questions::Waiting
    ));
    let waiting = session(&f.runtime)?;
    let owner_answer = "请保留转角的原始边线。".repeat(50) + "最终范围：仅限左眼窝。";
    let answered = answer(
        &f.runtime,
        &AnswerRequest {
            project_id: "project-1".into(),
            session_id: waiting.id,
            request_id: "answer-side".into(),
            expected_revision: waiting.revision,
            answers: [("side".into(), owner_answer.clone())].into(),
        },
    )?;
    round::propose(
        &f.runtime,
        &RoundKey::from(&answered.session),
        staged_proposal(),
    )?;
    let proposed = session(&f.runtime)?;
    assert_eq!(f.count("object_task")?, 0);
    let plan = proposed.proposal.as_ref().unwrap();
    assert!(plan.tasks[0].prompt.contains(&owner_answer));
    adopt_and_commit(&f, &proposed)?;

    let context = execution_context(&f)?;
    let medium = context["medium"]["prompt"].as_str().unwrap();
    assert!(medium.starts_with("Build the hero"));
    for requirement in [&input.goal, &input.acceptance, &owner_answer] {
        assert_eq!(medium.matches(requirement.as_str()).count(), 1);
    }
    assert!(medium.contains("细化哪一侧？"));
    assert!(!medium.contains("Planner's automatic styling choice?"));
    assert!(!medium.contains("Low poly"));
    assert_eq!(context["fine"]["prompt"], "Refine the eye mesh");
    assert_eq!(context["fine"]["acceptance"], "Save the editable face mesh");
    assert_eq!(context["medium"]["acceptance"], "Visible model");
    Ok(())
}

#[test]
fn fine_only_proposal_carries_its_brief_without_rewriting_the_existing_medium() -> Result<()> {
    let f = Fixture::new()?;
    let mut base = staged_proposal();
    let fine = base.tasks.pop().unwrap();
    let saved = object_tasks::save_draft(
        &f.runtime,
        &object_tasks::SaveDraftRequest {
            project_id: "project-1".into(),
            draft_id: "existing".into(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: base,
        },
    )?;
    let committed = object_tasks::commit(
        &f.runtime,
        &CommitRequest {
            project_id: "project-1".into(),
            request_id: "commit-existing".into(),
            draft_id: saved.id,
            expected_draft_revision: saved.revision,
            expected_plan_revision: saved.plan_revision,
        },
    )?;
    let mut input = input();
    input.expected_plan_revision = committed.plan_revision;
    input.goal = "Use the reference silhouette for this mesh step only".into();
    let started = start(&f.runtime, &input)?;
    round::propose(
        &f.runtime,
        &RoundKey::from(&started.session),
        PlanProposal {
            tasks: vec![fine],
            ..Default::default()
        },
    )?;
    adopt_and_commit(&f, &session(&f.runtime)?)?;
    let context = execution_context(&f)?;
    assert_eq!(context["medium"]["prompt"], "Build the hero");
    assert!(context["fine"]["prompt"]
        .as_str()
        .unwrap()
        .contains(&input.goal));
    Ok(())
}

#[test]
fn oversized_briefs_and_task_prompts_leave_the_active_operation_retryable() -> Result<()> {
    let f = Fixture::new()?;
    let mut input = input();
    input.goal = "界".repeat(6_666);
    assert!(start(&f.runtime, &input)
        .err()
        .unwrap()
        .to_string()
        .contains("OBJECT_PLANNING_BRIEF_TOO_LONG"));
    assert!(get(&f.runtime, "project-1", "main")?.is_none());
    input.goal = "界".repeat(5_700);
    let started = start(&f.runtime, &input)?;
    round::questions(
        &f.runtime,
        &RoundKey::from(&started.session),
        &json!({"questions": [question("style", 100)]}),
    )?;
    let waiting = session(&f.runtime)?;
    let mut request = AnswerRequest {
        project_id: "project-1".into(),
        session_id: waiting.id.clone(),
        request_id: "answer-style".into(),
        expected_revision: waiting.revision,
        answers: [("style".into(), "改".repeat(1_000))].into(),
    };
    assert!(answer(&f.runtime, &request)
        .err()
        .unwrap()
        .to_string()
        .contains("OBJECT_PLANNING_BRIEF_TOO_LONG"));
    assert_eq!(session(&f.runtime)?, waiting);
    request.answers.insert("style".into(), "留白".into());
    let active = answer(&f.runtime, &request)?.session;
    let key = RoundKey::from(&active);
    let mut plan = staged_proposal();
    plan.tasks[0].prompt = "x".repeat(4_000);
    assert!(round::propose(&f.runtime, &key, plan)
        .unwrap_err()
        .to_string()
        .contains("OBJECT_PLANNING_TASK_PROMPT_TOO_LONG"));
    assert_eq!(session(&f.runtime)?, active);
    round::propose(&f.runtime, &key, staged_proposal())?;
    assert_eq!(session(&f.runtime)?.status, Status::Proposed);
    Ok(())
}
