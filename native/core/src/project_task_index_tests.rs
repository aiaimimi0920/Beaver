use super::ProjectStorageRouter;
use crate::{project_storage::ProjectStore, store::Store};
use anyhow::Result;
use rusqlite::{params, Connection};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::{atomic::Ordering, Arc, Mutex},
};

fn task(project: &str, id: &str, status: &str) -> Value {
    json!({"id":id,"projectId":project,"status":status,
        "prompt":"Keep the verified scene and continue at the next step. ".repeat(180)})
}

fn local(parent: &Path, name: &str, project: &str, count: usize) -> Result<PathBuf> {
    let root = parent.join(name);
    fs::create_dir(&root)?;
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    let local = ProjectStore::initialize(&root, project)?;
    local.store().put(
        "project",
        project,
        &json!({"id":project,"path":root,"name":name}),
    )?;
    for i in 0..count {
        let id = format!("{name}-{i:02}");
        local
            .store()
            .put("task", &id, &task(project, &id, "completed"))?;
    }
    Ok(root)
}

fn register(host: &Mutex<Store>, project: &str, root: &Path) -> Result<()> {
    host.lock()
        .unwrap()
        .put("project", project, &json!({"id":project,"path":root}))
}

fn pulse(router: &ProjectStorageRouter, projects: usize) -> Result<()> {
    router.close_unregistered()?;
    assert_eq!(router.open_registered_local()?.len(), projects);
    Ok(())
}

fn rows(router: &ProjectStorageRouter) -> usize {
    router.route_rows_read.load(Ordering::Relaxed)
}

#[test]
fn warm_pulses_skip_unchanged_index_reads_but_refresh_local_and_external_writes() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = local(temp.path(), "game-a", "a", 48)?;
    let other = local(temp.path(), "game-b", "b", 48)?;
    let host = Arc::new(Mutex::new(Store::open(&temp.path().join("host"))?));
    register(&host, "a", &root)?;
    register(&host, "b", &other)?;
    let router = ProjectStorageRouter::new(host);
    pulse(&router, 2)?;
    assert_eq!(rows(&router), 96);
    for _ in 0..16 {
        pulse(&router, 2)?;
    }
    assert_eq!(rows(&router), 96, "no history re-index while idle");
    assert_eq!(router.runtime_for_task("game-b-47")?.project_id(), "b");

    let live = router.runtime_for_project("a")?;
    live.store().lock().unwrap().put(
        "task",
        "new-running",
        &task("a", "new-running", "running"),
    )?;
    assert!(router.runtime_for_task("new-running").is_err());
    pulse(&router, 2)?;
    assert_eq!(rows(&router), 96 + 49);
    let resolved = router.runtime_for_task("new-running")?;
    assert!(Arc::ptr_eq(&live.store(), &resolved.store()));
    assert_eq!(
        resolved
            .store()
            .lock()
            .unwrap()
            .get::<Value>("task", "new-running")?
            .unwrap()["status"],
        "running"
    );

    let external = Connection::open(root.join(".beaver/project.sqlite"))?;
    external.execute_batch("BEGIN IMMEDIATE;")?;
    external.execute(
        "INSERT INTO entities(kind,id,value) VALUES ('task',?,?)",
        params![
            "rolled-back",
            task("a", "rolled-back", "queued").to_string()
        ],
    )?;
    external.execute_batch("ROLLBACK;")?;
    pulse(&router, 2)?;
    assert!(router.runtime_for_task("rolled-back").is_err());
    let before_commit = rows(&router);

    external.execute(
        "INSERT INTO entities(kind,id,value) VALUES ('task',?,?)",
        params!["new-remote", task("a", "new-remote", "queued").to_string()],
    )?;
    assert!(router.runtime_for_task("new-remote").is_err());
    pulse(&router, 2)?;
    assert_eq!(rows(&router), before_commit + 50);
    assert_eq!(router.runtime_for_task("new-remote")?.project_id(), "a");
    pulse(&router, 2)?;
    assert_eq!(rows(&router), before_commit + 50);

    external.execute(
        "DELETE FROM entities WHERE kind='task' AND id='new-remote'",
        [],
    )?;
    assert!(
        router.runtime_for_task("new-remote").is_err(),
        "locator re-reads the durable row before refresh"
    );
    pulse(&router, 2)?;
    assert!(router
        .task_projects
        .lock()
        .unwrap()
        .get("new-remote")
        .is_none());
    Ok(())
}

