use super::{interrupt_all, interrupt_task};
use crate::{files::Files, scheduler_runtime::TaskRuntime, store::Store};
use anyhow::Result;
use serde_json::{json, Value};
use std::sync::{Arc, Mutex};

#[test]
fn targeted_interrupt_does_not_read_unrelated_task_payloads() -> Result<()> {
    let home = tempfile::tempdir()?;
    let store = Arc::new(Mutex::new(Store::open(home.path())?));
    let runtime = TaskRuntime::host(store.clone(), Arc::new(Files::new(home.path().into())));
    let target = json!({"id":"target","projectId":"project","status":"queued","goal":"keep this"});
    let pending = json!({"id":"another","projectId":"project","status":"queued"});
    {
        let db = store.lock().unwrap();
        db.put("task", "target", &target)?;
        db.put("task", "another", &pending)?;
        let baseline = "A".repeat(64 * 1024);
        for index in 0..64 {
            let id = format!("historical-{index}");
            db.put(
                "task",
                &id,
                &json!({"id":id,"status":"completed","baseline":baseline}),
            )?;
        }
        let (old_rows, old_bytes): (u64, u64) = db.connection.query_row(
            "SELECT count(*),sum(length(CAST(value AS BLOB))) FROM entities WHERE kind='task'",
            [],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )?;
        assert_eq!(old_rows, 66);
        assert!(old_bytes > 4 * 1024 * 1024);
        assert!(serde_json::to_string(&target)?.len() < 128);
        db.connection.execute(
            "INSERT INTO entities VALUES('task','unrelated-corrupt','{')",
            [],
        )?;
    }

    // Reading even one full-store task list here would fail on the damaged row.
    assert!(interrupt_task(&[runtime.clone()], "target")
        .map_err(anyhow::Error::msg)?
        .is_some());
    let mut interrupted = target;
    interrupted["status"] = json!("interrupted");
    {
        let db = store.lock().unwrap();
        assert_eq!(db.get::<Value>("task", "target")?, Some(interrupted));
        assert_eq!(db.get::<Value>("task", "another")?, Some(pending.clone()));
    }
    // Wide shutdown retains its full-store validation; a targeted read is not a repair.
    assert!(interrupt_all(&[runtime]).is_err());
    assert_eq!(
        store.lock().unwrap().get::<Value>("task", "another")?,
        Some(pending)
    );
    Ok(())
}

#[test]
fn targeted_interrupt_does_not_use_a_malformed_row_as_a_different_identity() -> Result<()> {
    let home = tempfile::tempdir()?;
    let store = Arc::new(Mutex::new(Store::open(home.path())?));
    let runtime = TaskRuntime::host(store.clone(), Arc::new(Files::new(home.path().into())));
    let malformed = json!({"id":"other","projectId":"project","status":"queued"});
    let unselected = json!({"id":"target","projectId":"project","status":"queued"});
    let complete = json!({"id":"done","projectId":"project","status":"completed"});
    {
        let db = store.lock().unwrap();
        db.put("task", "target", &malformed)?;
        db.put("task", "other", &unselected)?;
        db.put("task", "done", &complete)?;
    }
    let local = home.path().join("project");
    let project = TaskRuntime::project(
        "project",
        Arc::new(Mutex::new(Store::open(&local)?)),
        Arc::new(Files::new(local)),
    );
    // A project-owned identity never falls back to its older host copy.
    assert!(interrupt_task(&[runtime.clone(), project], "target")
        .map_err(anyhow::Error::msg)?
        .is_none());
    let result = interrupt_task(&[runtime.clone()], "target");
    assert_eq!(result.err().as_deref(), Some("任务标识不匹配"));
    assert!(interrupt_task(&[runtime], "done")
        .map_err(anyhow::Error::msg)?
        .is_some());
    let db = store.lock().unwrap();
    assert_eq!(db.get::<Value>("task", "target")?, Some(malformed));
    assert_eq!(db.get::<Value>("task", "other")?, Some(unselected));
    assert_eq!(db.get::<Value>("task", "done")?, Some(complete));
    Ok(())
}
