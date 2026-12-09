//! Candidate history remains strict while retaining only the requested attempt.
use super::{read_selected_reports, summary, Request, Source, Stored, KIND};
use crate::{object_attempt_view::Target, project_storage::ProjectStore};
use anyhow::Result;
use rusqlite::{params, Connection};
use serde_json::{json, Value};
use std::fs;

const PROJECT: &str = "project-1";
const EMPTY_DIGEST: &str = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";

fn task(layer: &str, id: &str, marker: Value, parent: Option<&str>, stage: Option<&str>) -> Value {
    json!({"id": id, "position": 1, "projectId": PROJECT, "granularity": layer,
        "title": "Warehouse scene", "prompt": "Keep doors clear", "acceptance": "Preserve layout",
        "objectId": "warehouse", "parentTaskId": parent, "dependsOn": [], "runId": "run-1",
        "stageId": stage, "identity": marker, "status": "awaitingAcceptance", "revision": 1})
}

fn stored(id: &str, attempt_id: &str) -> Result<Stored> {
    let policy = json!({"basePolicy":"empty"});
    let medium_marker =
        json!({"layer":"medium","schemaVersion":1,"objectId":"warehouse","baseline":policy});
    let fine_marker = json!({"layer":"fine","schemaVersion":1,"objectId":"warehouse",
        "mediumTaskId":"medium","runId":"run-1","stageId":"finish"});
    let medium = task("medium", "medium", medium_marker, None, None);
    let fine = task("fine", "fine", fine_marker, Some("medium"), Some("finish"));
    let run = json!({"id":"run-1","projectId":PROJECT,"objectId":"warehouse","mediumTaskId":"medium",
        "baselineVersionId":null,"status":"awaitingAcceptance","revision":1});
    let preparation = json!({"schemaVersion":1,"id":"run-1","projectId":PROJECT,
        "owner":"fixture-worker","claimToken":"lease","generation":1,"medium":medium,"run":run,
        "workspace":"warehouse-work","baseline":{"policy":policy,"resolvedVersionId":null,
             "acceptedVersionIdAtClaim":null,"objectRevisionAtClaim":1,"versions":[],
             "contentDigest":EMPTY_DIGEST},"state":"ready","error":null});
    let files = json!({"scenes/warehouse.tscn": EMPTY_DIGEST});
    let attempt = json!({"schemaVersion":1,"id":attempt_id,"preparation":preparation,"fine":fine,
       "input":{},"state":"awaitingGate","threadId":null,"turnId":null,"output":files,"error":null});
    let object = json!({"id":"warehouse","projectId":PROJECT,"name":"Warehouse","category":"Scenes",
        "revision":1,"components":[],"files":[{"path":"scenes/warehouse.tscn","role":"scene"}],
        "references":[],"versions":[]});
    let source: Source = serde_json::from_value(json!({"records":{
        "object":object,"acceptedVersionId":null,"medium":medium,"run":run,"queue":{
            "id":"project-1:medium","projectId":PROJECT,"taskId":"medium","position":1,
            "state":"awaitingAcceptance","claimToken":"lease","owner":"fixture-worker","generation":1,"enqueuedAt":1
        },"preparation":preparation,"control":{
            "schemaVersion":1,"projectId":PROJECT,"taskId":"medium","objectId":"warehouse","runId":"run-1",
            "paused":false,"revision":0
        },"attempt":attempt,"fine":fine,"interrupts":[],"baselineSources":[]
    },"fines":[fine],"objects":[object]}))?;
    let request = Request {
        project_id: PROJECT.into(),
        request_id: id.into(),
        target: Target {
            task_id: "medium".into(),
            fine_task_id: "fine".into(),
            object_id: "warehouse".into(),
            run_id: "run-1".into(),
            attempt_id: attempt_id.into(),
            owner: "fixture-worker".into(),
            claim_token: "lease".into(),
            generation: 1,
            thread_id: None,
            turn_id: None,
        },
        check_request_id: "fixture-check".into(),
    };
    let report = summary::build(&source, &request, vec![], "2026-12-09T00:00:00Z".into(), 2)?;
    Ok(Stored { source, report })
}

struct History {
    project: ProjectStore,
    temp: tempfile::TempDir,
}

impl History {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        fs::write(temp.path().join("project.godot"), "config_version=5\n")?;
        Ok(Self {
            project: ProjectStore::initialize(temp.path(), PROJECT)?,
            temp,
        })
    }

    fn connect(&self) -> Result<Connection> {
        Ok(Connection::open(
            self.temp.path().join(".beaver/project.sqlite"),
        )?)
    }
}

#[test]
fn candidate_history_preserves_report_bytes_order_and_selected_integrity() -> Result<()> {
    let fixture = History::new()?;
    let db = fixture.project.store();
    let one = stored("history-a", "selected")?;
    let two = stored("history-b", "selected")?;
    db.put(KIND, "history-a", &one)?;
    db.put(KIND, "history-b", &two)?;
    let connection = fixture.connect()?;
    let expected = serde_json::to_vec(&[&one.report, &two.report])?;
    assert_eq!(
        serde_json::to_vec(&read_selected_reports(&connection, PROJECT, "selected")?)?,
        expected
    );

    let mut unrelated = stored("other", "different")?;
    unrelated.report.source_digest = "not the saved digest".into();
    db.put(KIND, "unrelated-row", &unrelated)?;
    assert_eq!(
        serde_json::to_vec(&read_selected_reports(&connection, PROJECT, "selected")?)?,
        expected
    );
    assert!(read_selected_reports(&connection, PROJECT, "not-present")?.is_empty());

    let mut selected = one;
    selected.report.source_digest = "not the saved digest".into();
    db.put(KIND, "history-a", &selected)?;
    assert_eq!(
        read_selected_reports(&connection, PROJECT, "selected")
            .unwrap_err()
            .to_string(),
        "OBJECT_CANDIDATE_REPORT_MISMATCH"
    );
    Ok(())
}

#[test]
fn candidate_history_checks_unrelated_typed_rows_before_selected_identity() -> Result<()> {
    let fixture = History::new()?;
    let db = fixture.project.store();
    let connection = fixture.connect()?;
    let mut unrelated = serde_json::to_value(stored("other", "different")?)?;
    unrelated["source"]["unexpected"] = json!(true);
    db.put(KIND, "older-unrelated", &unrelated)?;
    db.put(KIND, "newer-wrong-key", &stored("selected-id", "selected")?)?;
    // SQL visits newest-first, but the selected identity error may only follow
    // complete typed decoding of the older, unrelated row.
    assert!(read_selected_reports(&connection, PROJECT, "selected")
        .unwrap_err()
        .to_string()
        .contains("unknown field"));
    connection.execute(
        "UPDATE entities SET value=? WHERE kind=? AND id='older-unrelated'",
        params![vec![1u8, 2, 3], KIND],
    )?;
    assert!(matches!(
        read_selected_reports(&connection, PROJECT, "selected")
            .unwrap_err()
            .downcast_ref::<rusqlite::Error>(),
        Some(rusqlite::Error::InvalidColumnType(..))
    ));
    db.remove(KIND, "older-unrelated")?;
    assert_eq!(
        read_selected_reports(&connection, PROJECT, "selected")
            .unwrap_err()
            .to_string(),
        "OBJECT_CANDIDATE_REPORT_MISMATCH"
    );
    Ok(())
}
