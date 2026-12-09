use super::open_registered;
use crate::object_task_planning_runtime;
use anyhow::Result;
use beaver_core::{
    object_task_planning::{
        self as planning, AnswerRequest, RoundKey, Session, SessionRequest, StartRequest, Status,
    },
    object_task_planning_round as round,
    object_task_planning_service::Service,
    project_storage::ProjectStore,
    project_storage_router::ProjectStorageRouter,
    store::Store,
};
use serde_json::{json, Value};
use std::{
    fs,
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc, Mutex,
    },
    time::Duration,
};

const PROJECT: &str = "planning-project";

struct Fixture {
    router: ProjectStorageRouter,
    host: Arc<Mutex<Store>>,
    _temp: tempfile::TempDir,
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let root = temp.path().join("project");
        fs::create_dir(&root)?;
        fs::write(root.join("project.godot"), "config_version=5\n")?;
        let data = json!({"id":PROJECT,"path":root});
        let project = ProjectStore::initialize(&root, PROJECT)?;
        project.store().put("project", PROJECT, &data)?;
        drop(project);
        let host = Arc::new(Mutex::new(Store::open(&temp.path().join("host"))?));
        host.lock().unwrap().put("project", PROJECT, &data)?;
        let router = ProjectStorageRouter::new(host.clone());
        Ok(Self {
            router,
            host,
            _temp: temp,
        })
    }
}

fn input(draft: &str) -> StartRequest {
    StartRequest {
        project_id: PROJECT.into(),
        request_id: format!("start-{draft}"),
        draft_id: draft.into(),
        expected_draft_revision: 0,
        expected_plan_revision: 0,
        goal: "Refine one eye, do not touch materials or hair".into(),
        acceptance: "Preserve all other geometry".into(),
        ask_ratio: 100,
    }
}

fn question() -> Value {
    json!({"questions":[{
        "id":"side","question":"Which eye?","options":[{"label":"Left"},{"label":"Right"}],
        "recommended":"Left","importance":90,"reason":"Preserve the other eye"
    }]})
}

fn call(
    service: &Service,
    router: &ProjectStorageRouter,
    method: &str,
    params: Value,
) -> Result<Session> {
    Ok(serde_json::from_value(object_task_planning_runtime::call(
        service, router, method, params,
    )?)?)
}

fn current(service: &Service, router: &ProjectStorageRouter, draft: &str) -> Result<Session> {
    call(
        service,
        router,
        "objectTaskPlanning.get",
        json!({"projectId":PROJECT,"draftId":draft}),
    )
}

