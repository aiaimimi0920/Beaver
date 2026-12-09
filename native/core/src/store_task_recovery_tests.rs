use super::*;
use rusqlite::types::Value as SqlValue;
use serde_json::json;

fn insert(store: &Store, id: &str, raw: &str) -> Result<()> {
    store.connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES('task',?,?)",
        params![id, raw],
    )?;
    Ok(())
}

fn rows(store: &Store) -> Result<Vec<(String, SqlValue)>> {
    let mut statement = store
        .connection
        .prepare("SELECT id,value FROM entities WHERE kind='task' ORDER BY id")?;
    let values = statement
        .query_map([], |row| Ok((row.get(0)?, row.get(1)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(values)
}

#[test]
fn task_recovery_preserves_untouched_bytes_and_exact_status_transitions() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let mut store = Store::open(temp.path())?;
    let running =
        r#"{ "id":"embedded", "status":"running", "revision":17, "future":{"keep":[2,true]}}"#;
    let queued = r#"{ "id":"queued", "status":"queued", "revision":5}"#;
    let waiting =
        r#"{ "status":"waitingChildren", "id":"waiting", "revision":9, "planPaused":false}"#;
    let completed = r#"{ "revision":3, "id":"completed", "status":"completed" }"#;
    let unknown = r#"{ "id":"unknown", "revision":7, "status":"future-status" }"#;
    for (id, text) in [
        ("completed", completed),
        ("queued", queued),
        ("running-key", running),
        ("unknown", unknown),
        ("waiting", waiting),
    ] {
        insert(&store, id, text)?;
    }
    assert_eq!(store.recover_tasks()?, 2);
    let interrupt = "应用退出或执行进程中断，可继续已有任务。";
    let saved_running = json!({
        "id":"embedded","status":"interrupted","revision":17,"future":{"keep":[2,true]},"error":interrupt
    })
    .to_string();
    let saved_queued =
        json!({"id":"queued","status":"interrupted","revision":5,"error":interrupt}).to_string();
    let saved_waiting =
        json!({"status":"waitingChildren","id":"waiting","revision":9,"planPaused":true})
            .to_string();
    let expected = [
        ("completed", completed),
        ("queued", &saved_queued),
        ("running-key", &saved_running),
        ("unknown", unknown),
        ("waiting", &saved_waiting),
    ]
    .map(|(key, value)| (key.to_owned(), SqlValue::Text(value.to_owned())));
    assert_eq!(rows(&store)?, expected);
    assert_eq!(store.recover_tasks()?, 0);
    assert_eq!(rows(&store)?, expected);
    Ok(())
}

#[test]
fn task_recovery_keeps_sql_and_update_error_priority_with_full_rollback() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let mut store = Store::open(temp.path())?;
    insert(
        &store,
        "0-running",
        r#"{ "status":"running", "revision":1 }"#,
    )?;
    insert(
        &store,
        "1-waiting",
        r#"{ "status":"waitingChildren", "planPaused":false }"#,
    )?;
    insert(&store, "2-malformed", "{")?;
    store.connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES('task','3-invalid-sql-type',?)",
        params![vec![0_u8]],
    )?;
    store.connection.execute_batch(
        "CREATE TRIGGER test_recovery_denied BEFORE UPDATE ON entities
         WHEN OLD.kind='task' AND OLD.id='0-running' BEGIN
           SELECT RAISE(ABORT, 'fixture rejected task update');
         END;",
    )?;
    let before = rows(&store)?;
    let error = store.recover_tasks().unwrap_err();
    assert!(matches!(
        error.downcast_ref::<rusqlite::Error>(),
        Some(rusqlite::Error::InvalidColumnType(..))
    ));
    assert_eq!(rows(&store)?, before);

    store.remove("task", "3-invalid-sql-type")?;
    let before = rows(&store)?;
    let error = store.recover_tasks().unwrap_err();
    assert_eq!(error.to_string(), "fixture rejected task update");
    assert_eq!(rows(&store)?, before);

    store
        .connection
        .execute_batch("DROP TRIGGER test_recovery_denied;")?;
    let error = store.recover_tasks().unwrap_err();
    assert!(error.downcast_ref::<serde_json::Error>().unwrap().is_eof());
    assert_eq!(rows(&store)?, before);
    Ok(())
}
