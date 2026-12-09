use super::reconcile_owned_snapshot;
use crate::{files::Files, store::Store};
use anyhow::Result;
use serde_json::{json, Value};
use std::cell::Cell;

#[test]
fn reconciliation_waiting_for_approval_reads_once_and_refreshes_completed_parent() -> Result<()> {
    let home = tempfile::tempdir()?;
    let files = Files::new(home.path().into());
    let mut store = Store::open(home.path())?;
    let mut child = json!({"id":"child","status":"completed","accepted":false});
    let parent = json!({"id":"parent","status":"waitingChildren","projectId":"p",
        "subtaskIds":["child"],"validationVersion":1,"plan":{"summary":"Create a character"}});
    store.put("task", "parent", &parent)?;
    store.put("task", "child", &child)?;
    let baseline = "A".repeat(64 * 1024);
    for index in 0..64 {
        let id = format!("retained-{index}");
        store.put(
            "task",
            &id,
            &json!({"id":id,"status":"completed","baseline":baseline}),
        )?;
    }
    let reads = Cell::new(0);
    let payloads = Cell::new(0);
    let read = |store: &Store| -> Result<Vec<Value>> {
        reads.set(reads.get() + 1);
        let tasks = store.list("task")?;
        payloads.set(payloads.get() + tasks.len());
        Ok(tasks)
    };

    let waiting = reconcile_owned_snapshot(&mut store, &files, true, &read)?;
    assert_eq!(reads.get(), 1);
    assert_eq!(payloads.get(), 66, "one full snapshot instead of two");
    assert!(waiting.contains(&parent));

    child["accepted"] = json!(true);
    store.put("task", "child", &child)?;
    reads.set(0);
    let after = reconcile_owned_snapshot(&mut store, &files, true, &read)?;
    assert_eq!(reads.get(), 2);
    let parent = after.iter().find(|task| task["id"] == "parent").unwrap();
    assert_eq!(parent["status"], "queued");
    assert_eq!(parent["validationOnly"], true);
    assert_eq!(parent["integrationValidation"], true);
    assert_eq!(store.get::<Value>("task", "parent")?.as_ref(), Some(parent));
    Ok(())
}

#[test]
fn reconciliation_keeps_the_gate_and_sees_expanded_children_in_the_current_pass() -> Result<()> {
    let home = tempfile::tempdir()?;
    let files = Files::new(home.path().into());
    let mut store = Store::open(home.path())?;
    let parent = json!({"id":"parent","projectId":"p","status":"waitingChildren",
    "subtaskIds":[], "plan":{"summary":"Create a character","steps":[
        {"title":"Head","prompt":"Sculpt a head","direction":"visual","acceptance":"Geometry produced"},
        {"title":"Review","prompt":"Inspect the head","direction":"review","acceptance":"Geometry reviewed"}
    ]}});
    store.put("task", "parent", &parent)?;
    let reads = Cell::new(0);
    let read = |store: &Store| -> Result<Vec<Value>> {
        reads.set(reads.get() + 1);
        store.list("task")
    };

    assert_eq!(
        reconcile_owned_snapshot(&mut store, &files, false, &read)?,
        vec![parent]
    );
    assert_eq!(reads.get(), 1, "denied work gate only reads");
    reads.set(0);
    let expanded = reconcile_owned_snapshot(&mut store, &files, true, &read)?;
    assert_eq!(reads.get(), 2);
    let parent = expanded.iter().find(|task| task["id"] == "parent").unwrap();
    let ids = parent["subtaskIds"].as_array().unwrap();
    assert_eq!(ids.len(), 2);
    assert_eq!(expanded.len(), 3);
    let first = expanded.iter().find(|task| task["id"] == ids[0]).unwrap();
    let second = expanded.iter().find(|task| task["id"] == ids[1]).unwrap();
    assert_eq!(first["status"], "queued");
    assert_eq!(second["dependsOn"], json!([ids[0]]));
    assert_eq!(store.events("parent")?.len(), 1);

    reads.set(0);
    assert_eq!(
        reconcile_owned_snapshot(&mut store, &files, true, &read)?,
        expanded
    );
    assert_eq!(
        reads.get(),
        1,
        "already expanded plan causes no further reread"
    );
    assert_eq!(store.events("parent")?.len(), 1);
    Ok(())
}

#[test]
fn reconciliation_detects_another_connection_commit_but_not_rollback() -> Result<()> {
    for committed in [false, true] {
        let home = tempfile::tempdir()?;
        let files = Files::new(home.path().into());
        let mut store = Store::open(home.path())?;
        let terminal = json!({"id":"t","status":"failed","projectId":"p"});
        let queued = json!({"id":"t","status":"queued","projectId":"p"});
        store.put("task", "t", &terminal)?;
        let writer = Store::open(home.path())?;
        let local_changes = store.connection.total_changes();
        let reads = Cell::new(0);
        let read = |store: &Store| -> Result<Vec<Value>> {
            let snapshot = store.list("task")?;
            if reads.get() == 0 {
                // Commit after our read, as a separate connection not covered by
                // the scheduler Store mutex. This bypasses no scheduler API.
                let transaction = writer.connection.unchecked_transaction()?;
                transaction.execute(
                    "UPDATE entities SET value=? WHERE kind='task' AND id='t'",
                    [queued.to_string()],
                )?;
                if committed {
                    transaction.commit()?;
                } else {
                    transaction.rollback()?;
                }
            }
            reads.set(reads.get() + 1);
            Ok(snapshot)
        };
        let snapshot = reconcile_owned_snapshot(&mut store, &files, true, read)?;
        assert_eq!(store.connection.total_changes(), local_changes);
        assert_eq!(reads.get(), if committed { 2 } else { 1 });
        assert_eq!(snapshot, vec![if committed { queued } else { terminal }]);
    }
    Ok(())
}
