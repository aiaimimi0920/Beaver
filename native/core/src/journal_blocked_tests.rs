use super::*;

fn operation(id: &str, project: &str, state: OperationState) -> FileOperation {
    FileOperation {
        id: id.into(),
        project_id: project.into(),
        task_id: "task".into(),
        kind: OperationKind::Merge,
        state,
        changes: vec![],
        task_after: json!({"id":"task","status":"completed"}),
    }
}

fn fixture() -> Result<(tempfile::TempDir, Store, Files)> {
    let temp = tempfile::tempdir()?;
    let store = Store::open(temp.path())?;
    let files = Files::new(temp.path().to_owned());
    Ok((temp, store, files))
}

#[test]
fn operation_blocker_enforces_exact_project_and_states() -> Result<()> {
    let (_temp, mut store, files) = fixture()?;
    assert!(!Journal::new(&mut store, &files).blocked("p")?);
    for (id, project, state) in [
        ("complete", "p", OperationState::Complete),
        ("aborted", "p", OperationState::Aborted),
        ("foreign", "other", OperationState::Applying),
    ] {
        store.put("operation", id, &operation(id, project, state))?;
    }
    assert!(!Journal::new(&mut store, &files).blocked("p")?);
    assert!(Journal::new(&mut store, &files).blocked("other")?);
    for state in [OperationState::Applying, OperationState::Aborting] {
        store.put("operation", "current", &operation("current", "p", state))?;
        let before = store.list_with_ids::<Value>("operation")?;
        let mut journal = Journal::new(&mut store, &files);
        assert!(journal.blocked("p")?);
        let error = journal
            .apply("p", vec![], Value::Null, OperationKind::Merge)
            .unwrap_err();
        assert!(error.to_string().contains("项目有尚未恢复的文件操作"));
        assert_eq!(store.list_with_ids::<Value>("operation")?, before);
    }
    Ok(())
}

#[test]
fn operation_blocker_scans_full_typed_history_after_match() -> Result<()> {
    let (_temp, mut store, files) = fixture()?;
    store.put(
        "operation",
        "old-damaged",
        &json!({"id":"invalid","projectId":"other"}),
    )?;
    store.put(
        "operation",
        "new-blocking",
        &operation("new-blocking", "p", OperationState::Applying),
    )?;
    let error = Journal::new(&mut store, &files).blocked("p").unwrap_err();
    assert!(error.to_string().contains("missing field"));

    store.connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES('operation','wrong-value',?)",
        [vec![65u8]],
    )?;
    let error = Journal::new(&mut store, &files).blocked("p").unwrap_err();
    assert!(error.to_string().contains("Blob at index: 1"));
    store.connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES('operation',?,'{}')",
        [vec![66u8]],
    )?;
    let error = Journal::new(&mut store, &files).blocked("p").unwrap_err();
    assert!(error.to_string().contains("Blob at index: 0"));
    Ok(())
}

#[test]
fn operation_blocker_preserves_upstream_short_circuits() -> Result<()> {
    let (_temp, mut store, files) = fixture()?;
    store.connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES('operation','bad-key',?)",
        [vec![65u8]],
    )?;
    store.connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES('object_publication','invalid','not-json')",
        [],
    )?;
    store.put("npr-upgrade", "current", &json!({
        "operationId":"current","createdAt":"2026-12-09T00:00:00Z","projectId":"p",
        "status":"applying","changes":[],"transitionalRuntime":"","runtime":null,"previousProjectNpr":null
    }))?;
    assert!(Journal::new(&mut store, &files).blocked("p")?);
    store.remove("npr-upgrade", "current")?;
    let error = Journal::new(&mut store, &files).blocked("p").unwrap_err();
    assert!(error.to_string().contains("expected ident"));
    store.remove("object_publication", "invalid")?;
    let error = Journal::new(&mut store, &files).blocked("p").unwrap_err();
    assert!(error.to_string().contains("Blob at index: 1"));
    Ok(())
}
