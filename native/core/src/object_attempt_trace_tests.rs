use super::attempt_fixture::{fixture, start};
use crate::{
    object_attempt::{self, State, TraceRecorder},
    object_attempt_trace::{self as trace, Request},
};
use anyhow::{Context, Result};
use rusqlite::{params, Connection};
use serde_json::json;
use std::sync::atomic::AtomicBool;

#[test]
fn object_attempt_trace_is_bounded_private_and_retained_after_finish() -> Result<()> {
    let f = fixture()?;
    let mut lease = start(&f)?;
    let request = Request {
        project_id: "project-1".into(),
        run_id: lease.record().preparation.run.id.clone(),
        attempt_id: lease.record().id.clone(),
    };
    assert!(trace::read(&f.runtime, &request)?.entries.is_empty());
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let mut params = json!({"threadId":"thread", "turnId":"turn", "item":{"type":"commandExecution", "status":"completed", "command":"secret-command", "aggregatedOutput":"secret-output"}});
    for key in ["threadId", "turnId"] {
        let mut wrong = params.clone();
        wrong[key] = json!("foreign");
        assert!(trace::notification(&lease, "item/completed", &wrong).is_none());
    }
    assert!(trace::notification(&lease, "item/commandExecution/outputDelta", &params).is_none());
    let mut recorder = TraceRecorder::new(&f.runtime, &lease);
    let entry = trace::notification(&lease, "item/completed", &params).unwrap();
    for _ in 0..258 {
        recorder.append(entry.clone())?;
    }
    let saved = trace::read(&f.runtime, &request)?;
    assert_eq!(saved.entries.len(), 256);
    assert!(saved.truncated);
    assert!(!serde_json::to_string(&saved)?.contains("secret"));
    assert!(recorder.checked_bytes() > 0);
    let mut corrupted = saved.clone();
    corrupted.entries[0].sequence += 1;
    let handle = f.runtime.store();
    handle
        .lock()
        .unwrap()
        .put("object_attempt_trace", &request.attempt_id, &corrupted)?;
    assert_eq!(
        recorder.append(entry.clone()).unwrap_err().to_string(),
        "OBJECT_ATTEMPT_TRACE_IDENTITY_MISMATCH"
    );
    assert_eq!(recorder.checked_bytes(), 0);
    handle
        .lock()
        .unwrap()
        .put("object_attempt_trace", &request.attempt_id, &saved)?;
    recorder.append(entry)?;
    assert_eq!(
        serde_json::to_value(trace::read(&f.runtime, &request)?)?,
        serde_json::to_value(&saved)?
    );
    drop(handle);
    params["item"]["type"] = json!("agentMessage");
    assert!(trace::notification(&lease, "item/completed", &params).is_none());
    object_attempt::finish(
        &f.runtime,
        lease,
        State::AwaitingGate,
        None,
        &AtomicBool::new(false),
    )?;
    assert_eq!(trace::read(&f.runtime, &request)?.entries.len(), 256);
    for invalid in [
        Request {
            project_id: "foreign".into(),
            ..request.clone()
        },
        Request {
            run_id: "foreign".into(),
            ..request.clone()
        },
        Request {
            attempt_id: "foreign".into(),
            ..request.clone()
        },
    ] {
        assert!(trace::read(&f.runtime, &invalid).is_err());
    }
    drop(f.runtime);
    let reopened =
        crate::project_storage::ProjectStore::open(f.temp.path(), "project-1")?.into_runtime();
    assert_eq!(
        serde_json::to_value(trace::read(&reopened, &request)?)?,
        serde_json::to_value(&saved)?
    );
    Ok(())
}

