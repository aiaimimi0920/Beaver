use super::*;
use crate::{
    object_catalog_test_fixture::Fixture,
    object_task_planning_fixture::{command, input, proposal, question, session},
    object_task_planning_round as round,
    object_tasks::{self, AssumptionSource, CommitRequest, PlanProposal, SaveDraftRequest},
};
use anyhow::Result;
use serde_json::json;

#[test]
fn explicit_adoption_appends_then_ordinary_commit_creates_one_medium_run() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut input = input();
    let baseline: PlanProposal = serde_json::from_value(json!({"tasks":[{
        "id":"manual","granularity":"coarse","title":"Manual","prompt":"Keep this","acceptance":""
    }]}))?;
    object_tasks::save_draft(
        &fixture.runtime,
        &SaveDraftRequest {
            project_id: input.project_id.clone(),
            draft_id: input.draft_id.clone(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: baseline.clone(),
        },
    )?;
    input.expected_draft_revision = 1;
    let started = start(&fixture.runtime, &input)?;
    assert!(started.launch);
    assert!(!start(&fixture.runtime, &input)?.launch);
    round::propose(
        &fixture.runtime,
        &RoundKey::from(&started.session),
        proposal(),
    )?;
    assert_eq!(fixture.count("object_task")?, 0);
    assert_eq!(
        object_tasks::get_draft(&fixture.runtime, "project-1", "main")?
            .unwrap()
            .plan,
        baseline
    );
    let request = command(&session(&fixture.runtime)?, "adopt");
    let adopted = adopt(&fixture.runtime, &request)?;
    assert_eq!(adopt(&fixture.runtime, &request)?, adopted);
    assert_eq!(fixture.count("object")?, 0);
    let draft = adopted.adopted_draft.unwrap();
    assert_eq!(draft.plan.tasks[0], baseline.tasks[0]);
    assert_eq!(draft.plan.assumptions[0].source, AssumptionSource::Codex);
    assert_eq!(
        draft.plan.assumptions[0].source_detail.as_deref(),
        Some("planning:planning:1")
    );
    let receipt = object_tasks::commit(
        &fixture.runtime,
        &CommitRequest {
            project_id: "project-1".into(),
            request_id: "commit".into(),
            draft_id: "main".into(),
            expected_draft_revision: draft.revision,
            expected_plan_revision: 0,
        },
    )?;
    assert_eq!(receipt.task_ids.len(), 2);
    assert_eq!(receipt.runs.len(), 1);
    assert_eq!(fixture.count("task")?, 0);
    assert!(session(&fixture.runtime)?.conflict.is_none());
    Ok(())
}

#[test]
fn mixed_questions_keep_sources_and_answer_retry_never_launches_twice() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut input = input();
    input.ask_ratio = 30;
    let started = start(&fixture.runtime, &input)?;
    let old = RoundKey::from(&started.session);
    assert!(matches!(
        round::questions(
            &fixture.runtime,
            &old,
            &json!({"questions":[question("low", 10), question("high", 90)]})
        )?,
        round::Questions::Waiting
    ));
    let waiting = session(&fixture.runtime)?;
    assert_eq!(waiting.questions.len(), 1);
    assert_eq!(waiting.decisions[0].source, AssumptionSource::Automatic);
    let mut request = AnswerRequest {
        project_id: "project-1".into(),
        session_id: waiting.id,
        request_id: "answer".into(),
        expected_revision: waiting.revision,
        answers: Default::default(),
    };
    assert!(answer(&fixture.runtime, &request).is_err());
    request
        .answers
        .insert("high".into(), " Custom user answer ".into());
    let answered = answer(&fixture.runtime, &request)?;
    assert!(answered.launch);
    assert!(!answer(&fixture.runtime, &request)?.launch);
    assert_eq!(answered.session.decisions[1].answer, "Custom user answer");
    assert_ne!(answered.session.round_id, old.round_id);
    assert!(round::propose(&fixture.runtime, &old, proposal()).is_err());
    round::finish(&fixture.runtime, &old, Status::Failed, "late error")?;
    round::propose(
        &fixture.runtime,
        &RoundKey::from(&answered.session),
        proposal(),
    )?;
    let assumptions = session(&fixture.runtime)?.proposal.unwrap().assumptions;
    assert_eq!(
        assumptions
            .iter()
            .map(|a| a.source.clone())
            .collect::<Vec<_>>(),
        vec![
            AssumptionSource::Codex,
            AssumptionSource::Automatic,
            AssumptionSource::User
        ]
    );
    Ok(())
}

