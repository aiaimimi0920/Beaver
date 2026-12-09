use super::Store;
use anyhow::Result;

#[test]
fn task_event_preserves_utf16_truncation_and_embedded_nul() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let store = Store::open(temp.path())?;
    let ascii = "a".repeat(32_000);
    let one_unit_left = "a".repeat(31_999);
    let bmp = "中".repeat(32_000);
    let full_astral = "🙂".repeat(16_000);
    let cases = [
        ("短内容 🙂 a\0b".to_owned(), "短内容 🙂 a\0b"),
        (format!("{ascii}x"), ascii.as_str()),
        (format!("{one_unit_left}🙂x"), one_unit_left.as_str()),
        (format!("{bmp}x"), bmp.as_str()),
        (format!("{full_astral}x"), full_astral.as_str()),
    ];
    for (index, (input, _)) in cases.iter().enumerate() {
        store.event("task", &index.to_string(), "assistant", input)?;
    }
    let actual = store.events("task")?;
    assert_eq!(actual.len(), cases.len());
    for (index, (event, (_, expected))) in actual.iter().zip(cases).enumerate() {
        assert_eq!(event.time, index.to_string());
        assert_eq!(event.kind, "assistant");
        assert_eq!(event.text, expected);
    }
    assert!(store.events("other")?.is_empty());
    Ok(())
}

#[test]
fn prepared_event_insert_keeps_error_and_rollback_order_and_cursor_scopes() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let store = Store::open(temp.path())?;
    store.event("task", "1", "message", "first")?;
    let first = store.events_window("task", None)?;
    // This changes SQLite's schema after the connection has prepared its insert.
    store.connection.execute_batch(
        "CREATE TRIGGER fail_fixture_event BEFORE INSERT ON events
           WHEN NEW.kind = 'rejectFixture'
           BEGIN SELECT RAISE(ABORT, 'fixture append rejected'); END;",
    )?;
    let error = store.event("task", "2", "rejectFixture", "never stored");
    assert!(matches!(error, Err(error) if error.to_string().contains("fixture append rejected")));
    assert_eq!(store.events("task")?.len(), 1);

    store.connection.execute_batch("BEGIN IMMEDIATE")?;
    store.event("task", "3", "message", "must roll back")?;
    assert_eq!(store.events("task")?.len(), 2);
    store.connection.execute_batch("ROLLBACK")?;
    let after_rollback = store.events_window("task", Some(&first.cursor))?;
    assert_eq!(after_rollback.cursor, first.cursor);
    assert_eq!(after_rollback.retained, 1);
    assert!(after_rollback.events.is_empty());

    store.event("task", "4", "message", "same connection")?;
    let own = store.events_window("task", Some(&first.cursor))?;
    assert_eq!(own.retained, 1);
    assert_eq!(own.events.len(), 1);
    assert_eq!(own.events[0].text, "same connection");

    let second = Store::open(temp.path())?;
    second.event("task", "5", "message", "new connection")?;
    let external = store.events_window("task", Some(&own.cursor))?;
    assert_ne!(external.cursor, own.cursor);
    assert_eq!(external.retained, 0);
    assert_eq!(
        external
            .events
            .iter()
            .map(|event| event.time.as_str())
            .collect::<Vec<_>>(),
        ["1", "4", "5"],
    );
    assert_eq!(external.events[2].text, "new connection");
    Ok(())
}
