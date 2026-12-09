use super::*;
use crate::{
    object_catalog_test_fixture::Fixture,
    object_task_planning::{self as planning, AnswerRequest, RoundKey, Session},
    object_task_planning_fixture as fixture, object_task_planning_round as round,
    object_task_planning_rpc_fixture as fake,
    object_task_planning_service::Service,
    object_tasks::{self, AssumptionSource},
};
use serde_json::{json, Value};
use std::sync::{
    atomic::{AtomicUsize, Ordering},
    Arc,
};

fn previous(f: &Fixture) -> Result<Session> {
    let mut input = fixture::input();
    input.goal =
        "Only refine the left eyelid. Do not change hair or import external assets.".into();
    input.ask_ratio = 30;
    let initial = planning::start(&f.runtime, &input)?.session;
    round::questions(
        &f.runtime,
        &RoundKey::from(&initial),
        &json!({"questions":[fixture::question("render-default",10), fixture::question("style",90)]}),
    )?;
    let waiting = fixture::session(&f.runtime)?;
    let answered = planning::answer(
        &f.runtime,
        &AnswerRequest {
            project_id: waiting.project_id,
            session_id: waiting.id,
            request_id: "owner-answer".into(),
            expected_revision: waiting.revision,
            answers: [("style".into(), "Realistic".into())].into(),
        },
    )?
    .session;
    let key = RoundKey::from(&answered);
    round::bind(
        &f.runtime,
        &key,
        "historical-thread",
        Some("historical-turn"),
    )?;
    round::finish(
        &f.runtime,
        &key,
        Status::Interrupted,
        "previous host stopped",
    )?;
    fixture::session(&f.runtime)
}

#[tokio::test]
async fn explicit_resume_reuses_both_decision_sources_without_a_second_model_turn() -> Result<()> {
    let f = Fixture::new()?;
    let interrupted = previous(&f)?;
    let old_key = RoundKey::from(&interrupted);
    let request = fixture::command(&interrupted, "resume-original");
    let output = tempfile::tempdir()?;
    let root = output.path().to_owned();
    let calls = Arc::new(AtomicUsize::new(0));
    let launched = calls.clone();
    let service = Service::new(
        Arc::new(move |runtime, key| {
            launched.fetch_add(1, Ordering::SeqCst);
            fake::launch(&root, "repeat-question", round::context(runtime, key)?)
        }),
        fake::notify(),
        1,
    );
    assert_eq!(calls.load(Ordering::SeqCst), 0);
    let resumed = service.resume(f.runtime.clone(), &request)?;
    assert_eq!(resumed.status, Status::Running);
    assert_eq!(resumed.id, interrupted.id);
    assert_ne!(resumed.round_id, interrupted.round_id);
    assert_eq!(resumed.round, interrupted.round + 1);
    assert_eq!(resumed.revision, interrupted.revision + 1);
    assert_eq!(resumed.input, interrupted.input);
    assert_eq!(resumed.decisions, interrupted.decisions);
    assert!(resumed.thread_id.is_none() && resumed.turn_id.is_none());
    assert!(resumed.error.is_none());
    let replayed = service.resume(f.runtime.clone(), &request)?;
    assert_eq!(replayed.round_id, resumed.round_id);
    assert!(round::context(&f.runtime, &old_key).is_err());
    round::finish(&f.runtime, &old_key, Status::Failed, "late old worker")?;
    fake::wait_until(|| fixture::session(&f.runtime).unwrap().status == Status::Proposed).await;
    let proposed = fixture::session(&f.runtime)?;
    assert_eq!(proposed.decisions, interrupted.decisions);
    assert_eq!(service.resume(f.runtime.clone(), &request)?, proposed);

    service.shutdown().await?;
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    fake::assert_closed(output.path())?;
    let transcript = fake::transcript(output.path())?;
    let mut turns = transcript.iter().filter(|v| v["method"] == "turn/start");
    let sent = turns.next().unwrap();
    assert!(turns.next().is_none());
    let sent: Value = serde_json::from_str(sent["params"]["input"][0]["text"].as_str().unwrap())?;
    assert_eq!(sent["goal"], interrupted.input.goal);
    assert_eq!(
        sent["decisions"],
        serde_json::to_value(&interrupted.decisions)?
    );
    let answer = transcript.iter().find(|v| v["id"] == 100).unwrap();
    let answer: Value = serde_json::from_str(
        answer["result"]["contentItems"][0]["text"]
            .as_str()
            .unwrap(),
    )?;
    assert_eq!(answer["answers"]["style"], "Realistic");
    assert_eq!(answer["sources"]["style"], "user");
    assert_eq!(answer["replayedQuestionIds"], json!(["style"]));

    let adopted = planning::adopt(&f.runtime, &fixture::command(&proposed, "adopt-resumed"))?;
    let draft = adopted.adopted_draft.unwrap();
    assert!(draft.plan.tasks[0].prompt.contains(&interrupted.input.goal));
    assert!(draft.plan.tasks[0].prompt.contains("Realistic"));
    for decision in &interrupted.decisions {
        let id = format!("decision-{}", decision.id);
        assert_eq!(
            draft
                .plan
                .assumptions
                .iter()
                .find(|a| a.id == id)
                .unwrap()
                .source,
            decision.source
        );
    }
    assert!(interrupted
        .decisions
        .iter()
        .any(|d| d.source == AssumptionSource::User));
    assert!(interrupted
        .decisions
        .iter()
        .any(|d| d.source == AssumptionSource::Automatic));
    assert_eq!(f.count("object_task")?, 0);
    Ok(())
}

