use super::*;
use crate::{object_catalog::ObjectFile, store::Store};
use serde_json::json;

struct Fixture {
    store: Store,
    object: ObjectRecord,
    history: Vec<Receipt>,
    _directory: tempfile::TempDir,
}

fn receipt(object: &ObjectRecord, name: &str, version: &str) -> Result<Receipt> {
    let request = AcceptanceRequest {
        project_id: object.project_id.clone(),
        request_id: name.into(),
        object_id: object.id.clone(),
        version_id: version.into(),
        expected_revision: object.revision - 1,
    };
    Ok(Receipt {
        input_digest: digest(&("accept", &request))?,
        result: CommandResult {
            request_id: request.request_id,
            project_id: request.project_id,
            object: object.clone(),
            version_id: Some(request.version_id),
        },
    })
}

fn key(receipt: &Receipt) -> Result<String> {
    digest(&(&receipt.result.project_id, &receipt.result.request_id))
}

impl Fixture {
    fn new() -> Result<Self> {
        let _directory = tempfile::tempdir()?;
        let store = Store::open(_directory.path())?;
        let mut object = ObjectRecord {
            id: "hero".into(),
            project_id: "project".into(),
            name: "Hero mesh".into(),
            category: "其他".into(),
            tags: vec![],
            thumbnail_path: None,
            parent_object_id: None,
            revision: 0,
            components: vec![],
            files: vec![ObjectFile {
                path: "hero.glb".into(),
                role: "model".into(),
            }],
            references: vec![],
            versions: vec![],
        };
        let mut history = vec![];
        for number in 1..=4 {
            let version_id = format!("version-{number}");
            object.versions.push(ObjectVersion {
                version_id: version_id.clone(),
                manifest: json!({
                    "schemaVersion":1,"projectId":object.project_id,"objectId":object.id,"versionId":version_id,
                    "status":"accepted","name":object.name,"category":object.category,"components":[],"references":[],
                    "files":[{"path":"hero.glb","role":"model","bytes":1000+number,"sha256":format!("{number:064x}")}]
                }),
            });
            object.revision = number * 2;
            history.push(receipt(&object, &format!("accept-{number}"), &version_id)?);
        }
        for &i in &[2, 0, 3, 1] {
            let entry = &history[i];
            store.put(KIND, &key(entry)?, entry)?;
        }
        Ok(Self {
            store,
            object,
            history,
            _directory,
        })
    }
}

#[test]
fn acceptance_history_selects_latest_revision_in_both_sql_scan_orders() -> Result<()> {
    let f = Fixture::new()?;
    let db = &f.store.connection;
    for reverse in [false, true] {
        db.pragma_update(None, "reverse_unordered_selects", reverse)?;
        assert_eq!(
            latest_accepted(db, &f.object)?.as_deref(),
            Some("version-4")
        );
        assert_eq!(
            accepted_at_revision(db, &f.object, 4)?.as_deref(),
            Some("version-2")
        );
    }
    Ok(())
}

#[test]
fn acceptance_history_checks_old_duplicates_and_future_identity_in_full_scan() -> Result<()> {
    let f = Fixture::new()?;
    let db = &f.store.connection;
    let duplicate = receipt(&f.history[0].result.object, "another-accept", "version-1")?;
    let duplicate_key = key(&duplicate)?;
    f.store.put(KIND, &duplicate_key, &duplicate)?;
    assert_eq!(
        latest_accepted(db, &f.object).unwrap_err().to_string(),
        "OBJECT_ACCEPTANCE_HISTORY_INVALID"
    );
    f.store.remove(KIND, &duplicate_key)?;

    let past = &f.history[0];
    let past_key = key(past)?;
    let mut broken = serde_json::to_value(past)?;
    broken["inputDigest"] = json!("changed");
    f.store.put(KIND, &past_key, &broken)?;
    assert_eq!(
        latest_accepted(db, &f.object).unwrap_err().to_string(),
        "OBJECT_ACCEPTANCE_HISTORY_INVALID"
    );
    f.store.put(KIND, &past_key, past)?;

    let future = &f.history[3];
    let future_key = key(future)?;
    let mut broken = serde_json::to_value(future)?;
    broken["inputDigest"] = json!("changed");
    f.store.put(KIND, &future_key, &broken)?;
    assert_eq!(
        accepted_at_revision(db, &f.object, 4)?.as_deref(),
        Some("version-2")
    );
    broken["result"]["projectId"] = json!("wrong-project");
    f.store.put(KIND, &future_key, &broken)?;
    assert_eq!(
        accepted_at_revision(db, &f.object, 4)
            .unwrap_err()
            .to_string(),
        "OBJECT_RECEIPT_IDENTITY_MISMATCH"
    );
    Ok(())
}

#[test]
fn acceptance_history_checks_latest_full_projection_and_legacy_ambiguity() -> Result<()> {
    let f = Fixture::new()?;
    let db = &f.store.connection;
    let latest = &f.history[3];
    let mut incomplete = serde_json::to_value(latest)?;
    incomplete["result"]["object"]["versions"]
        .as_array_mut()
        .unwrap()
        .remove(0);
    f.store.put(KIND, &key(latest)?, &incomplete)?;
    assert_eq!(
        latest_accepted(db, &f.object).unwrap_err().to_string(),
        "OBJECT_ACCEPTANCE_ORDER_AMBIGUOUS"
    );
    db.execute("DELETE FROM entities WHERE kind=?", [KIND])?;
    assert_eq!(
        latest_accepted(db, &f.object).unwrap_err().to_string(),
        "OBJECT_ACCEPTANCE_ORDER_AMBIGUOUS"
    );
    assert_eq!(
        latest_accepted(db, &f.history[0].result.object)?.as_deref(),
        Some("version-1")
    );
    Ok(())
}
