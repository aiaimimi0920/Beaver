use super::*;
use anyhow::Result;

#[test]
fn removed_registration_cannot_claim_a_previously_selected_host_task() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let mut store = Store::open(temp.path())?;
    let task = json!({"id":"t","projectId":"p","status":"queued"});
    store.put("project", "p", &json!({"id":"p"}))?;
    store.put("task", "t", &task)?;
    assert_eq!(
        revalidate_claims(&store, &RuntimeOwner::Host, vec![task.clone()])?,
        vec![task.clone()]
    );
    store.remove("project", "p")?;
    let selected = revalidate_claims(&store, &RuntimeOwner::Host, vec![task.clone()])?;
    assert!(prepare_claims(&mut store, &Files::new(temp.path().into()), selected)?.is_empty());
    assert_eq!(store.get::<Value>("task", "t")?, Some(task));
    Ok(())
}

#[test]
fn claim_rechecks_status_owner_and_dependencies_after_selection() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let store = Store::open(temp.path())?;
    store.put("project", "p", &json!({"id":"p"}))?;
    let snapshot = json!({"id":"t","projectId":"p","status":"queued"});
    for current in [
        json!({"id":"t","projectId":"p","status":"interrupted"}),
        json!({"id":"t","projectId":"other","status":"queued"}),
        json!({"id":"t","projectId":"p","status":"queued","waitingDelivery":"delivery"}),
        json!({"id":"t","projectId":"p","status":"queued","dependsOn":["unfinished"]}),
        json!({"id":"t","projectId":"p","status":"queued","migrationRetained":true}),
    ] {
        store.put("task", "t", &current)?;
        assert!(revalidate_claims(&store, &RuntimeOwner::Host, vec![snapshot.clone()])?.is_empty());
        assert_eq!(store.get::<Value>("task", "t")?, Some(current));
    }
    store.remove("task", "t")?;
    assert!(revalidate_claims(&store, &RuntimeOwner::Host, vec![snapshot.clone()])?.is_empty());
    let mut current = snapshot.clone();
    current["text"] = json!("updated request");
    store.put("task", "t", &current)?;
    assert_eq!(
        revalidate_claims(&store, &RuntimeOwner::Host, vec![snapshot.clone()])?,
        vec![current]
    );
    assert!(revalidate_claims(
        &store,
        &RuntimeOwner::Project("other".into()),
        vec![snapshot]
    )?
    .is_empty());
    Ok(())
}

#[test]
fn memoized_legacy_selection_keeps_fifo_and_rechecks_durable_approvals() -> Result<()> {
    use std::sync::Mutex;

    let temp = tempfile::tempdir()?;
    let store = Arc::new(Mutex::new(Store::open(temp.path())?));
    let files = Arc::new(Files::new(temp.path().into()));
    let runtime = [TaskRuntime::host(store.clone(), files)];
    let limit: ParallelLimit = Arc::new(|| Ok(1));
    let next = |approved| json!({"id":"withheld","projectId":"p","status":"completed","accepted":approved});
    {
        let db = store.lock().unwrap();
        db.put("project", "p", &json!({"id":"p"}))?;
        for index in 0..12 {
            let id = format!("blocked-{index:02}");
            db.put(
                "task",
                &id,
                &json!({"id":id,"projectId":"p","status":"queued","workspacePrepared":true,
                    "parentTaskId":"parent","dependsOn":["withheld"]}),
            )?;
        }
        for id in ["ready-first", "ready-later"] {
            db.put(
                "task",
                id,
                &json!({"id":id,"projectId":"p","status":"queued","workspacePrepared":true,
                    "dependsOn":["approved"]}),
            )?;
        }
        db.put(
            "task",
            "parent",
            &json!({"id":"parent","projectId":"p","status":"waitingChildren",
                "subtaskIds":["blocked-00"]}),
        )?;
        db.put("task", "withheld", &next(false))?;
        for index in 0..72 {
            let id = format!("history-{index:02}");
            db.put(
                "task",
                &id,
                &json!({"id":id,"projectId":"p","status":"completed","accepted":true}),
            )?;
        }
        db.put(
            "task",
            "approved",
            &json!({"id":"approved","projectId":"p","status":"completed","accepted":true}),
        )?;
    }
    let first = claim_batch(&runtime, &[], &limit, false).map_err(anyhow::Error::msg)?;
    assert_eq!(first.legacy.len(), 1);
    assert_eq!(first.legacy[0].task["id"], "ready-first");
    {
        let db = store.lock().unwrap();
        let queued = db.get::<Value>("task", "blocked-00")?.unwrap();
        assert_eq!(queued["status"], "queued");
        assert_eq!(
            db.get::<Value>("task", "ready-later")?.unwrap()["status"],
            "queued"
        );
        db.put(
            "task",
            "ready-first",
            &json!({"id":"ready-first","projectId":"p","status":"completed","accepted":true}),
        )?;
        db.put("task", "withheld", &next(true))?;
        let rows = db.list::<Value>("task")?;
        let mut preview = crate::task_plan::SnapshotEligibility::new(&rows);
        assert!(preview.eligible(&queued));
        db.put("task", "withheld", &next(false))?;
        // The same immutable preview still shows only its own snapshot, but
        // it is never consulted by the fresh read under the claim permit.
        assert!(preview.eligible(&queued));
        drop(preview);
        assert!(revalidate_claims(&db, &RuntimeOwner::Host, vec![queued])?.is_empty());
        db.put("task", "withheld", &next(true))?;
    }
    let next = claim_batch(&runtime, &[], &limit, false).map_err(anyhow::Error::msg)?;
    assert_eq!(next.legacy.len(), 1);
    assert_eq!(next.legacy[0].task["id"], "blocked-00");
    Ok(())
}
