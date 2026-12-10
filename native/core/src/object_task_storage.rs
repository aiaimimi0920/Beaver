use crate::object_task_types::{PlanState, RunRecord, TaskRecord};
use anyhow::Result;
use rusqlite::{params, Connection, OptionalExtension};
use serde::{de::DeserializeOwned, Serialize};

pub(crate) const TASK_KIND: &str = "object_task";
pub(crate) const RUN_KIND: &str = "object_run";
pub(crate) const DRAFT_KIND: &str = "object_task_draft";
pub(crate) const STATE_KIND: &str = "object_task_plan_state";
pub(crate) const RECEIPT_KIND: &str = "object_task_commit_receipt";
pub(crate) const CANCEL_RECEIPT_KIND: &str = "object_task_cancel_receipt";
pub(crate) const REVISION_KIND: &str = "object_task_definition_revision";

pub(crate) fn read<T: DeserializeOwned>(
    connection: &Connection,
    kind: &str,
    id: &str,
) -> Result<Option<T>> {
    let value = connection
        .query_row(
            "SELECT value FROM entities WHERE kind=? AND id=?",
            params![kind, id],
            |row| {
                // Parse while SQLite still owns validated TEXT. For other types
                // or invalid UTF-8 keep rusqlite's original column conversion error.
                let value = match row.get_ref(0)?.as_str() {
                    Ok(text) => serde_json::from_str(text),
                    Err(_) => serde_json::from_str(&row.get::<_, String>(0)?),
                };
                Ok(value)
            },
        )
        .optional()?;
    value.transpose().map_err(Into::into)
}

pub(crate) fn insert<T: Serialize>(
    connection: &Connection,
    kind: &str,
    id: &str,
    value: &T,
) -> Result<()> {
    connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES(?,?,?)",
        params![kind, id, serde_json::to_string(value)?],
    )?;
    Ok(())
}

pub(crate) fn replace<T: Serialize>(
    connection: &Connection,
    kind: &str,
    id: &str,
    value: &T,
) -> Result<()> {
    connection.execute(
        "INSERT INTO entities(kind,id,value) VALUES(?,?,?)
         ON CONFLICT(kind,id) DO UPDATE SET value=excluded.value",
        params![kind, id, serde_json::to_string(value)?],
    )?;
    Ok(())
}

pub(crate) fn plan_state(connection: &Connection, project_id: &str) -> Result<PlanState> {
    Ok(
        read::<PlanState>(connection, STATE_KIND, project_id)?.unwrap_or(PlanState {
            project_id: project_id.to_owned(),
            revision: 0,
            assumptions: vec![],
        }),
    )
}

pub(crate) fn all_tasks(connection: &Connection) -> Result<Vec<TaskRecord>> {
    read_all(connection, TASK_KIND)
}

pub(crate) fn all_runs(connection: &Connection) -> Result<Vec<RunRecord>> {
    read_all(connection, RUN_KIND)
}

pub(crate) fn read_all<T: DeserializeOwned>(connection: &Connection, kind: &str) -> Result<Vec<T>> {
    read_matching(connection, kind, |_| true)
}

/// Decode every row in the original order, retaining only matching records.
pub(crate) fn read_matching<T: DeserializeOwned>(
    connection: &Connection,
    kind: &str,
    mut matches: impl FnMut(&T) -> bool,
) -> Result<Vec<T>> {
    let mut statement =
        connection.prepare("SELECT value FROM entities WHERE kind=? ORDER BY id")?;
    let rows = statement.query_map([kind], |row| row.get::<_, String>(0))?;
    let mut records = Vec::new();
    for row in rows {
        let record = serde_json::from_str(&row?)?;
        if matches(&record) {
            records.push(record);
        }
    }
    Ok(records)
}

#[cfg(test)]
mod read_tests {
    use super::*;
    use crate::{object_task_types::Draft, store::Store};
    use rusqlite::types::Type;
    use serde_json::{json, Value};

    #[test]
    fn keyed_read_keeps_typed_content_and_original_sqlite_errors() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut store = Store::open(temp.path())?;
        let draft: Draft = serde_json::from_value(json!({
            "projectId":"project-a","id":"draft-a","revision":1,"planRevision":0,
            "plan":{"tasks":[],"assumptions":[]}
        }))?;
        store.transaction(|db| {
            db.execute(
                "INSERT INTO entities(kind,id,value) VALUES(?,?,?)",
                params![
                    "object_task_draft",
                    "draft-a",
                    serde_json::to_string(&draft)?
                ],
            )?;
            db.execute(
                "INSERT INTO entities(kind,id,value) VALUES(?,?,X'414243')",
                params!["object_task_draft", "other"],
            )?;
            db.execute(
                "INSERT INTO entities(kind,id,value) VALUES(?,?,CAST(X'FF61' AS TEXT))",
                params!["object_task_draft", "invalid-utf8"],
            )?;
            let deep = "[".repeat(129) + "0" + &"]".repeat(129);
            db.execute(
                "INSERT INTO entities(kind,id,value) VALUES(?,?,?)",
                params!["object_task_draft", "too-deep", deep],
            )?;

            assert_eq!(
                read::<Draft>(db, "object_task_draft", "draft-a")?,
                Some(draft.clone())
            );
            assert!(read::<Draft>(db, "object_task_draft", "does-not-exist")?.is_none());
            assert!(read::<Draft>(db, "object_run", "draft-a")?.is_none());
            let blob = read::<Draft>(db, "object_task_draft", "other").unwrap_err();
            assert!(matches!(blob.downcast_ref::<rusqlite::Error>(),
                Some(rusqlite::Error::InvalidColumnType(0, name, Type::Blob)) if name == "value"
            ));
            let utf8 = read::<Draft>(db, "object_task_draft", "invalid-utf8").unwrap_err();
            let sqlite_column = db.query_row(
                "SELECT value FROM entities WHERE kind='object_task_draft' AND id='invalid-utf8'",
                [],
                |row| row.get::<_, String>(0),
            ).unwrap_err();
            assert_eq!(utf8.downcast_ref::<rusqlite::Error>(), Some(&sqlite_column));
            let malformed = read::<Value>(db, "object_task_draft", "too-deep").unwrap_err();
            let malformed = malformed.downcast_ref::<serde_json::Error>().unwrap();
            assert!(malformed.is_syntax() && malformed.to_string().contains("recursion limit"));

            db.execute_batch("SAVEPOINT nested_read;")?;
            let mut changed = draft.clone();
            changed.revision = 2;
            db.execute(
                "UPDATE entities SET value=? WHERE kind=? AND id=?",
                params![
                    serde_json::to_string(&changed)?,
                    "object_task_draft",
                    "draft-a"
                ],
            )?;
            assert_eq!(
                read::<Draft>(db, "object_task_draft", "draft-a")?,
                Some(changed)
            );
            db.execute_batch("ROLLBACK TO nested_read; RELEASE nested_read;")?;
            assert_eq!(
                read::<Draft>(db, "object_task_draft", "draft-a")?,
                Some(draft)
            );
            assert!(
                !db.is_autocommit(),
                "read must not end the caller's transaction"
            );
            Ok(())
        })
    }
}