#[test]
fn object_attempt_trace_rejects_stale_writer_without_changing_evidence() -> Result<()> {
    let f = fixture()?;
    let mut lease = start(&f)?;
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let entry = trace::notification(
        &lease,
        "turn/completed",
        &json!({"threadId":"thread", "turn":{"id":"turn", "status":"completed"}}),
    )
    .unwrap();
    let mut changed = lease.record().clone();
    changed.state = State::Interrupted;
    f.runtime
        .store()
        .lock()
        .unwrap()
        .put("object_attempt", &changed.id, &changed)?;
    assert!(object_attempt::record_event(&f.runtime, &lease, entry).is_err());
    let request = Request {
        project_id: "project-1".into(),
        run_id: changed.preparation.run.id,
        attempt_id: changed.id,
    };
    assert!(trace::read(&f.runtime, &request)?.entries.is_empty());
    Ok(())
}

#[test]
fn object_attempt_trace_cache_revalidates_live_rows_and_preserves_errors() -> Result<()> {
    let f = fixture()?;
    let mut lease = start(&f)?;
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let record = lease.record();
    let request = Request {
        project_id: f.runtime.project_id().into(),
        run_id: record.preparation.run.id.clone(),
        attempt_id: record.id.clone(),
    };
    let entry = trace::notification(
        &lease,
        "item/started",
        &json!({"threadId":"thread","turnId":"turn","item":{"type":"fileChange","status":"inProgress"}}),
    )
    .unwrap();
    let handle = f.runtime.store();
    let database = handle
        .lock()
        .unwrap()
        .connection
        .path()
        .context("fixture database missing")?
        .to_owned();
    let writer = Connection::open(database)?;
    let mut recorder = TraceRecorder::new(&f.runtime, &lease);
    let encoded = serde_json::to_string(record)?;
    let attempt = "object_attempt";
    let read_trace = || -> Result<serde_json::Value> {
        Ok(serde_json::to_value(trace::read(&f.runtime, &request)?)?)
    };
    let set_attempt = |text: &str| -> Result<()> {
        writer.execute(
            "UPDATE entities SET value=? WHERE kind=? AND id=?",
            params![text, attempt, &record.id],
        )?;
        Ok(())
    };
    let compare_error = |recorder: &mut TraceRecorder<'_>, hint: &str| -> Result<()> {
        let trace_before: serde_json::Value = handle
            .lock()
            .unwrap()
            .get("object_attempt_trace", &request.attempt_id)?
            .unwrap();
        let old = object_attempt::record_event(&f.runtime, &lease, entry.clone())
            .unwrap_err()
            .to_string();
        assert!(old.contains(hint), "{old}");
        assert_eq!(recorder.append(entry.clone()).unwrap_err().to_string(), old);
        assert_eq!(recorder.checked_bytes(), 0);
        let trace_after: serde_json::Value = handle
            .lock()
            .unwrap()
            .get("object_attempt_trace", &request.attempt_id)?
            .unwrap();
        assert_eq!(trace_after, trace_before);
        Ok(())
    };

    recorder.append(entry.clone())?;
    assert_eq!(recorder.checked_bytes(), encoded.len());
    let changed = encoded.replace(r#""turnId":"turn""#, r#""turnId":"next""#);
    assert_ne!(changed, encoded);
    assert_eq!(changed.len(), encoded.len());
    set_attempt(&changed)?;
    compare_error(&mut recorder, "OBJECT_ATTEMPT_STALE_CALLBACK")?;

    for (statement, error) in [
        ("value='['", "EOF"),
        ("value=CAST(x'80' AS TEXT)", "utf-8"),
        ("value=x'3132'", "Invalid column type"),
    ] {
        set_attempt(&encoded)?;
        recorder.append(entry.clone())?;
        assert_eq!(recorder.checked_bytes(), encoded.len());
        writer.execute(
            &format!("UPDATE entities SET {statement} WHERE kind=? AND id=?"),
            params![attempt, &record.id],
        )?;
        compare_error(&mut recorder, error)?;
    }

    set_attempt(&encoded)?;
    recorder.append(entry.clone())?;
    let preparation = &record.preparation;
    let queue_id = format!("{}:{}", request.project_id, preparation.medium.id);
    let original_queue: serde_json::Value = handle
        .lock()
        .unwrap()
        .get("object_task_queue", &queue_id)?
        .unwrap();
    let mut changed_queue = original_queue.clone();
    changed_queue["claimToken"] = json!("no-longer-the-owned-claim");
    writer.execute(
        "UPDATE entities SET value=? WHERE kind='object_task_queue' AND id=?",
        params![changed_queue.to_string(), queue_id],
    )?;
    compare_error(&mut recorder, "OBJECT_TASK_STALE_CLAIM")?;
    writer.execute(
        "UPDATE entities SET value=? WHERE kind='object_task_queue' AND id=?",
        params![original_queue.to_string(), queue_id],
    )?;
    let mut changed_preparation = preparation.clone();
    changed_preparation.workspace.push('z');
    // The attempt stores its planned baseline; the owned live fine row is running.
    let original_fine: crate::object_task_types::TaskRecord = handle
        .lock()
        .unwrap()
        .get("object_task", &record.fine.id)?
        .context("live fixture fine task missing")?;
    assert_eq!(original_fine.status, "running");
    let mut changed_fine = original_fine.clone();
    changed_fine.revision += 1;
    for (kind, id, changed, original, error) in [
        (
            "object_run_preparation",
            &preparation.id,
            serde_json::to_string(&changed_preparation)?,
            serde_json::to_string(preparation)?,
            "OBJECT_RUN_STALE_PREPARATION",
        ),
        (
            "object_task",
            &record.fine.id,
            serde_json::to_string(&changed_fine)?,
            serde_json::to_string(&original_fine)?,
            "OBJECT_ATTEMPT_STALE_CALLBACK",
        ),
    ] {
        recorder.append(entry.clone())?;
        writer.execute(
            "UPDATE entities SET value=? WHERE kind=? AND id=?",
            params![changed, kind, id],
        )?;
        compare_error(&mut recorder, error)?;
        writer.execute(
            "UPDATE entities SET value=? WHERE kind=? AND id=?",
            params![original, kind, id],
        )?;
    }
    recorder.append(entry.clone())?;
    writer.execute(
        "DELETE FROM entities WHERE kind=? AND id=?",
        params![attempt, &record.id],
    )?;
    compare_error(&mut recorder, "OBJECT_ATTEMPT_STALE_CALLBACK")?;
    writer.execute(
        "INSERT INTO entities (kind,id,value) VALUES (?,?,?)",
        params![attempt, &record.id, &encoded],
    )?;

    let equivalent = serde_json::to_string_pretty(record)?;
    set_attempt(&equivalent)?;
    let prior = read_trace()?["entries"].as_array().unwrap().len();
    recorder.append(entry.clone())?;
    assert_eq!(recorder.checked_bytes(), equivalent.len());
    let exact_limit = encoded.clone() + &" ".repeat(128 * 1024 - encoded.len());
    set_attempt(&exact_limit)?;
    recorder.append(entry.clone())?;
    assert_eq!(recorder.checked_bytes(), 128 * 1024);
    set_attempt(&(exact_limit + " "))?;
    recorder.append(entry.clone())?;
    assert_eq!(recorder.checked_bytes(), 0);
    assert_eq!(
        read_trace()?["entries"].as_array().unwrap().len(),
        prior + 3
    );

    set_attempt(&encoded)?;
    writer.execute_batch(
        "CREATE TRIGGER reject_trace BEFORE UPDATE ON entities
         WHEN OLD.kind='object_attempt_trace' BEGIN SELECT raise(ABORT,'trace fixture rollback'); END;",
    )?;
    compare_error(&mut recorder, "trace fixture rollback")?;
    writer.execute_batch("DROP TRIGGER reject_trace")?;
    recorder.append(entry.clone())?;
    assert_eq!(recorder.checked_bytes(), encoded.len());

    let peer = fixture()?; // Same logical project id, separate owned database.
    let mut other = TraceRecorder::new(&peer.runtime, &lease);
    assert_eq!(
        other.append(entry).unwrap_err().to_string(),
        "OBJECT_ATTEMPT_STALE_CALLBACK"
    );
    assert_eq!(other.checked_bytes(), 0);
    assert_eq!(
        read_trace()?["entries"].as_array().unwrap().len(),
        prior + 4
    );
    Ok(())
}