#[test]
fn warmer_index_still_fails_closed_on_external_malformed_task() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = local(temp.path(), "game", "p", 1)?;
    let host = Arc::new(Mutex::new(Store::open(&temp.path().join("host"))?));
    register(&host, "p", &root)?;
    let router = ProjectStorageRouter::new(host);
    pulse(&router, 1)?;
    pulse(&router, 1)?;
    let external = Connection::open(root.join(".beaver/project.sqlite"))?;
    external.execute(
        "UPDATE entities SET value=? WHERE kind='task' AND id='game-00'",
        ["not json"],
    )?;
    assert!(router.open_registered("p").is_err());
    assert!(router.runtime_for_task("game-00").is_err());
    external.execute(
        "UPDATE entities SET value=? WHERE kind='task' AND id='game-00'",
        [task("foreign", "game-00", "completed").to_string()],
    )?;
    let error = router.open_registered("p").err().unwrap();
    assert!(error.to_string().contains("任务项目归属与路由不一致"));
    external.execute(
        "UPDATE entities SET value=? WHERE kind='task' AND id='game-00'",
        [task("p", "game-00", "completed").to_string()],
    )?;
    pulse(&router, 1)?;
    assert_eq!(router.runtime_for_task("game-00")?.project_id(), "p");
    Ok(())
}

#[test]
fn direct_index_insertion_and_reassociation_do_not_reuse_a_stale_stamp() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = local(temp.path(), "old", "p", 1)?;
    let replacement = local(temp.path(), "new", "p", 1)?;
    let host_root = temp.path().join("host");
    let host = Arc::new(Mutex::new(Store::open(&host_root)?));
    register(&host, "p", &root)?;
    let router = ProjectStorageRouter::new(host.clone());
    let live = router.open_registered("p")?;
    assert_eq!(rows(&router), 1);

    // A delayed indexing caller can supply an old record after it was removed.
    // The durable transition still cannot resolve, and the next full pulse clears it.
    router.index_task(&task("p", "retired-route", "completed"))?;
    assert!(router
        .task_projects
        .lock()
        .unwrap()
        .get("retired-route")
        .is_some());
    assert!(router.runtime_for_task("retired-route").is_err());
    pulse(&router, 1)?;
    assert_eq!(rows(&router), 2);
    assert!(router
        .task_projects
        .lock()
        .unwrap()
        .get("retired-route")
        .is_none());

    register(&host, "p", &temp.path().join("missing"))?;
    let stale = router.open_registered("p")?;
    assert!(Arc::ptr_eq(&live.store(), &stale.store()));
    assert_eq!(rows(&router), 2);
    register(&host, "p", &replacement)?;
    assert!(
        router.open_registered("p").is_err(),
        "the host path check still precedes reuse"
    );
    register(&host, "p", &root)?;
    assert!(router
        .reassociate("p", root.to_str().unwrap(), &replacement, &host_root)
        .is_err());
    let old_store = Arc::downgrade(&live.store());
    drop(stale);
    drop(live);
    router.reassociate("p", root.to_str().unwrap(), &replacement, &host_root)?;
    assert!(
        old_store.upgrade().is_none(),
        "checkpoint stamp owns no storage handle"
    );
    assert!(router.runtime_for_task("old-00").is_err());
    pulse(&router, 1)?;
    assert_eq!(rows(&router), 3);
    let current = router.runtime_for_task("new-00")?;
    assert!(!std::sync::Weak::ptr_eq(
        &old_store,
        &Arc::downgrade(&current.store())
    ));
    drop(current);
    router.close("p")?;
    assert!(router.runtime_for_task("new-00").is_err());
    pulse(&router, 1)?;
    assert_eq!(
        rows(&router),
        4,
        "a closed and reopened runtime must validate again"
    );
    Ok(())
}