#[test]
fn concurrent_draft_edit_keeps_proposal_reviewable_but_rejects_adoption() -> Result<()> {
    let fixture = Fixture::new()?;
    let started = start(&fixture.runtime, &input())?;
    object_tasks::save_draft(
        &fixture.runtime,
        &SaveDraftRequest {
            project_id: "project-1".into(),
            draft_id: "main".into(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: PlanProposal::default(),
        },
    )?;
    round::propose(
        &fixture.runtime,
        &RoundKey::from(&started.session),
        proposal(),
    )?;
    let proposed = session(&fixture.runtime)?;
    assert_eq!(proposed.status, Status::Proposed);
    assert!(proposed
        .conflict
        .unwrap()
        .contains("DRAFT_REVISION_CONFLICT"));
    assert!(adopt(
        &fixture.runtime,
        &command(&session(&fixture.runtime)?, "adopt")
    )
    .is_err());
    assert_eq!(fixture.count("object_task")?, 0);
    assert_eq!(
        object_tasks::get_draft(&fixture.runtime, "project-1", "main")?
            .unwrap()
            .revision,
        1
    );
    Ok(())
}

#[test]
fn cancellation_recovery_and_project_identity_reject_late_callbacks() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut input = input();
    let started = start(&fixture.runtime, &input)?;
    let old = RoundKey::from(&started.session);
    recover(&mut fixture.runtime.store().lock().unwrap())?;
    assert_eq!(session(&fixture.runtime)?.status, Status::Interrupted);
    assert!(!start(&fixture.runtime, &input)?.launch);
    assert!(round::propose(&fixture.runtime, &old, proposal()).is_err());
    input.request_id = "new-request".into();
    let next = start(&fixture.runtime, &input)?;
    cancel(&fixture.runtime, &command(&next.session, "cancel"))?;
    assert!(round::questions(
        &fixture.runtime,
        &RoundKey::from(&next.session),
        &json!({"questions":[question("q", 100)]})
    )
    .is_err());
    input.project_id = "other-project".into();
    assert!(start(&fixture.runtime, &input).is_err());
    assert!(get(&fixture.runtime, "other-project", "main").is_err());
    Ok(())
}

#[test]
fn proposal_validation_and_receipt_failure_leave_draft_and_session_unchanged() -> Result<()> {
    let fixture = Fixture::new()?;
    let started = start(&fixture.runtime, &input())?;
    let key = RoundKey::from(&started.session);
    let mut invalid = proposal();
    invalid.tasks[0].depends_on.push("make-hero".into());
    assert!(round::propose(&fixture.runtime, &key, invalid).is_err());
    assert_eq!(session(&fixture.runtime)?.status, Status::Running);
    round::propose(&fixture.runtime, &key, proposal())?;
    let proposed = session(&fixture.runtime)?;
    fixture.runtime.store().lock().unwrap().transaction(|db| {
        db.execute_batch("CREATE TRIGGER reject_planning_receipt BEFORE INSERT ON entities WHEN NEW.kind = 'object_task_planning_receipt' BEGIN SELECT RAISE(ABORT, 'receipt rejected'); END;")?;
        Ok(())
    })?;
    assert!(adopt(&fixture.runtime, &command(&proposed, "adopt")).is_err());
    assert_eq!(session(&fixture.runtime)?, proposed);
    assert!(object_tasks::get_draft(&fixture.runtime, "project-1", "main")?.is_none());
    Ok(())
}

