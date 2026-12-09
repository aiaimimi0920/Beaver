use super::{build_run, get, recover, Run};
use crate::{
    files::Files,
    journal::Journal,
    project_storage::ProjectStore,
    project_storage_router::ProjectStorageRouter,
    store::Store,
    validation::{model::Evidence, operations, test_support::Fixture},
};
use anyhow::Result;
use serde_json::json;
use std::{
    collections::BTreeMap,
    fs,
    path::Path,
    sync::{Arc, Mutex},
};

fn recover_project(store: &mut Store, files: &Files) -> Result<()> {
    Journal::new(store, files).recover()?;
    store.recover_tasks()?;
    recover(store)
}

fn register(host: &Store, root: &Path, id: &str) -> Result<()> {
    fs::create_dir(root)?;
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    let local = ProjectStore::initialize(root, id)?;
    let record = json!({"id":id,"path":root});
    local.store().put("project", id, &record)?;
    host.put("project", id, &record)
}

fn simulated_run(store: &Store, project: &str, status: &str, phase: &str) -> Result<Run> {
    let mut run = build_run(store, project, BTreeMap::new(), None, None, None)?;
    run.kind = "objectPreview".into();
    run.managed = true;
    run.status = status.into();
    run.phase = phase.into();
    store.put("validationRun", &run.id, &run)?;
    Ok(run)
}

#[test]
fn reopened_project_settles_visual_phase_and_preserves_other_runtime_and_artifact() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let host = Arc::new(Mutex::new(Store::open(&temp.path().join("host"))?));
    register(&host.lock().unwrap(), &temp.path().join("a"), "a")?;
    register(&host.lock().unwrap(), &temp.path().join("b"), "b")?;
    let router = ProjectStorageRouter::new(host);
    let a = router.open_registered_with("a", recover_project)?;
    let b = router.open_registered_with("b", recover_project)?;
    let b_run = simulated_run(&b.store().lock().unwrap(), "b", "running", "capturing")?;
    let queued = simulated_run(&a.store().lock().unwrap(), "a", "queued", "queued")?;
    let completed = simulated_run(&a.store().lock().unwrap(), "a", "completed", "completed")?;
    let mut active = simulated_run(&a.store().lock().unwrap(), "a", "running", "encoding")?;
    active.log = "retained partial capture".into();
    active.completed_steps = 1;
    let directory = a.files().validation_evidence(&active.id)?;
    fs::create_dir_all(&directory)?;
    let path = directory.join("capture.png");
    image::RgbImage::from_pixel(2, 2, image::Rgb([12, 85, 160])).save(&path)?;
    let digest = crate::files::file_hash(&path)?.unwrap();
    active.evidence.push(Evidence {
        id: "partial".into(),
        file: "capture.png".into(),
        sha256: digest.clone(),
        kind: "image".into(),
        point: "before".into(),
        start: 0.0,
        end: 0.0,
        references: vec![],
        state: json!({}),
    });
    a.store()
        .lock()
        .unwrap()
        .put("validationRun", &active.id, &active)?;
    drop(a);
    router.close("a")?;

    let reopened = router.open_registered_with("a", recover_project)?;
    let handle = reopened.store();
    let store = handle.lock().unwrap();
    for old in [&queued, &active] {
        let result: Run = get(&store, "validationRun", &old.id)?;
        let mut expected = old.clone();
        expected.status = "interrupted".into();
        expected.phase = "interrupted".into();
        expected.verdict = "needsReview".into();
        assert!(result.finished_at.is_some());
        assert!(result.error.as_deref().unwrap().contains("rerun"));
        expected.error.clone_from(&result.error);
        expected.finished_at.clone_from(&result.finished_at);
        assert_eq!(
            serde_json::to_value(result)?,
            serde_json::to_value(expected)?
        );
    }
    assert_eq!(crate::files::file_hash(&path)?, Some(digest));
    let unchanged: Run = get(&store, "validationRun", &completed.id)?;
    assert_eq!(
        serde_json::to_value(unchanged)?,
        serde_json::to_value(completed)?
    );
    let writes = store.connection.total_changes();
    recover(&store)?;
    assert_eq!(store.connection.total_changes(), writes);
    drop(store);
    let untouched: Run = get(&b.store().lock().unwrap(), "validationRun", &b_run.id)?;
    assert_eq!(
        serde_json::to_value(untouched)?,
        serde_json::to_value(b_run)?
    );
    Ok(())
}

#[test]
fn legacy_interrupted_phase_projects_cleanly_without_mutating_history() -> Result<()> {
    let fixture = Fixture::project()?;
    let legacy = simulated_run(&fixture.store, "p", "interrupted", "capturing")?;
    let running = simulated_run(&fixture.store, "p", "running", "encoding")?;
    let changes = fixture.store.connection.total_changes();
    let legacy_public = operations::public_run(&legacy)?;
    assert_eq!(legacy_public["phase"], "interrupted");
    assert_eq!(operations::public_run(&running)?["phase"], "encoding");
    let saved: Run = get(&fixture.store, "validationRun", &legacy.id)?;
    assert_eq!(serde_json::to_value(saved)?, serde_json::to_value(legacy)?);
    assert_eq!(fixture.store.connection.total_changes(), changes);
    Ok(())
}