#[test]
fn thread_and_turn_binding_keep_original_record_until_commit() -> Result<()> {
    let fixture = fixture()?;
    let runtime = &fixture.runtime;
    let mut lease = start(&fixture)?;
    let handle = runtime.store();
    let id = lease.record().id.clone();
    let original_allocation = lease.record().id.as_ptr() as usize;
    let raw_record = || -> Result<String> {
        Ok(handle.lock().unwrap().connection.query_row(
            "SELECT value FROM entities WHERE kind=? AND id=?",
            params![object_attempt::KIND, &id],
            |row| row.get(0),
        )?)
    };
    let sql = |statement: &str| -> Result<()> {
        handle.lock().unwrap().connection.execute_batch(statement)?;
        Ok(())
    };

    let before_thread = lease.record().clone();
    let bytes_before_thread = raw_record()?;
    sql("CREATE TRIGGER bind_reject_write BEFORE UPDATE ON entities
         WHEN NEW.kind='object_attempt' AND json_extract(NEW.value,'$.threadId') IS NOT NULL
         BEGIN SELECT RAISE(ABORT, 'synthetic binding write rejected'); END;")?;
    assert!(object_attempt::bind(runtime, &mut lease, "thread", None)
        .unwrap_err()
        .to_string()
        .contains("synthetic binding write rejected"));
    assert_eq!(lease.record(), &before_thread);
    assert_eq!(raw_record()?, bytes_before_thread);
    sql("DROP TRIGGER bind_reject_write;")?;

    object_attempt::bind(runtime, &mut lease, "thread", None)?;
    let before_turn = lease.record().clone();
    let bytes_before_turn = raw_record()?;
    assert_eq!(before_turn.thread_id.as_deref(), Some("thread"));
    assert!(before_turn.turn_id.is_none());
    handle
        .lock()
        .unwrap()
        .connection
        .pragma_update(None, "foreign_keys", true)?;
    sql(
        "CREATE TABLE bind_parent(id INTEGER PRIMARY KEY);
         CREATE TABLE bind_child(id INTEGER REFERENCES bind_parent(id) DEFERRABLE INITIALLY DEFERRED);
         CREATE TRIGGER bind_reject_commit AFTER UPDATE ON entities
         WHEN NEW.kind='object_attempt' AND json_extract(NEW.value,'$.turnId') IS NOT NULL
         BEGIN INSERT INTO bind_child(id) VALUES (1); END;",
    )?;
    assert!(
        object_attempt::bind(runtime, &mut lease, "thread", Some("turn"))
            .unwrap_err()
            .to_string()
            .contains("FOREIGN KEY constraint failed")
    );
    assert_eq!(lease.record(), &before_turn);
    assert_eq!(raw_record()?, bytes_before_turn);
    let orphan_rows: i64 = handle.lock().unwrap().connection.query_row(
        "SELECT COUNT(*) FROM bind_child",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(orphan_rows, 0);
    sql("DROP TRIGGER bind_reject_commit;")?;

    object_attempt::bind(runtime, &mut lease, "thread", Some("turn"))?;
    assert_eq!(lease.record().id.as_ptr() as usize, original_allocation);
    let mut expected = before_turn;
    expected.turn_id = Some("turn".into());
    assert_eq!(lease.record(), &expected);
    assert_eq!(raw_record()?, serde_json::to_string(&expected)?);
    Ok(())
}