#[test]
fn recovery_decodes_late_rows_before_writes_and_preserves_nonrunning_records() -> Result<()> {
    let f = Fixture::new()?;
    let start_named = |id: &str| -> Result<Session> {
        let mut args = input();
        args.request_id = id.into();
        args.draft_id = format!("{id}-draft");
        Ok(start(&f.runtime, &args)?.session)
    };
    let first = start_named("run-a")?;
    let key = RoundKey::from(&first);
    round::bind(&f.runtime, &key, "owned-test-thread", None)?;
    round::bind(
        &f.runtime,
        &key,
        "owned-test-thread",
        Some("owned-test-turn"),
    )?;
    let second = start_named("run-b")?;
    let waiting = start_named("wait")?;
    round::questions(
        &f.runtime,
        &RoundKey::from(&waiting),
        &json!({"questions":[question("style", 100)]}),
    )?;
    let reviewed = start_named("review")?;
    round::propose(&f.runtime, &RoundKey::from(&reviewed), proposal())?;

    let handle = f.runtime.store();
    let raw = |id: &str| -> Result<String> {
        Ok(handle.lock().unwrap().connection.query_row(
            "SELECT value FROM entities WHERE kind=? AND id=?",
            [repository::KIND, id],
            |row| row.get(0),
        )?)
    };
    let original_a = raw(&first.id)?;
    let original_b = raw(&second.id)?;
    let original_wait = raw(&waiting.id)?;
    let original_review = raw(&reviewed.id)?;
    handle.lock().unwrap().connection.execute_batch(
        "CREATE TRIGGER fixture_read_before_write BEFORE UPDATE ON entities
        WHEN new.kind='object_task_planning' AND new.id='run-a'
        BEGIN SELECT RAISE(ABORT,'premature update'); END;",
    )?;
    for corrupt in [
        "INSERT INTO entities(kind,id,value) VALUES('object_task_planning','zz-late','{')",
        "INSERT INTO entities(kind,id,value) VALUES('object_task_planning','zz-late',X'414243')",
        "INSERT INTO entities(kind,id,value) VALUES('object_task_planning','zz-late',CAST(X'FF61' AS TEXT))",
    ] {
        handle.lock().unwrap().connection.execute(corrupt, [])?;
        let error = recover(&mut handle.lock().unwrap()).unwrap_err();
        assert!(!error.to_string().contains("premature update"));
        handle.lock().unwrap().connection.execute(
            "DELETE FROM entities WHERE kind=? AND id='zz-late'",
            [repository::KIND],
        )?;
        assert_eq!(raw(&first.id)?, original_a);
        assert_eq!(raw(&second.id)?, original_b);
    }

    // Parsing succeeded, but the second save now fails. The first update
    // must roll back in the same transaction.
    {
        let store = handle.lock().unwrap();
        store
            .connection
            .execute_batch("DROP TRIGGER fixture_read_before_write;")?;
        store.connection.execute(
            "UPDATE entities SET value=json_set(value,'$.session.revision',?)
             WHERE kind=? AND id=?",
            rusqlite::params![MAX_REVISION as i64, repository::KIND, second.id],
        )?;
    }
    let error = recover(&mut handle.lock().unwrap()).unwrap_err();
    assert_eq!(error.to_string(), "OBJECT_PLANNING_REVISION_EXHAUSTED");
    assert_eq!(raw(&first.id)?, original_a);
    handle.lock().unwrap().connection.execute(
        "UPDATE entities SET value=? WHERE kind=? AND id=?",
        [original_b.as_str(), repository::KIND, &second.id],
    )?;

    recover(&mut handle.lock().unwrap())?;
    let recovered = raw(&first.id)?;
    let interrupted: Record = serde_json::from_str(&recovered)?;
    let prior: Record = serde_json::from_str(&original_a)?;
    assert_eq!(interrupted.session.status, Status::Interrupted);
    assert_eq!(interrupted.session.revision, prior.session.revision + 1);
    assert_eq!(interrupted.session.thread_id, prior.session.thread_id);
    assert_eq!(interrupted.session.turn_id, prior.session.turn_id);
    assert_eq!(interrupted.baseline, prior.baseline);
    assert_eq!(interrupted.context, prior.context);
    let other: Record = serde_json::from_str(&raw(&second.id)?)?;
    assert_eq!(other.session.status, Status::Interrupted);
    assert_eq!(raw(&waiting.id)?, original_wait);
    assert_eq!(raw(&reviewed.id)?, original_review);
    recover(&mut handle.lock().unwrap())?;
    assert_eq!(raw(&first.id)?, recovered);

    let request = command(&interrupted.session, "explicit-resume");
    let next = resume(&f.runtime, &request)?;
    assert!(next.launch);
    assert_ne!(next.session.round_id, interrupted.session.round_id);
    assert!(next.session.thread_id.is_none() && next.session.turn_id.is_none());
    assert!(!resume(&f.runtime, &request)?.launch);
    Ok(())
}
