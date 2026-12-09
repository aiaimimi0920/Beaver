use super::{attempt_fixture::*, queue_fixture};
use crate::{
    object_attempt::{self, Attempt, State},
    object_attempt_view::{self, RUN_HISTORY_ROWS},
    object_catalog_test_fixture::Fixture,
    object_framework::Identity,
    object_run_preparation,
    object_run_recovery::{self as recovery, resume},
    object_task_queue,
};
use anyhow::Result;
use rusqlite::params;
use serde_json::json;
use std::sync::atomic::AtomicBool;

#[test]
fn history_fetches_only_matching_payloads_and_preserves_retry_evidence() -> Result<()> {
    let f = fixture()?;
    let previous = start(&f)?;
    let run_id = previous.record().preparation.run.id.clone();
    let path = workspace(&f, previous.record())?;
    std::fs::write(path.join("partial.txt"), "first pass")?;
    let stop = AtomicBool::new(false);
    object_attempt::finish(&f.runtime, previous, State::Interrupted, None, &stop)?;
    let verification = super::object_recovery_verification::request(&f, "verify-history")?;
    recovery::verify(&f.runtime, &verification, false)?;
    let target = recovery::get(&f.runtime, "project-1", "head")?
        .unwrap()
        .target;
    let (_, retry) = resume::execute(
        &f.runtime,
        &resume::Request {
            project_id: "project-1".into(),
            request_id: "retry-for-history".into(),
            target,
            verification_request_id: verification.request_id,
            advance: None,
            rework: None,
        },
        &stop,
    )?;
    std::fs::write(path.join("partial.txt"), "second pass")?;
    object_attempt::finish(&f.runtime, retry.unwrap(), State::AwaitingGate, None, &stop)?;
    let expected = attempts(&f, "head")?;
    assert_eq!(expected.len(), 2);
    assert_eq!(expected[0].state, State::AwaitingGate);
    assert_eq!(expected[1].state, State::Interrupted);
    assert_eq!(expected[1].output.as_ref(), Some(&expected[0].input));

    // Model a project with other substantial checkpoint histories. Prefixes
    // deliberately collide; only the full run identity may enter this result.
    let outside = 64;
    let mut other = expected[0].clone();
    other.input = (0..800)
        .map(|index| (format!("assets/mesh-{index}.dat"), "a".repeat(64)))
        .collect();
    {
        let handle = f.runtime.store();
        let db = handle.lock().unwrap();
        for index in 0..outside {
            other.id = format!("other-attempt-{index}");
            let other_run = format!("{run_id}-other-{index}");
            other.preparation.run.id = other_run.clone();
            other.preparation.medium.run_id = Some(other_run.clone());
            other.fine.run_id = Some(other_run.clone());
            let Identity::Fine { run_id, .. } = &mut other.fine.identity else {
                panic!("expected frozen fine identity");
            };
            *run_id = other_run;
            db.put(object_attempt::KIND, &other.id, &other)?;
        }
        let all: usize = db.connection.query_row(
            "SELECT count(*) FROM entities WHERE kind=?",
            [object_attempt::KIND],
            |row| row.get::<_, i64>(0),
        )? as usize;
        assert_eq!(all, outside + 2);
        let project_bytes: i64 = db.connection.query_row(
            "SELECT sum(length(CAST(value AS BLOB))) FROM entities WHERE kind=?",
            [object_attempt::KIND],
            |row| row.get(0),
        )?;
        let mut statement = db.connection.prepare(RUN_HISTORY_ROWS)?;
        let rows = statement
            .query_map(params![object_attempt::KIND, run_id], |row| {
                row.get::<_, String>(1)
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        assert_eq!(rows.len(), 2, "transfer only two full rows into Rust");
        let scoped_bytes: usize = rows.iter().map(String::len).sum();
        // Old view path deserialized all 66 rows, then read the 2 matching rows again.
        assert!(project_bytes + scoped_bytes as i64 > 32 * scoped_bytes as i64);
    }

    let views = object_attempt_view::list_with_details(&f.runtime, &run_id)?;
    assert_eq!(views.len(), expected.len());
    for ((view, definition, checkpoints), record) in views.iter().zip(expected) {
        assert_eq!(view.target.attempt_id, record.id);
        assert_eq!(view.state, record.state);
        assert_eq!(definition.prompt, record.fine.prompt);
        assert_eq!(definition.acceptance, record.fine.acceptance);
        assert_eq!(definition.revision, record.fine.revision);
        assert_eq!(checkpoints.input, record.input);
        assert_eq!(checkpoints.output, record.output);
    }
    Ok(())
}

#[test]
fn history_rejects_malformed_selected_and_unscopable_records() -> Result<()> {
    let f = fixture()?;
    let attempt = start(&f)?.record().clone();
    let run_id = &attempt.preparation.run.id;
    for (reason, payload) in [
        ("syntactically invalid JSON", "{".to_owned()),
        ("sqlite JSON5 extension", "{preparation:{run:{id:'other'},medium:{runId:'other'}},fine:{runId:'other',identity:{runId:'other'}}}".to_owned()),
        ("missing run", {
            let mut value = serde_json::to_value(&attempt)?;
            value["preparation"]["run"].as_object_mut().unwrap().remove("id");
            value.to_string()
        }),
        ("contradictory run", {
            let mut value = serde_json::to_value(&attempt)?;
            value["preparation"]["run"]["id"] = json!("different-run");
            value.to_string()
        }),
        ("malformed selected state", {
            let mut value = serde_json::to_value(&attempt)?;
            value["state"] = json!("unknown-state");
            value.to_string()
        }),
        ("persisted row ID mismatch", {
            let mut value = serde_json::to_value(&attempt)?;
            value["id"] = json!("different-attempt");
            value.to_string()
        }),
    ] {
        let original = {
            let handle = f.runtime.store();
            let db = handle.lock().unwrap();
            let original: String = db.connection.query_row(
                "SELECT value FROM entities WHERE kind=? AND id=?",
                params![object_attempt::KIND, attempt.id], |row| row.get(0),
            )?;
            db.connection.execute(
                "UPDATE entities SET value=? WHERE kind=? AND id=?",
                params![payload, object_attempt::KIND, attempt.id],
            )?;
            original
        };
        assert!(
            object_attempt_view::list_with_details(&f.runtime, run_id).is_err(),
            "{reason} was silently filtered out or accepted"
        );
        f.runtime.store().lock().unwrap().connection.execute(
            "UPDATE entities SET value=? WHERE kind=? AND id=?",
            params![original, object_attempt::KIND, attempt.id],
        )?;
        assert_eq!(object_attempt_view::list(&f.runtime, run_id)?.len(), 1);
    }
    Ok(())
}

#[test]
fn frozen_first_fine_checkpoint_retains_object_ownership() -> Result<()> {
    let fixture = fixture()?;
    let mut lease = start(&fixture)?;
    let frozen = lease.record().clone();
    assert_eq!(frozen.fine.id, "fine-a");
    assert!(frozen.input.is_empty());
    assert_eq!(
        task_record(&fixture, "fine-a")?.revision,
        frozen.fine.revision + 1
    );
    assert_eq!(task_record(&fixture, "head")?.status, "running");
    object_attempt::bind(&fixture.runtime, &mut lease, "thread", None)?;
    assert!(object_attempt::bind(&fixture.runtime, &mut lease, "other", Some("turn")).is_err());
    object_attempt::bind(&fixture.runtime, &mut lease, "thread", Some("turn"))?;
    std::fs::write(
        workspace(&fixture, &frozen)?.join("result.txt"),
        "fine output",
    )?;
    object_attempt::finish(
        &fixture.runtime,
        lease,
        State::AwaitingGate,
        None,
        &AtomicBool::new(false),
    )?;
    let record = attempts(&fixture, "head")?.remove(0);
    assert_eq!(record.state, State::AwaitingGate);
    assert!(record.output.unwrap().contains_key("result.txt"));
    assert_eq!(record.fine, frozen.fine);
    assert_eq!(task_record(&fixture, "fine-b")?.status, "planned");
    assert_eq!(task_record(&fixture, "head")?.status, "awaitingAcceptance");
    let queue = object_task_queue::list(&fixture.runtime, "project-1")?;
    assert_eq!(
        queue[0].claim_token.as_deref(),
        Some(frozen.preparation.claim_token.as_str())
    );
    assert_eq!(queue[0].owner.as_deref(), Some("worker"));
    assert!(object_run_preparation::claim_next(&fixture.runtime, "project-1", "later")?.is_none());
    assert_eq!(fixture.count("task")?, 0);
    assert_eq!(fixture.count("object_version")?, 0);
    Ok(())
}

#[test]
fn stale_callbacks_cannot_freeze_output_or_release_claim() -> Result<()> {
    for (kind, id, pointer, value) in [
        (
            "object_task_queue",
            "project-1:head",
            "/generation",
            json!(99),
        ),
        (
            "object_task_queue",
            "project-1:head",
            "/owner",
            json!("other"),
        ),
        (
            "object_task_queue",
            "project-1:head",
            "/claimToken",
            json!("other"),
        ),
        ("object_task", "fine-a", "/revision", json!(99)),
        ("object_task", "fine-a", "/prompt", json!("changed")),
        ("object_task", "fine-a", "/objectId", json!("rival")),
        ("object_task", "head", "/revision", json!(99)),
        ("object_run", "run", "/revision", json!(99)),
        ("object_attempt", "attempt", "/turnId", json!("forged")),
    ] {
        let fixture = fixture()?;
        let lease = start(&fixture)?;
        let id = match id {
            "run" => lease.record().preparation.run.id.clone(),
            "attempt" => lease.record().id.clone(),
            id => id.into(),
        };
        mutate(&fixture, kind, &id, pointer, value)?;
        assert!(
            object_attempt::finish(
                &fixture.runtime,
                lease,
                State::AwaitingGate,
                None,
                &AtomicBool::new(false)
            )
            .is_err(),
            "{kind} {pointer}"
        );
        let record = attempts(&fixture, "head")?.remove(0);
        assert_eq!(record.state, State::Running);
        assert!(record.output.is_none());
        assert_eq!(task_record(&fixture, "head")?.status, "running");
    }
    Ok(())
}

#[test]
fn final_checkpoint_observes_cancellation_and_keeps_workspace() -> Result<()> {
    let fixture = fixture()?;
    let lease = start(&fixture)?;
    let path = workspace(&fixture, lease.record())?;
    std::fs::write(path.join("partial.txt"), "keep me")?;
    object_attempt::finish(
        &fixture.runtime,
        lease,
        State::AwaitingGate,
        None,
        &AtomicBool::new(true),
    )?;
    let record = attempts(&fixture, "head")?.remove(0);
    assert_eq!(record.state, State::Interrupted);
    assert!(record.output.unwrap().contains_key("partial.txt"));
    assert!(path.join("partial.txt").exists());
    assert!(
        object_run_preparation::claim_next(&fixture.runtime, "project-1", "restart")?.is_none()
    );
    Ok(())
}

#[test]
fn unmet_first_fine_dependency_retains_preparation_without_execution() -> Result<()> {
    let fixture = fixture()?;
    mutate(
        &fixture,
        "object_task",
        "fine-a",
        "/dependsOn",
        json!(["independent"]),
    )?;
    queue_fixture::enqueue(&fixture, &["head"])?;
    let claim =
        object_run_preparation::claim_next(&fixture.runtime, "project-1", "worker")?.unwrap();
    assert!(object_attempt::start(&fixture.runtime, claim)?.is_none());
    assert!(attempts(&fixture, "head")?.is_empty());
    assert!(
        object_run_preparation::claim_next(&fixture.runtime, "project-1", "restart")?.is_none()
    );
    Ok(())
}

#[test]
fn persisted_attempt_key_must_match_record_identity() -> Result<()> {
    let fixture = fixture()?;
    let lease = start(&fixture)?;
    mutate(
        &fixture,
        "object_attempt",
        &lease.record().id,
        "/id",
        json!("forged"),
    )?;
    assert!(attempts(&fixture, "head")
        .unwrap_err()
        .to_string()
        .contains("IDENTITY_MISMATCH"));
    Ok(())
}

fn start_history(
    f: &Fixture,
    claim: &object_run_preparation::PreparationClaim,
    id: &str,
    same_run: bool,
) -> Result<Attempt> {
    let mut preparation = claim.record().clone();
    let mut fine = task_record(f, "fine-a")?;
    if !same_run {
        let run = format!("historical-run-{id}");
        preparation.id = run.clone();
        preparation.run.id = run.clone();
        preparation.medium.run_id = Some(run.clone());
        fine.run_id = Some(run.clone());
        let Identity::Fine { run_id, .. } = &mut fine.identity else {
            panic!("expected a fine identity");
        };
        *run_id = run;
    }
    preparation.state = object_run_preparation::PreparationState::Ready;
    let checkpoint = (0..64)
        .map(|index| {
            (
                format!("assets/面部纹理-{index}.png"),
                format!("{index:064x}"),
            )
        })
        .collect::<crate::files::Snapshot>();
    Ok(Attempt {
        schema_version: 1,
        id: id.into(),
        preparation,
        fine,
        input: checkpoint.clone(),
        state: State::Interrupted,
        thread_id: Some("previous-thread".into()),
        turn_id: Some("previous-turn".into()),
        output: Some(checkpoint),
        error: None,
    })
}

fn raw_start_history(f: &Fixture) -> Result<Vec<(String, String)>> {
    let handle = f.runtime.store();
    let store = handle.lock().unwrap();
    let mut statement = store
        .connection
        .prepare("SELECT id,hex(CAST(value AS BLOB)) FROM entities WHERE kind=? ORDER BY id")?;
    let rows = statement.query_map([object_attempt::KIND], |row| Ok((row.get(0)?, row.get(1)?)))?;
    Ok(rows.collect::<rusqlite::Result<_>>()?)
}

#[test]
fn first_attempt_with_unrelated_history_commits_exact_running_states() -> Result<()> {
    let f = fixture()?;
    queue_fixture::enqueue(&f, &["head"])?;
    let claim = object_run_preparation::claim_next(&f.runtime, "project-1", "worker")?.unwrap();
    let previous = start_history(&f, &claim, "older-run", false)?;
    let store = f.runtime.store();
    store
        .lock()
        .unwrap()
        .put(object_attempt::KIND, &previous.id, &previous)?;
    let old_rows = raw_start_history(&f)?;

    let lease = object_attempt::start(&f.runtime, claim)?.unwrap();
    let current = lease.record();
    assert_eq!(current.state, State::Running);
    assert_eq!(current.fine.id, "fine-a");
    assert!(current.input.is_empty());
    assert_eq!(task_record(&f, "head")?.status, "running");
    assert_eq!(task_record(&f, "fine-a")?.status, "running");
    assert_eq!(
        object_task_queue::list(&f.runtime, "project-1")?[0].state,
        "running"
    );
    let store = store.lock().unwrap();
    assert_eq!(
        store
            .get::<Attempt>(object_attempt::KIND, &current.id)?
            .as_ref(),
        Some(current)
    );
    let run: crate::object_tasks::RunRecord = store
        .get("object_run", &current.preparation.run.id)?
        .unwrap();
    assert_eq!(run.status, "running");
    drop(store);
    let rows = raw_start_history(&f)?;
    assert_eq!(rows.len(), old_rows.len() + 1);
    assert!(rows.contains(&old_rows[0]));
    Ok(())
}

#[test]
fn first_attempt_preserves_history_error_order_and_atomic_insertion() -> Result<()> {
    for (fault, expected) in [
        ("duplicate", "OBJECT_ATTEMPT_ALREADY_STARTED"),
        ("malformed", "unknown variant"),
        ("invalid-utf8", "invalid utf-8"),
        ("insert", "fixture final insertion refused"),
    ] {
        let f = fixture()?;
        queue_fixture::enqueue(&f, &["head"])?;
        let claim = object_run_preparation::claim_next(&f.runtime, "project-1", "worker")?.unwrap();
        let run_id = claim.record().run.id.clone();
        let previous = start_history(&f, &claim, "early-history", fault != "insert")?;
        let malformed_peer = matches!(fault, "malformed" | "invalid-utf8")
            .then(|| start_history(&f, &claim, "zzz-bad-peer", false))
            .transpose()?;
        {
            let handle = f.runtime.store();
            let store = handle.lock().unwrap();
            store.put(object_attempt::KIND, &previous.id, &previous)?;
            if let Some(last) = malformed_peer {
                let mut record = serde_json::to_value(&last)?;
                record["state"] = json!("invalid-durable-state");
                store.put(object_attempt::KIND, &last.id, &record)?;
                if fault == "invalid-utf8" {
                    store.connection.execute(
                        "UPDATE entities SET value=CAST(X'80' AS TEXT) WHERE kind=? AND id=?",
                        params![object_attempt::KIND, last.id],
                    )?;
                }
            }
            if fault == "insert" {
                store.connection.execute_batch(
                    "CREATE TRIGGER fail_fixture_attempt_insert BEFORE INSERT ON entities
                     WHEN NEW.kind='object_attempt'
                     BEGIN SELECT RAISE(ABORT,'fixture final insertion refused'); END;",
                )?;
            }
        }
        let history_before = raw_start_history(&f)?;
        let plan_before = crate::object_tasks::snapshot(&f.runtime, "project-1")?;
        let queue_before = object_task_queue::list(&f.runtime, "project-1")?;
        let error = object_attempt::start(&f.runtime, claim)
            .err()
            .expect("first attempt must fail");
        assert!(error.to_string().contains(expected), "{fault}: {error:#}");
        // Workspace preparation commits separately. A failed first-attempt
        // transaction may not create the lease or retain Running state writes.
        let preparation = object_run_preparation::get(&f.runtime, "project-1", &run_id)?.unwrap();
        assert_eq!(
            preparation.state,
            object_run_preparation::PreparationState::Ready
        );
        assert_eq!(raw_start_history(&f)?, history_before);
        assert_eq!(
            crate::object_tasks::snapshot(&f.runtime, "project-1")?,
            plan_before
        );
        assert_eq!(
            object_task_queue::list(&f.runtime, "project-1")?,
            queue_before
        );
    }
    Ok(())
}
