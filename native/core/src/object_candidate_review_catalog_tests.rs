use super::*;
use crate::{project_storage::ProjectStore, store::Store};
use serde_json::{json, Value};
use std::fs;

fn project(work: impl FnOnce(&Store, &Connection) -> Result<()>) -> Result<()> {
    let root = tempfile::tempdir()?;
    fs::write(root.path().join("project.godot"), "config_version=5\n")?;
    let store = ProjectStore::initialize(root.path(), "project")?;
    let reader = Connection::open_with_flags(
        root.path().join(".beaver/project.sqlite"),
        rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
    )?;
    work(store.store(), &reader)
}

fn object(id: &str, project: &str) -> Value {
    json!({
        "id":id, "projectId": project, "name":"Build fixture",
        "components":[], "files":[{"path":"assets/场景.tscn", "role":"scene"}],
        "references":[], "versions":[{
            "versionId":"legacy-v1", "manifest":{"files":[], "signedZero":-0.0, "name":"保存"}
        }],
    })
}

fn original(connection: &Connection, project: &str) -> Result<Vec<ObjectRecord>> {
    let mut statement =
        connection.prepare("SELECT value FROM entities WHERE kind='object' ORDER BY id")?;
    let json = statement
        .query_map([], |row| row.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(json
        .iter()
        .map(|text| serde_json::from_str::<ObjectRecord>(text))
        .collect::<serde_json::Result<Vec<_>>>()?
        .into_iter()
        .filter(|object| object.project_id == project)
        .collect())
}

#[test]
fn candidate_catalog_keeps_scope_key_order_source_bytes_and_wal_snapshot() -> Result<()> {
    project(|store, reader| {
        assert!(read_catalog(reader, "project")?.is_empty());
        store.put("object", "z-key", &object("a-embedded", "project"))?;
        store.put("object", "b-other", &object("other", "other-project"))?;
        store.put("object", "a-key", &object("z-embedded", "project"))?;
        let tx = reader.unchecked_transaction()?;
        let before = original(&tx, "project")?;
        assert_eq!(
            before
                .iter()
                .map(|item| item.id.as_str())
                .collect::<Vec<_>>(),
            ["z-embedded", "a-embedded"]
        );
        let mut newer = object("a-embedded", "project");
        newer["name"] = json!("Later legitimate write");
        store.put("object", "z-key", &newer)?;
        let borrowed = read_catalog(&tx, "project")?;
        assert_eq!(serde_json::to_vec(&before)?, serde_json::to_vec(&borrowed)?);
        assert_eq!(
            crate::framework_checks::digest(&before)?,
            crate::framework_checks::digest(&borrowed)?
        );
        tx.commit()?;
        let fresh = read_catalog(reader, "project")?;
        assert_eq!(fresh, original(reader, "project")?);
        assert_eq!(fresh[1].name, newer["name"]);
        Ok(())
    })
}

#[test]
fn candidate_catalog_keeps_late_sql_errors_before_earlier_json_errors() -> Result<()> {
    project(|store, reader| {
        store.put("object", "a-match", &object("one", "project"))?;
        let mut unrelated = object("other", "other-project");
        unrelated["tags"] = json!(false);
        store.put("object", "b-unrelated", &unrelated)?;

        let compare_error = |sql: bool| -> Result<String> {
            let old = original(reader, "project").unwrap_err();
            let new = read_catalog(reader, "project").unwrap_err();
            assert_eq!(old.is::<rusqlite::Error>(), sql);
            assert_eq!(new.is::<rusqlite::Error>(), sql);
            assert_eq!(old.is::<serde_json::Error>(), !sql);
            assert_eq!(new.is::<serde_json::Error>(), !sql);
            assert_eq!(format!("{old:#}"), format!("{new:#}"));
            Ok(format!("{new:#}"))
        };
        assert!(compare_error(false)?.contains("invalid type: boolean"));
        store.connection.execute_batch(
            "INSERT INTO entities(kind,id,value) VALUES('object','z-late',X'00');",
        )?;
        assert!(compare_error(true)?.contains("Blob"));
        store
            .connection
            .execute_batch("UPDATE entities SET value=CAST(X'FF' AS TEXT) WHERE id='z-late';")?;
        assert!(compare_error(true)?.contains("utf-8"));
        store.remove("object", "z-late")?;
        store.put("object", "a-match", &json!([]))?;
        assert!(compare_error(false)?.contains("invalid length"));
        Ok(())
    })
}
