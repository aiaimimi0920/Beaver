use super::{claim_with_upgrade_gate, Run, State, Storage};
use crate::{
    store::Store,
    validation::{operations, test_support::Fixture},
};
use anyhow::Result;
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    sync::{atomic::AtomicBool, Arc, Mutex},
};

struct Harness {
    state: State,
    _temp: tempfile::TempDir,
}

impl Harness {
    fn new(fixture: Fixture, project_id: Option<&str>) -> Self {
        let store = Arc::new(Mutex::new(fixture.store));
        let files = Arc::new(fixture.files);
        let storage = Storage {
            store: store.clone(),
            files: files.clone(),
            project_id: project_id.map(str::to_owned),
            draining: false,
            work_gate: Default::default(),
        };
        Self {
            state: State {
                store,
                files,
                storage: Arc::new(|_| panic!("claim uses the enumerated store")),
                enumerate: Arc::new(move || Ok(vec![storage.clone()])),
                resolve: Arc::new(|_| panic!("claim must not launch or resolve tools")),
                changed: Arc::new(|| panic!("claim does not emit a progress event")),
                stop: AtomicBool::new(false),
                active: Mutex::new(BTreeMap::new()),
            },
            _temp: fixture._temp,
        }
    }

    fn poll(&self, project: &str, run: &str) -> Result<(Value, Value)> {
        let store = self.state.store.lock().unwrap();
        let before = store.connection.total_changes();
        let list = operations::list(&store, project)?;
        let detail = operations::owned_run(&store, &json!({"projectId":project,"runId":run}))?;
        let public = operations::public_run(&detail)?;
        assert_eq!(
            store.connection.total_changes(),
            before,
            "polls must remain read-only"
        );
        Ok((list, public))
    }
}

fn save_upgrade(store: &Store, id: &str, project: &str, status: &str) -> Result<()> {
    store.put(
        "npr-upgrade",
        id,
        &json!({
            "operationId":id,"createdAt":"2026-12-09T00:00:00Z","projectId":project,"taskId":null,
            "status":status,"changes":[],"transitionalRuntime":"0".repeat(64),
            "runtime":{"schemaVersion":1},"previousProjectNpr":null
        }),
    )
}

fn save_run(
    fixture: &Fixture,
    template: &Run,
    id: &str,
    project: &str,
    index: usize,
    status: &str,
) -> Result<()> {
    let mut run = template.clone();
    run.id = id.into();
    run.project_id = project.into();
    run.created_at = format!("2026-12-09T00:{:02}:{:02}Z", index / 60, index % 60);
    run.phase = status.into();
    run.status = status.into();
    fixture.save(&run)
}

#[test]
fn validation_claim_reuses_discovery_gate_but_checks_live_upgrade_before_claiming() -> Result<()> {
    let fixture = Fixture::project()?;
    let mut template = fixture.run(None)?;
    template.kind = "code".into();
    template.managed = true;
    for index in 0..96 {
        let status = if index >= 94 { "queued" } else { "completed" };
        save_run(
            &fixture,
            &template,
            &format!("run-{index:03}"),
            "p",
            index,
            status,
        )?;
    }
    for index in 0..7 {
        save_upgrade(
            &fixture.store,
            &format!("upgrade-{index}"),
            "p",
            "completed",
        )?;
    }
    let h = Harness::new(fixture, Some("p"));
    let before = h.poll("p", "run-094")?;
    assert_eq!(before.1["status"], "queued");

    let mut calls = 0;
    let denied = claim_with_upgrade_gate(&h.state, "code", |store, project| {
        assert_eq!(project, "p");
        calls += 1;
        if calls == 2 {
            // A new journal is visible to the authoritative gate after the
            // discovery result. The candidate itself is still current.
            save_upgrade(store, "arrived-after-discovery", project, "applying")?;
        }
        crate::workflows::upgrade_blocked(store, project)
    })?;
    assert_eq!(
        calls, 2,
        "96 records need one discovery probe and one final probe"
    );
    assert!(denied.is_none());
    assert!(h.state.active.lock().unwrap().is_empty());
    assert_eq!(h.poll("p", "run-094")?, before);

    h.state
        .store
        .lock()
        .unwrap()
        .remove("npr-upgrade", "arrived-after-discovery")?;
    let mut calls = 0;
    let (run, _, _) = claim_with_upgrade_gate(&h.state, "code", |store, project| {
        calls += 1;
        crate::workflows::upgrade_blocked(store, project)
    })?
    .expect("a fresh pass can claim the oldest run after the gate clears");
    assert_eq!(calls, 2);
    assert_eq!(run.id, "run-094");
    assert_eq!(h.poll("p", "run-094")?.1["status"], "running");
    assert_eq!(h.poll("p", "run-095")?.1["status"], "queued");
    Ok(())
}