#[test]
fn cold_planning_reopen_interrupts_stale_round_and_preserves_accepted_answers_and_proposal(
) -> Result<()> {
    let f = Fixture::new()?;
    let runtime = open_registered(&f.router, PROJECT)?;
    let request = input("main");
    let started = planning::start(&runtime, &request)?.session;
    round::questions(&runtime, &RoundKey::from(&started), &question())?;
    let waiting = planning::get(&runtime, PROJECT, "main")?.unwrap();
    let answer = AnswerRequest {
        project_id: PROJECT.into(),
        session_id: waiting.id,
        request_id: "confirmed-eye".into(),
        expected_revision: waiting.revision,
        answers: [("side".into(), "Right".into())].into(),
    };
    let answered = planning::answer(&runtime, &answer)?.session;
    let old_key = RoundKey::from(&answered);
    round::bind(&runtime, &old_key, "old-thread", Some("old-turn"))?;
    let before = planning::get(&runtime, PROJECT, "main")?.unwrap();
    assert_eq!(before.status, Status::Running);
    assert_eq!(before.decisions[0].answer, "Right");

    let paused = planning::start(&runtime, &input("waiting"))?.session;
    round::questions(&runtime, &RoundKey::from(&paused), &question())?;
    let paused = planning::get(&runtime, PROJECT, "waiting")?.unwrap();
    assert_eq!(paused.status, Status::AwaitingInput);

    let proposal = planning::start(&runtime, &input("review"))?.session;
    round::propose(
        &runtime,
        &RoundKey::from(&proposal),
        serde_json::from_value(json!({"tasks":[{
            "id":"reviewed-plan","granularity":"coarse","title":"Reviewed scope",
            "prompt":"Keep the head geometry editable", "acceptance":"Editable mesh"
        }]}))?,
    )?;
    let proposal = planning::get(&runtime, PROJECT, "review")?.unwrap();
    assert_eq!(proposal.status, Status::Proposed);
    drop(runtime);
    f.router.close(PROJECT)?;

    let current_host = ProjectStorageRouter::new(f.host.clone());
    let calls = Arc::new(AtomicUsize::new(0));
    let launched = calls.clone();
    let service = Service::new(
        Arc::new(move |_, _| {
            launched.fetch_add(1, Ordering::SeqCst);
            anyhow::bail!("unexpected planner factory")
        }),
        Arc::new(|_| {}),
        1,
    );
    let after = current(&service, &current_host, "main")?;
    assert_eq!(after.status, Status::Interrupted);
    assert_eq!(after.revision, before.revision + 1);
    assert!(after.error.as_deref().is_some_and(|text| !text.is_empty()));
    let mut unchanged = after.clone();
    unchanged.status = before.status.clone();
    unchanged.error = before.error.clone();
    unchanged.revision = before.revision;
    assert_eq!(unchanged, before);
    assert_eq!(current(&service, &current_host, "waiting")?, paused);
    assert_eq!(current(&service, &current_host, "review")?, proposal);
    assert_eq!(
        call(
            &service,
            &current_host,
            "objectTaskPlanning.start",
            serde_json::to_value(&request)?
        )?,
        after
    );
    assert_eq!(
        call(
            &service,
            &current_host,
            "objectTaskPlanning.answer",
            serde_json::to_value(&answer)?
        )?,
        after
    );
    let reopened = open_registered(&current_host, PROJECT)?;
    assert!(round::context(&reopened, &old_key).is_err());
    drop(reopened);
    current_host.close(PROJECT)?;
    assert_eq!(current(&service, &current_host, "main")?, after);
    assert_eq!(calls.load(Ordering::SeqCst), 0);
    Ok(())
}

#[tokio::test]
async fn repeated_open_never_interrupts_a_round_owned_by_the_current_service() -> Result<()> {
    let f = Fixture::new()?;
    let ready = Arc::new(tokio::sync::Notify::new());
    let entered = ready.clone();
    let (resume, hold) = std::sync::mpsc::channel();
    let hold = Mutex::new(hold);
    let service = Service::new(
        Arc::new(move |_, _| {
            entered.notify_one();
            hold.lock().unwrap().recv_timeout(Duration::from_secs(10))?;
            anyhow::bail!("fixture does not launch a model process")
        }),
        Arc::new(|_| {}),
        1,
    );
    let started = call(
        &service,
        &f.router,
        "objectTaskPlanning.start",
        serde_json::to_value(input("main"))?,
    )?;
    tokio::time::timeout(Duration::from_secs(5), ready.notified()).await?;
    assert_eq!(started.status, Status::Running);
    assert_eq!(current(&service, &f.router, "main")?, started);
    assert!(f.router.close(PROJECT).is_err());
    let other = ProjectStorageRouter::new(f.host.clone());
    assert!(open_registered(&other, PROJECT).is_err());
    assert_eq!(current(&service, &f.router, "main")?, started);
    resume.send(())?;
    service.shutdown().await?;
    Ok(())
}

