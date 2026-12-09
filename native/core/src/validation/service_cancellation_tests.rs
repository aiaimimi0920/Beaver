use super::{repository, Service, Storage};
use crate::{
    project_runtime::ProjectRuntime, project_storage::ProjectStore,
    project_storage_router::ProjectStorageRouter, store::Store, validation::model::Run,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    fs,
    path::Path,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
};

#[derive(Debug)]
struct Notice {
    phases: BTreeMap<String, (String, String)>,
    receipts: usize,
}

struct Fixture {
    service: Service,
    primary: ProjectRuntime,
    peer: ProjectRuntime,
    notifications: Arc<Mutex<Vec<Notice>>>,
    _temp: tempfile::TempDir,
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let host = Arc::new(Mutex::new(Store::open(&temp.path().join("host"))?));
        register(&host.lock().unwrap(), &temp.path().join("p"), "p")?;
        register(&host.lock().unwrap(), &temp.path().join("q"), "q")?;
        let router = Arc::new(ProjectStorageRouter::new(host.clone()));
        let primary = router.open_registered("p")?;
        let peer = router.open_registered("q")?;
        let notifications = Arc::<Mutex<Vec<Notice>>>::default();
        let changed = {
            let router = router.clone();
            let notifications = notifications.clone();
            let primary = primary.clone();
            move || {
                let handle = primary.store();
                let (phases, receipts) = {
                    // Bound the regression failure rather than deadlocking an
                    // old implementation before the real reentrant refresh.
                    let store = handle.try_lock().expect("cancel must release its Store");
                    let phases = store
                        .list::<Run>("validationRun")
                        .unwrap()
                        .into_iter()
                        .map(|run| (run.id, (run.status, run.phase)))
                        .collect();
                    let receipts = store.list::<Value>("validationRequest").unwrap().len();
                    (phases, receipts)
                };
                for runtime in router.runtimes().unwrap() {
                    let refreshed = router.open_registered(runtime.project_id()).unwrap();
                    assert!(Arc::ptr_eq(&runtime.store(), &refreshed.store()));
                }
                notifications
                    .lock()
                    .unwrap()
                    .push(Notice { phases, receipts });
            }
        };
        let resolve_storage = move |project: &str| {
            let runtime = router.runtime_for_project(project)?;
            Ok(Storage {
                store: runtime.store(),
                files: runtime.files(),
                project_id: Some(runtime.project_id().into()),
                draining: false,
                work_gate: router.work_gate(project),
            })
        };
        let service = Service::start_with_routing(
            host,
            primary.files(),
            Arc::new(resolve_storage),
            Arc::new(|| Ok(vec![])),
            Arc::new(|_| panic!("cancellation fixture must not launch a renderer")),
            Arc::new(changed),
        )?;
        Ok(Self {
            service,
            primary,
            peer,
            notifications,
            _temp: temp,
        })
    }
}

fn register(host: &Store, root: &Path, id: &str) -> Result<()> {
    fs::create_dir(root)?;
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    let owner = ProjectStore::initialize(root, id)?;
    let record = json!({"id":id,"path":root});
    owner.store().put("project", id, &record)?;
    host.put("project", id, &record)
}

fn run(runtime: &ProjectRuntime, status: &str, phase: &str) -> Result<Run> {
    let handle = runtime.store();
    let store = handle.lock().unwrap();
    let mut run = repository::build_run(
        &store,
        runtime.project_id(),
        BTreeMap::new(),
        None,
        None,
        None,
    )?;
    run.kind = "objectPreview".into();
    run.managed = true;
    run.status = status.into();
    run.phase = phase.into();
    if status == "completed" {
        run.finished_at = Some(repository::now());
        run.log = "frozen scene finished before cancellation".into();
    }
    store.put("validationRun", &run.id, &run)?;
    Ok(run)
}

fn input(project: &str, run_id: &str, request: &str) -> Value {
    json!({"projectId":project,"runId":run_id,"requestId":request})
}

#[test]
fn queued_cancel_reenters_live_project_router_after_commit_and_replays_without_notices(
) -> Result<()> {
    let f = Fixture::new()?;
    let queued = run(&f.primary, "queued", "queued")?;
    let untouched = run(&f.peer, "queued", "queued")?;
    let wrong = input("q", &queued.id, "wrong-project");
    assert!(f.service.cancel(&wrong).is_err());
    assert!(f.notifications.lock().unwrap().is_empty());

    let request = input("p", &queued.id, "queued-cancel");
    let receipt = f.service.cancel(&request)?;
    assert_eq!(receipt, json!({"runId":queued.id}));
    for _ in 0..40 {
        assert_eq!(f.service.cancel(&request)?, receipt);
    }
    let notes = f.notifications.lock().unwrap();
    assert_eq!(notes.len(), 1);
    assert_eq!(notes[0].receipts, 1);
    let (status, phase) = notes[0].phases.get(&queued.id).unwrap();
    assert_eq!(
        (status.as_str(), phase.as_str()),
        ("cancelled", "cancelled")
    );
    drop(notes);
    let saved: Run = repository::get(
        &f.peer.store().lock().unwrap(),
        "validationRun",
        &untouched.id,
    )?;
    assert_eq!(
        serde_json::to_value(saved)?,
        serde_json::to_value(untouched)?
    );
    f.service.shutdown()
}

#[test]
fn active_cancel_keeps_worker_owned_status_and_late_cancel_keeps_completed_result() -> Result<()> {
    let f = Fixture::new()?;
    let active = run(&f.primary, "running", "capturing")?;
    let token = Arc::new(AtomicBool::new(false));
    f.service
        .state
        .active
        .lock()
        .unwrap()
        .insert(active.id.clone(), token.clone());
    let request = input("p", &active.id, "active-cancel");
    let receipt = f.service.cancel(&request)?;
    assert!(token.load(Ordering::SeqCst));
    assert_eq!(f.service.cancel(&request)?, receipt);

    let completed = run(&f.primary, "completed", "completed")?;
    let late = input("p", &completed.id, "late-cancel");
    let receipt = f.service.cancel(&late)?;
    assert_eq!(receipt, json!({"runId":completed.id}));
    assert_eq!(f.service.cancel(&late)?, receipt);
    let saved: Run = repository::get(
        &f.primary.store().lock().unwrap(),
        "validationRun",
        &completed.id,
    )?;
    assert_eq!(
        serde_json::to_value(saved)?,
        serde_json::to_value(&completed)?
    );
    let notes = f.notifications.lock().unwrap();
    assert_eq!(notes.len(), 2);
    assert_eq!(notes[0].receipts, 1);
    assert_eq!(notes[1].receipts, 2);
    let (status, phase) = notes[0].phases.get(&active.id).unwrap();
    assert_eq!((status.as_str(), phase.as_str()), ("running", "capturing"));
    let (status, phase) = notes[1].phases.get(&completed.id).unwrap();
    assert_eq!(
        (status.as_str(), phase.as_str()),
        ("completed", "completed")
    );
    drop(notes);
    f.service.shutdown()
}