#[test]
fn validation_discovery_gate_is_per_legacy_project_in_a_shared_store() -> Result<()> {
    let fixture = Fixture::new()?;
    fixture.store.put(
        "project",
        "q",
        &json!({"id":"q","name":"Other validation project","path":fixture.project}),
    )?;
    let mut template = fixture.run(None)?;
    template.kind = "code".into();
    template.managed = true;
    for (index, (project, run, status)) in [
        ("p", "p-blocked", "queued"),
        ("p", "p-old", "completed"),
        ("q", "q-first", "queued"),
        ("q", "q-second", "queued"),
    ]
    .into_iter()
    .enumerate()
    {
        save_run(&fixture, &template, run, project, index, status)?;
    }
    save_upgrade(&fixture.store, "pending-only-on-p", "p", "applying")?;
    let h = Harness::new(fixture, None);
    let mut calls = BTreeMap::new();
    let (run, _, _) = claim_with_upgrade_gate(&h.state, "code", |store, project| {
        *calls.entry(project.to_owned()).or_insert(0) += 1;
        crate::workflows::upgrade_blocked(store, project)
    })?
    .expect("one blocked project must not stall another project");
    assert_eq!(calls, BTreeMap::from([("p".into(), 1), ("q".into(), 2)]));
    assert_eq!(run.id, "q-first");
    assert_eq!(h.poll("p", "p-blocked")?.1["status"], "queued");
    assert_eq!(h.poll("q", "q-second")?.1["status"], "queued");
    Ok(())
}

#[test]
fn validation_terminal_legacy_history_keeps_gate_errors_and_read_only_visibility() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut template = fixture.run(None)?;
    template.kind = "visual".into();
    template.managed = false;
    save_run(&fixture, &template, "terminal", "p", 0, "completed")?;
    fixture
        .store
        .put("npr-upgrade", "malformed", &json!({"projectId":"p"}))?;
    let expected = crate::workflows::upgrade_blocked(&fixture.store, "p")
        .unwrap_err()
        .to_string();
    let h = Harness::new(fixture, None);
    let before = h.poll("p", "terminal")?;
    let mut calls = 0;
    let result = claim_with_upgrade_gate(&h.state, "code", |store, project| {
        calls += 1;
        crate::workflows::upgrade_blocked(store, project)
    });
    assert_eq!(
        result
            .err()
            .expect("bad legacy gate still fails")
            .to_string(),
        expected
    );
    assert_eq!(calls, 1); // Gate errors precede managed/lane/status checks, as previously.
    assert_eq!(h.poll("p", "terminal")?, before);
    assert!(h.state.active.lock().unwrap().is_empty());

    let mut store = h.state.store.lock().unwrap();
    store.put("validationRun", "malformed-run", &json!({"projectId":"p"}))?;
    let expected = store.list::<Run>("validationRun").unwrap_err().to_string();
    drop(store);
    let result = claim_with_upgrade_gate(&h.state, "code", |_, _| {
        panic!("run decode precedes gate probes")
    });
    assert_eq!(
        result.err().expect("invalid run must fail").to_string(),
        expected
    );
    Ok(())
}

#[test]
fn validation_discovery_preserves_gate_order_and_rejects_late_corrupt_history() -> Result<()> {
    let fixture = Fixture::new()?;
    for project in ["q", "r"] {
        fixture
            .store
            .put("project", project, &json!({"id":project}))?;
    }
    let mut template = fixture.run(None)?;
    template.kind = "code".into();
    template.managed = true;
    let mut malformed = serde_json::to_value(&template)?;
    malformed["snapshot"]["outdated.gd"] = json!(false);
    // The newest rows look eligible, but a much older terminal row still
    // has to parse before any project gate is probed.
    fixture
        .store
        .put("validationRun", "older-damaged", &malformed)?;
    for (project, run, status) in [
        ("p", "a", "queued"),
        ("p", "b", "queued"),
        ("q", "q-terminal", "completed"),
        ("r", "r-terminal", "completed"),
    ] {
        save_run(&fixture, &template, run, project, 0, status)?;
    }
    let expected = fixture
        .store
        .list::<Run>("validationRun")
        .unwrap_err()
        .to_string();
    let h = Harness::new(fixture, None);
    let before = h.state.store.lock().unwrap().connection.total_changes();
    let failed = claim_with_upgrade_gate(&h.state, "code", |_, _| {
        panic!("typed history error must precede all project gates");
    });
    assert_eq!(failed.err().unwrap().to_string(), expected);
    assert_eq!(
        h.state.store.lock().unwrap().connection.total_changes(),
        before
    );
    assert!(h.state.active.lock().unwrap().is_empty());
    h.state
        .store
        .lock()
        .unwrap()
        .remove("validationRun", "older-damaged")?;

    let mut probes = Vec::new();
    let failed = claim_with_upgrade_gate(&h.state, "code", |_, project| {
        probes.push(project.to_owned());
        if project == "q" {
            anyhow::bail!("q terminal gate failed");
        }
        Ok(false)
    });
    assert_eq!(failed.err().unwrap().to_string(), "q terminal gate failed");
    assert_eq!(probes, ["r", "q"]);
    assert!(h.state.active.lock().unwrap().is_empty());

    probes.clear();
    let claim = claim_with_upgrade_gate(&h.state, "code", |store, project| {
        probes.push(project.to_owned());
        crate::workflows::upgrade_blocked(store, project)
    })?
    .expect("oldest queue key");
    assert_eq!(probes, ["r", "q", "p", "p"]);
    assert_eq!(claim.0.id, "a"); // Same timestamp; newer SQL row was b.
    assert_eq!(claim.0.status, "running");
    assert_eq!(h.poll("p", "b")?.1["status"], "queued");
    Ok(())
}
