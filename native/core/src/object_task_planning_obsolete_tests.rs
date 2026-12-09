use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_task_planning_fixture as fixture,
    object_task_planning_rpc_fixture as fake, object_tasks,
};
use serde_json::{json, Value};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

fn owner_draft(f: &Fixture, draft_id: &str) -> Result<object_tasks::Draft> {
    object_tasks::save_draft(
        &f.runtime,
        &object_tasks::SaveDraftRequest {
            project_id: "project-1".into(),
            draft_id: draft_id.into(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: serde_json::from_value(json!({"tasks":[{
                "id":"owner-edit","granularity":"coarse","title":"Face scope",
                "prompt":"只修左眼，禁止改动头发和材质。","acceptance":"保留原始轮廓"
            }]}))?,
        },
    )
}

#[tokio::test]
async fn obsolete_queued_round_spends_nothing_and_a_fresh_retry_keeps_owner_scope() -> Result<()> {
    let f = Fixture::new()?;
    let output = tempfile::tempdir()?;
    let root = output.path().to_owned();
    let calls = Arc::new(AtomicUsize::new(0));
    let factory_calls = calls.clone();
    let service = Service::new(
        Arc::new(move |runtime, key| {
            factory_calls.fetch_add(1, Ordering::SeqCst);
            fake::launch(&root, "proposal", round::context(runtime, key)?)
        }),
        fake::notify(),
        1,
    );
    let input = fixture::input();
    let first = planning::start(&f.runtime, &input)?.session;
    round::questions(
        &f.runtime,
        &RoundKey::from(&first),
        &json!({"questions":[fixture::question("style", 90)]}),
    )?;
    let waiting = fixture::session(&f.runtime)?;
    let answered = planning::answer(
        &f.runtime,
        &AnswerRequest {
            project_id: waiting.project_id,
            session_id: waiting.id,
            request_id: "durable-before-edit".into(),
            expected_revision: waiting.revision,
            answers: [("style".into(), "禁止使用外部素材".into())].into(),
        },
    )?
    .session;
    let (release, blocker) = tokio::sync::oneshot::channel::<()>();
    let previous = tokio::spawn(async move { blocker.await.unwrap() });
    let (_stop, stopped) = watch::channel(false);
    let queued = tokio::spawn(work(
        service.0.clone(),
        f.runtime.clone(),
        RoundKey::from(&answered),
        stopped,
        Some(previous),
    ));
    let edited = owner_draft(&f, "main")?;
    release.send(()).unwrap();
    queued.await?;
    assert_eq!(calls.load(Ordering::SeqCst), 0);
    assert!(!output.path().join("rpc.jsonl").exists());
    let obsolete = fixture::session(&f.runtime)?;
    assert_eq!(obsolete.status, Status::Failed);
    assert_eq!(
        obsolete.error.as_deref(),
        Some("OBJECT_TASK_DRAFT_REVISION_CONFLICT")
    );
    assert_eq!(obsolete.decisions, answered.decisions);
    assert!(obsolete.proposal.is_none());

    let mut refresh = input.clone();
    refresh.request_id = "fresh-draft-retry".into();
    refresh.expected_draft_revision = edited.revision;
    refresh.goal = "更新后的要求：只修左眼，不触碰头发或材质。".into();
    refresh.acceptance = "保留五视图轮廓，不引入外部素材。".into();
    let current = service.start(f.runtime.clone(), &refresh)?;
    assert_ne!(current.id, obsolete.id);
    fake::wait_until(|| fixture::session(&f.runtime).unwrap().status == Status::Proposed).await;
    service.shutdown().await?;
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    fake::assert_closed(output.path())?;
    let transcript = fake::transcript(output.path())?;
    let turns: Vec<_> = transcript
        .iter()
        .filter(|frame| frame["method"] == "turn/start")
        .collect();
    assert_eq!(turns.len(), 1);
    let prompt: Value =
        serde_json::from_str(turns[0]["params"]["input"][0]["text"].as_str().unwrap())?;
    assert_eq!(prompt["goal"], refresh.goal);
    assert_eq!(prompt["acceptance"], refresh.acceptance);
    assert_eq!(prompt["draft"], serde_json::to_value(&edited.plan)?);
    // The old request still returns its preserved closure/answer receipt and
    // does not launch a second model, even after the active head changed.
    assert_eq!(service.start(f.runtime.clone(), &input)?, obsolete);
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    Ok(())
}

#[tokio::test]
async fn plan_changed_after_preparation_drops_launch_without_opening_a_process() -> Result<()> {
    let f = Fixture::new()?;
    let round_key = RoundKey::from(&planning::start(&f.runtime, &fixture::input())?.session);
    let output = tempfile::tempdir()?;
    let prompt = round::context(&f.runtime, &round_key)?;
    let launch = fake::launch(output.path(), "proposal", prompt)?;
    let scratch = launch.cwd.clone();
    let other = owner_draft(&f, "parallel-draft")?;
    object_tasks::commit(
        &f.runtime,
        &object_tasks::CommitRequest {
            project_id: "project-1".into(),
            request_id: "accept-other-plan".into(),
            draft_id: other.id,
            expected_draft_revision: other.revision,
            expected_plan_revision: 0,
        },
    )?;
    let before = fixture::session(&f.runtime)?;
    assert_eq!(before.status, Status::Running);
    let (_stop, stopped) = watch::channel(false);
    assert_eq!(
        executor::run(&f.runtime, &round_key, launch, stopped, &fake::notify())
            .await
            .unwrap_err(),
        "OBJECT_TASK_PLAN_REVISION_CONFLICT"
    );
    assert!(!output.path().join("lease").exists());
    assert!(!scratch.exists());
    assert_eq!(fixture::session(&f.runtime)?, before);
    assert_eq!(f.count("object_task")?, 1);
    Ok(())
}

#[tokio::test]
async fn draft_changed_after_thread_bind_does_not_start_obsolete_turn() -> Result<()> {
    obsolete_after_thread_bind("main", "OBJECT_TASK_DRAFT_REVISION_CONFLICT").await
}

#[tokio::test]
async fn plan_changed_after_thread_bind_does_not_start_obsolete_turn() -> Result<()> {
    obsolete_after_thread_bind("parallel-draft", "OBJECT_TASK_PLAN_REVISION_CONFLICT").await
}

async fn obsolete_after_thread_bind(edited_draft: &'static str, error: &str) -> Result<()> {
    let f = Arc::new(Fixture::new()?);
    let revisions = Arc::new(Mutex::new(None));
    let notify = {
        let f = f.clone();
        let revisions = revisions.clone();
        Arc::new(move |_: &str| {
            let session = fixture::session(&f.runtime).unwrap();
            let mut revisions = revisions.lock().unwrap();
            if revisions.is_none()
                && session.status == Status::Running
                && session.thread_id.as_deref() == Some("thread")
                && session.turn_id.is_none()
            {
                // A normal owner operation while the app-server is prepared
                // but has not started a turn. Bind owns no lock at notification.
                let edit = owner_draft(&f, edited_draft).unwrap();
                *revisions = Some(if edited_draft == "main" {
                    (edit.revision, edit.plan_revision)
                } else {
                    let receipt = object_tasks::commit(
                        &f.runtime,
                        &object_tasks::CommitRequest {
                            project_id: "project-1".into(),
                            request_id: "commit-during-handshake".into(),
                            draft_id: edit.id,
                            expected_draft_revision: edit.revision,
                            expected_plan_revision: 0,
                        },
                    )
                    .unwrap();
                    (0, receipt.plan_revision)
                });
            }
        })
    };
    let stale = tempfile::tempdir()?;
    let fresh = tempfile::tempdir()?;
    let roots = [stale.path().to_owned(), fresh.path().to_owned()];
    let calls = Arc::new(AtomicUsize::new(0));
    let first_scratch = Arc::new(Mutex::new(None::<std::path::PathBuf>));
    let service = Service::new(
        Arc::new({
            let calls = calls.clone();
            let first_scratch = first_scratch.clone();
            move |runtime, key| {
                let index = calls.fetch_add(1, Ordering::SeqCst);
                let root = roots
                    .get(index)
                    .expect("only two explicit planning requests");
                let launch = fake::launch(root, "proposal", round::context(runtime, key)?)?;
                if index == 0 {
                    *first_scratch.lock().unwrap() = Some(launch.cwd.clone());
                }
                Ok(launch)
            }
        }),
        notify,
        1,
    );
    let initial = fixture::input();
    let before = service.start(f.runtime.clone(), &initial)?;
    fake::wait_until(|| fixture::session(&f.runtime).unwrap().status != Status::Running).await;

    let trace = fake::transcript(stale.path())?;
    assert_eq!(
        trace
            .iter()
            .filter(|rpc| rpc["method"] == "thread/start")
            .count(),
        1
    );
    assert_eq!(
        trace
            .iter()
            .filter(|rpc| rpc["method"] == "turn/start")
            .count(),
        0,
        "{error}: an already obsolete context must not start a paid turn"
    );
    let stale_receipt = fixture::session(&f.runtime)?;
    assert_eq!(stale_receipt.id, before.id);
    assert_eq!(stale_receipt.status, Status::Failed);
    assert_eq!(stale_receipt.error.as_deref(), Some(error));
    assert!(stale_receipt.turn_id.is_none());
    assert!(stale_receipt.proposal.is_none());
    assert_eq!(stale_receipt.decisions, before.decisions);
    fake::assert_closed(stale.path())?;
    assert!(!first_scratch.lock().unwrap().as_ref().unwrap().exists());
    assert_eq!(service.start(f.runtime.clone(), &initial)?, stale_receipt);
    assert_eq!(calls.load(Ordering::SeqCst), 1);

    let (draft_revision, plan_revision) = revisions.lock().unwrap().unwrap();
    let next = StartRequest {
        request_id: "new-round-after-edit".into(),
        expected_draft_revision: draft_revision,
        expected_plan_revision: plan_revision,
        goal: "按更新后的范围，只修左眼。".into(),
        ..initial.clone()
    };
    let current = service.start(f.runtime.clone(), &next)?;
    assert_ne!(current.id, stale_receipt.id);
    let current_context =
        serde_json::to_string(&round::context(&f.runtime, &RoundKey::from(&current))?)?;
    fake::wait_until(|| fixture::session(&f.runtime).unwrap().status == Status::Proposed).await;
    service.shutdown().await?;
    fake::assert_closed(fresh.path())?;
    let trace = fake::transcript(fresh.path())?;
    let thread = trace
        .iter()
        .find(|rpc| rpc["method"] == "thread/start")
        .unwrap();
    assert_eq!(thread["params"]["sandbox"], "read-only");
    assert_eq!(thread["params"]["ephemeral"], true);
    let turns: Vec<_> = trace
        .iter()
        .filter(|rpc| rpc["method"] == "turn/start")
        .collect();
    assert_eq!(turns.len(), 1);
    assert_eq!(
        turns[0]["params"]["input"][0]["text"].as_str(),
        Some(current_context.as_str())
    );
    let receipt = fixture::session(&f.runtime)?;
    assert!(receipt.proposal.is_some());
    assert!(receipt.conflict.is_none());
    assert_eq!(service.start(f.runtime.clone(), &initial)?, stale_receipt);
    assert_eq!(service.start(f.runtime.clone(), &next)?, receipt);
    assert_eq!(calls.load(Ordering::SeqCst), 2);
    assert_eq!(f.count("object_task")?, usize::from(edited_draft != "main"));
    Ok(())
}
