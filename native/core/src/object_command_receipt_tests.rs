use super::{digest, Command, CommandResult, KIND};
use crate::{
    object_catalog::ObjectFile,
    object_catalog_test_fixture::Fixture,
    object_registration,
    object_version_capture::{self, CaptureRequest},
};
use anyhow::{bail, Result};
use rusqlite::params;
use serde::Serialize;
use serde_json::json;
use std::fs;

// The original owned wire shape, independent of the production writer.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LegacyReceipt {
    input_digest: String,
    result: CommandResult,
}

#[test]
fn borrowed_receipt_matches_legacy_sqlite_bytes_and_capture_replay() -> Result<()> {
    let f = Fixture::new()?;
    let source = f.temp.path().join("hero.tscn");
    let mut registration = f.request("register-hero");
    registration.files.push(ObjectFile {
        path: "hero.tscn".into(),
        role: "scene".into(),
    });
    let registered = object_registration::register(&f.runtime, &registration)?;
    let request = |revision, request_id: &str| CaptureRequest {
        project_id: registered.project_id.clone(),
        request_id: request_id.into(),
        object_id: registered.object.id.clone(),
        expected_revision: revision,
    };

    fs::write(&source, "first version")?;
    let first = object_version_capture::capture(
        &f.runtime,
        &request(registered.object.revision, "first-capture"),
    )?;
    fs::write(&source, "second version")?;
    let input = request(first.object.revision, "second-capture");
    let captured = object_version_capture::capture(&f.runtime, &input)?;
    assert_eq!(captured.object.versions.len(), 2);

    let expected = serde_json::to_string(&LegacyReceipt {
        input_digest: digest(&("capture", &input))?,
        result: captured.clone(),
    })?;
    let key = digest(&(&input.project_id, &input.request_id))?;
    let store = f.runtime.store();
    let actual: String = store.lock().unwrap().transaction(|db| {
        Ok(db.query_row(
            "SELECT value FROM entities WHERE kind=? AND id=?",
            params![KIND, key],
            |row| row.get(0),
        )?)
    })?;
    assert_eq!(actual.as_bytes(), expected.as_bytes());

    fs::write(&source, "edited live after capture")?;
    assert_eq!(
        object_version_capture::capture(&f.runtime, &input)?,
        captured
    );
    let conflicting = CaptureRequest {
        expected_revision: captured.object.revision,
        ..input
    };
    assert_eq!(
        object_version_capture::capture(&f.runtime, &conflicting)
            .unwrap_err()
            .to_string(),
        "OBJECT_REQUEST_CONFLICT"
    );
    assert_eq!(f.count(KIND)?, 3);
    assert_eq!(f.count("object_version")?, 2);
    Ok(())
}

#[test]
fn borrowed_receipt_participates_in_outer_transaction_rollback() -> Result<()> {
    let f = Fixture::new()?;
    let object = object_registration::register(&f.runtime, &f.request("register"))?.object;
    let input = json!({"revision":object.revision,"objectId":object.id});
    let command = Command::new(&f.runtime, "project-1", "rolled-back", "capture", &input)?;
    let handle = f.runtime.store();
    let mut store = handle.lock().unwrap();
    let rollback: Result<()> = store.transaction(|db| {
        let saved = command.save(db, object, None)?;
        assert_eq!(command.replay(db)?, Some(saved));
        bail!("abort pending catalog update")
    });
    assert_eq!(
        rollback.unwrap_err().to_string(),
        "abort pending catalog update"
    );
    assert!(store.transaction(|db| command.replay(db))?.is_none());
    drop(store);
    assert_eq!(f.count(KIND)?, 1);
    Ok(())
}