#[tokio::test]
async fn draining_unregistration_blocks_only_fresh_planning_rounds() -> Result<()> {
    use std::sync::atomic::AtomicBool;

    let f = Fixture::new()?;
    let runtime = open_registered(&f.router, PROJECT)?;
    let registered: Value = f.host.lock().unwrap().get("project", PROJECT)?.unwrap();
    let path = registered["path"].as_str().unwrap();

    let waiting = planning::start(&runtime, &input("waiting"))?.session;
    round::questions(&runtime, &RoundKey::from(&waiting), &question())?;
    let waiting = planning::get(&runtime, PROJECT, "waiting")?.unwrap();
    planning::start(&runtime, &input("interrupted"))?;
    let accepted = planning::start(&runtime, &input("accepted-answer"))?.session;
    round::questions(&runtime, &RoundKey::from(&accepted), &question())?;
    let accepted = planning::get(&runtime, PROJECT, "accepted-answer")?.unwrap();
    let old_answer = AnswerRequest {
        project_id: PROJECT.into(),
        session_id: accepted.id,
        request_id: "old-accepted-answer".into(),
        expected_revision: accepted.revision,
        answers: [("side".into(), "Left".into())].into(),
    };
    planning::answer(&runtime, &old_answer)?;
    planning::start(&runtime, &input("old-restart"))?;
    planning::recover(&mut runtime.store().lock().unwrap())?;
    let interrupted = planning::get(&runtime, PROJECT, "interrupted")?.unwrap();
    assert_eq!(waiting.status, Status::AwaitingInput);
    assert_eq!(interrupted.status, Status::Interrupted);
    let resumable = planning::get(&runtime, PROJECT, "old-restart")?.unwrap();
    let old_resume = SessionRequest {
        project_id: PROJECT.into(),
        session_id: resumable.id,
        request_id: "old-resume".into(),
        expected_revision: resumable.revision,
    };
    let resumed = planning::resume(&runtime, &old_resume)?.session;
    round::finish(
        &runtime,
        &RoundKey::from(&resumed),
        Status::Interrupted,
        "test interrupted before registration removal",
    )?;

    let calls = Arc::new(AtomicUsize::new(0));
    let launched = calls.clone();
    let ready = Arc::new(tokio::sync::Notify::new());
    let entered = ready.clone();
    let (release, held) = std::sync::mpsc::channel();
    let held = Mutex::new(held);
    let notify_host_locked = Arc::new(AtomicBool::new(false));
    let observed_lock = notify_host_locked.clone();
    let notifications = AtomicUsize::new(0);
    let host = f.host.clone();
    let service = Service::new(
        Arc::new(move |_, _| {
            if launched.fetch_add(1, Ordering::SeqCst) == 0 {
                entered.notify_one();
                held.lock().unwrap().recv_timeout(Duration::from_secs(5))?;
            }
            anyhow::bail!("offline fixture; no planner process")
        }),
        Arc::new(move |_| {
            if notifications.fetch_add(1, Ordering::SeqCst) == 0 && host.try_lock().is_err() {
                observed_lock.store(true, Ordering::SeqCst);
            }
        }),
        2,
    );
    let original_start = serde_json::to_value(input("admitted"))?;
    let admitted = call(
        &service,
        &f.router,
        "objectTaskPlanning.start",
        original_start.clone(),
    )?;
    tokio::time::timeout(Duration::from_secs(3), ready.notified()).await?;
    assert_eq!(f.router.unregister(PROJECT, path)?["draining"], true);
    assert!(f.router.work_gate(PROJECT).acquire()?.is_none());
    assert_eq!(current(&service, &f.router, "admitted")?, admitted);
    assert_eq!(
        call(
            &service,
            &f.router,
            "objectTaskPlanning.start",
            original_start.clone()
        )?,
        admitted
    );
    for (method, input, draft) in [
        (
            "objectTaskPlanning.answer",
            serde_json::to_value(&old_answer)?,
            "accepted-answer",
        ),
        (
            "objectTaskPlanning.resume",
            serde_json::to_value(&old_resume)?,
            "old-restart",
        ),
    ] {
        assert_eq!(
            call(&service, &f.router, method, input)?,
            current(&service, &f.router, draft)?
        );
    }
    let mut wrong_replay = original_start;
    wrong_replay["goal"] = json!("A different goal");
    let wrong = call(
        &service,
        &f.router,
        "objectTaskPlanning.start",
        wrong_replay,
    )
    .unwrap_err();
    assert_eq!(wrong.to_string(), "OBJECT_PLANNING_REQUEST_ID_REUSED");

    let answer = json!({"projectId":PROJECT,"sessionId":waiting.id,
        "requestId":"answer-after-removal","expectedRevision":waiting.revision,
        "answers":{"side":"Right"}});
    let resume = json!({"projectId":PROJECT,"sessionId":interrupted.id,
        "requestId":"resume-after-removal","expectedRevision":interrupted.revision});
    let receipt_count = || {
        Ok::<_, anyhow::Error>(
            runtime
                .store()
                .lock()
                .unwrap()
                .list::<Value>("object_task_planning_receipt")?
                .len(),
        )
    };
    let saved_count = receipt_count()?;
    for (method, input) in [
        (
            "objectTaskPlanning.start",
            serde_json::to_value(input("new"))?,
        ),
        ("objectTaskPlanning.answer", answer),
        ("objectTaskPlanning.resume", resume),
    ] {
        let error = call(&service, &f.router, method, input)
            .err()
            .unwrap_or_else(|| panic!("{method} admitted a new planning round after unregister"));
        assert_eq!(error.to_string(), "PROJECT_UNAVAILABLE", "{method}");
    }
    assert_eq!(receipt_count()?, saved_count);
    assert!(planning::get(&runtime, PROJECT, "new")?.is_none());
    assert_eq!(current(&service, &f.router, "waiting")?, waiting);
    assert_eq!(current(&service, &f.router, "interrupted")?, interrupted);
    assert_eq!(calls.load(Ordering::SeqCst), 1);

    let cancel = json!({"projectId":PROJECT,"sessionId":waiting.id,
        "requestId":"cancel-draining","expectedRevision":waiting.revision});
    let cancelled = call(
        &service,
        &f.router,
        "objectTaskPlanning.cancel",
        cancel.clone(),
    )?;
    assert_eq!(cancelled.status, Status::Cancelled);
    assert_eq!(
        call(&service, &f.router, "objectTaskPlanning.cancel", cancel)?,
        cancelled
    );

    release.send(())?;
    let finished = tokio::time::timeout(Duration::from_secs(3), async {
        loop {
            let session = current(&service, &f.router, "admitted")?;
            if session.status != Status::Running {
                break Ok::<_, anyhow::Error>(session);
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await??;
    assert_eq!(finished.status, Status::Failed);
    assert_eq!(
        finished.error.as_deref(),
        Some("offline fixture; no planner process")
    );
    assert_eq!(calls.load(Ordering::SeqCst), 1);

    let peer_id = "still-registered";
    let peer_path = f._temp.path().join(peer_id);
    fs::create_dir(&peer_path)?;
    fs::write(peer_path.join("project.godot"), "config_version=5\n")?;
    let peer = ProjectStore::initialize(&peer_path, peer_id)?;
    let entry = json!({"id":peer_id,"path":peer_path});
    peer.store().put("project", peer_id, &entry)?;
    f.host.lock().unwrap().put("project", peer_id, &entry)?;
    drop(peer);
    let mut peer_input = input("ordinary");
    peer_input.project_id = peer_id.into();
    let peer = call(
        &service,
        &f.router,
        "objectTaskPlanning.start",
        serde_json::to_value(peer_input)?,
    )?;
    assert_eq!(peer.status, Status::Running);
    assert_ne!(peer.project_id, admitted.project_id);
    tokio::time::timeout(Duration::from_secs(3), async {
        while calls.load(Ordering::SeqCst) < 2 {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await?;
    service.shutdown().await?;
    assert!(!notify_host_locked.load(Ordering::SeqCst));
    assert_eq!(calls.load(Ordering::SeqCst), 2);
    assert!(runtime
        .store()
        .lock()
        .unwrap()
        .list::<Value>("object_task")?
        .is_empty());
    Ok(())
}