fn rejected(f: &Fixture, request: &SessionRequest, code: &str) {
    let message = resume(&f.runtime, request)
        .err()
        .expect("must reject")
        .to_string();
    assert!(message.contains(code), "{message}");
}

#[test]
fn a_fresh_start_is_distinct_and_cannot_revive_an_older_head() -> Result<()> {
    let f = Fixture::new()?;
    let interrupted = previous(&f)?;
    let mut request = fixture::command(&interrupted, "resume-stale");
    request.expected_revision -= 1;
    rejected(&f, &request, "OBJECT_PLANNING_REVISION_CONFLICT");
    request.expected_revision += 1;

    let fresh = planning::start(
        &f.runtime,
        &planning::StartRequest {
            request_id: "independent-start".into(),
            ..interrupted.input.clone()
        },
    )?
    .session;
    assert!(fresh.decisions.is_empty());
    assert!(matches!(
        round::questions(
            &f.runtime,
            &RoundKey::from(&fresh),
            &json!({"questions":[fixture::question("style",90)]}),
        )?,
        round::Questions::Waiting
    ));
    rejected(&f, &request, "OBJECT_PLANNING_STALE_SESSION");
    let waiting = fixture::session(&f.runtime)?;
    rejected(
        &f,
        &fixture::command(&waiting, "resume-awaiting"),
        "OBJECT_PLANNING_NOT_INTERRUPTED",
    );
    let cancelled = planning::cancel(&f.runtime, &fixture::command(&waiting, "cancel-fresh"))?;
    rejected(
        &f,
        &fixture::command(&cancelled, "resume-cancelled"),
        "OBJECT_PLANNING_NOT_INTERRUPTED",
    );
    assert_eq!(fixture::session(&f.runtime)?, cancelled);
    Ok(())
}

#[test]
fn changed_draft_and_reused_ids_cannot_create_a_round() -> Result<()> {
    let f = Fixture::new()?;
    let interrupted = previous(&f)?;
    rejected(
        &f,
        &fixture::command(&interrupted, "owner-answer"),
        "OBJECT_PLANNING_REQUEST_ID_REUSED",
    );
    object_tasks::save_draft(
        &f.runtime,
        &object_tasks::SaveDraftRequest {
            project_id: interrupted.project_id.clone(),
            draft_id: interrupted.input.draft_id.clone(),
            expected_revision: interrupted.input.expected_draft_revision,
            expected_plan_revision: interrupted.input.expected_plan_revision,
            plan: Default::default(),
        },
    )?;
    rejected(
        &f,
        &fixture::command(&interrupted, "resume-obsolete"),
        "OBJECT_TASK_DRAFT_REVISION_CONFLICT",
    );
    assert_eq!(fixture::session(&f.runtime)?, interrupted);
    Ok(())
}

#[test]
fn resumes_count_against_the_existing_round_budget() -> Result<()> {
    let f = Fixture::new()?;
    let mut interrupted = previous(&f)?;
    while interrupted.round < MAX_ROUNDS {
        let command = fixture::command(&interrupted, &format!("resume-{}", interrupted.round));
        let next = resume(&f.runtime, &command)?;
        assert!(next.launch);
        assert_eq!(next.session.decisions, interrupted.decisions);
        round::finish(
            &f.runtime,
            &RoundKey::from(&next.session),
            Status::Interrupted,
            "fixture",
        )?;
        interrupted = fixture::session(&f.runtime)?;
        let repeated = resume(&f.runtime, &command)?;
        assert!(!repeated.launch);
        assert_eq!(repeated.session, interrupted);
    }
    rejected(
        &f,
        &fixture::command(&interrupted, "one-too-many"),
        "OBJECT_PLANNING_ROUND_LIMIT",
    );
    assert_eq!(fixture::session(&f.runtime)?, interrupted);
    Ok(())
}
