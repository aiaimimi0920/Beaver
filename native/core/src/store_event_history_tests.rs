use super::*;

fn populate(db: &Connection, count: i64) -> Result<()> {
    for i in 0..count {
        db.execute(
            "INSERT INTO events(task,time,kind,text) VALUES('t',?,'message',?)",
            params![i.to_string(), format!("第 {i} 步 ").repeat(96)],
        )?;
        db.execute(
            "INSERT INTO events(task,time,kind,text) VALUES('other','now','note','noise')",
            [],
        )?;
    }
    Ok(())
}

fn fixture() -> Result<Connection> {
    let db = Connection::open_in_memory()?;
    crate::store_schema::initialize(&db)?;
    Ok(db)
}

#[test]
fn event_window_keeps_exact_bounds_and_avoids_retransmitting_quiet_text() -> Result<()> {
    let db = fixture()?;
    populate(&db, 506)?;
    let scope = Uuid::new_v4();
    let initial = window(&db, scope, "t", None)?;
    assert_eq!(initial.retained, 0);
    assert_eq!(initial.events, events(&db, "t", None)?);
    assert_eq!(initial.events.first().unwrap().time, "6");
    let bytes = |data: &TaskEventWindow| serde_json::to_vec(data).map(|data| data.len());
    let original_quiet_bytes = 20 * serde_json::to_vec(&initial.events)?.len();
    let mut optimized_quiet_bytes = 0;
    for _ in 0..20 {
        let unchanged = window(&db, scope, "t", Some(&initial.cursor))?;
        assert_eq!(unchanged.cursor, initial.cursor);
        assert_eq!(unchanged.retained, 500);
        assert!(unchanged.events.is_empty());
        optimized_quiet_bytes += bytes(&unchanged)?;
    }

    db.execute(
        "INSERT INTO events(task,time,kind,text) VALUES('t','506','message','最新')",
        [],
    )?;
    populate(&db, 2)?;
    let update = window(&db, scope, "t", Some(&initial.cursor))?;
    assert_eq!(update.retained, 497);
    assert_eq!(update.events.len(), 3);
    let expected = events(&db, "t", None)?;
    assert!(initial.events[3..]
        .iter()
        .chain(&update.events)
        .eq(&expected));
    let original_append_bytes = serde_json::to_vec(&expected)?.len();
    let optimized_append_bytes = bytes(&update)?;
    assert!(optimized_quiet_bytes * 500 < original_quiet_bytes);
    assert!(optimized_append_bytes * 100 < original_append_bytes);
    println!(
        "20 quiet JSON replies: {original_quiet_bytes} -> {optimized_quiet_bytes} bytes; \
         one reply after 3 appended events: {original_append_bytes} -> {optimized_append_bytes} bytes"
    );
    Ok(())
}

#[test]
fn malformed_forged_cross_scope_and_outside_window_cursors_rebuild() -> Result<()> {
    let db = fixture()?;
    populate(&db, 5)?;
    let scope = Uuid::new_v4();
    let initial = window(&db, scope, "t", None)?;
    let forged = format!(
        "{}:{}",
        initial.cursor.rsplit_once(':').unwrap().0,
        "0".repeat(64)
    );
    for cursor in ["garbled", &forged] {
        let rebuilt = window(&db, scope, "t", Some(cursor))?;
        assert_eq!(rebuilt.retained, 0);
        assert_eq!(rebuilt.events, initial.events);
    }
    let old_store = window(&db, Uuid::new_v4(), "t", Some(&initial.cursor))?;
    assert_eq!(old_store.retained, 0);
    assert_eq!(old_store.events, initial.events);
    let other_task = window(&db, scope, "other", Some(&initial.cursor))?;
    assert_eq!(other_task.retained, 0);
    assert_eq!(other_task.events, events(&db, "other", None)?);
    populate(&db, 500)?;
    let expired = window(&db, scope, "t", Some(&initial.cursor))?;
    assert_eq!(expired.retained, 0);
    assert_eq!(expired.events, events(&db, "t", None)?);
    Ok(())
}

#[test]
fn own_appends_with_i64_sequences_but_other_connections_cannot_reuse_cursor() -> Result<()> {
    let directory = tempfile::tempdir()?;
    let path = directory.path().join("history.sqlite");
    let db = Connection::open(&path)?;
    db.execute_batch("PRAGMA journal_mode=WAL;")?;
    crate::store_schema::initialize(&db)?;
    let scope = Uuid::new_v4();
    let empty = window(&db, scope, "t", None)?;
    let seq = 9_007_199_254_740_993_i64;
    db.execute("INSERT INTO events VALUES(?,'t','now','note','one')", [seq])?;
    let first = window(&db, scope, "t", Some(&empty.cursor))?;
    assert_eq!(first.events[0].text, "one");
    db.execute(
        "INSERT INTO events(task,time,kind,text) VALUES('t','now','note','two')",
        [],
    )?;
    let second = window(&db, scope, "t", Some(&first.cursor))?;
    assert_eq!(second.retained, 1);
    assert_eq!(second.events[0].text, "two");

    let external = Connection::open(&path)?;
    external.execute("UPDATE events SET text='new' WHERE seq=?", [seq])?;
    let rewritten = window(&db, scope, "t", Some(&second.cursor))?;
    assert_eq!(rewritten.retained, 0);
    assert_eq!(rewritten.events, events(&db, "t", None)?);
    assert_eq!(rewritten.events[0].text, "new");
    assert_ne!(rewritten.cursor, second.cursor);
    Ok(())
}
