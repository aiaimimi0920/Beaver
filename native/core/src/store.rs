use anyhow::{Context, Result};
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::Value;
use std::{fs, path::Path, sync::Arc, time::Duration};
use uuid::Uuid;

#[path = "store_event_history.rs"]
mod event_history;
pub use event_history::TaskEventWindow;

/// The schema remains readable by the existing TypeScript Store during migration.
pub struct Store {
    pub(crate) connection: Connection,
    history_identity: Uuid,
    // Close SQLite before releasing project ownership, including detached worker handles.
    _project_lock: Option<Arc<fs::File>>,
}

#[derive(Debug, Serialize, Deserialize, PartialEq)]
pub struct TaskEvent {
    pub time: String,
    pub kind: String,
    pub text: String,
}

impl Store {
    pub fn open(root: &Path) -> Result<Self> {
        fs::create_dir_all(root).context("create Beaver data directory")?;
        let connection = Connection::open(root.join("beaver.sqlite"))?;
        connection.busy_timeout(Duration::from_secs(5))?;
        connection.execute_batch("PRAGMA journal_mode=WAL;")?;
        crate::store_schema::initialize(&connection)?;
        Ok(Self {
            connection,
            history_identity: Uuid::new_v4(),
            _project_lock: None,
        })
    }

    pub(crate) fn project(connection: Connection, lock: Arc<fs::File>) -> Self {
        Self {
            connection,
            history_identity: Uuid::new_v4(),
            _project_lock: Some(lock),
        }
    }

    pub fn get<T: DeserializeOwned>(&self, kind: &str, id: &str) -> Result<Option<T>> {
        let json: Option<String> = self
            .connection
            .query_row(
                "SELECT value FROM entities WHERE kind=? AND id=?",
                params![kind, id],
                |row| row.get(0),
            )
            .optional()?;
        json.map(|s| serde_json::from_str(&s).context("invalid stored entity JSON"))
            .transpose()
    }

    pub fn list<T: DeserializeOwned>(&self, kind: &str) -> Result<Vec<T>> {
        Ok(self
            .list_with_ids::<T>(kind)?
            .into_iter()
            .map(|(_, value)| value)
            .collect())
    }

    /// List entities together with their database keys for identity validation.
    pub fn list_with_ids<T: DeserializeOwned>(&self, kind: &str) -> Result<Vec<(String, T)>> {
        let mut entities = Vec::new();
        self.visit_entities(kind, |id, value| entities.push((id, value)))?;
        Ok(entities)
    }

    /// Decode each entity in list order without retaining the full history.
    /// Visitors collect in-memory projections only; a later row can still fail.
    pub(crate) fn visit_entities<T: DeserializeOwned>(
        &self,
        kind: &str,
        mut visit: impl FnMut(String, T),
    ) -> Result<()> {
        let mut statement = self
            .connection
            .prepare("SELECT id,value FROM entities WHERE kind=? ORDER BY rowid DESC")?;
        let mut rows = statement.query([kind])?;
        while let Some(row) = rows.next()? {
            let id = row.get::<_, String>(0)?;
            // Deserialize while the row's text is valid, before stepping again.
            // Keep rusqlite's original column error for bad types or UTF-8.
            let value = match row.get_ref(1)?.as_str() {
                Ok(text) => serde_json::from_str(text)?,
                Err(_) => serde_json::from_str(&row.get::<_, String>(1)?)?,
            };
            visit(id, value);
        }
        Ok(())
    }

    pub fn put<T: Serialize>(&self, kind: &str, id: &str, value: &T) -> Result<()> {
        self.connection.execute(
            "INSERT INTO entities(kind,id,value) VALUES(?,?,?)
             ON CONFLICT(kind,id) DO UPDATE SET value=excluded.value",
            params![kind, id, serde_json::to_string(value)?],
        )?;
        Ok(())
    }

    pub fn remove(&self, kind: &str, id: &str) -> Result<()> {
        self.connection.execute(
            "DELETE FROM entities WHERE kind=? AND id=?",
            params![kind, id],
        )?;
        Ok(())
    }

    pub fn transaction<T>(&mut self, work: impl FnOnce(&Connection) -> Result<T>) -> Result<T> {
        let transaction = self
            .connection
            .transaction_with_behavior(TransactionBehavior::Immediate)?;
        let value = work(&transaction)?;
        transaction.commit()?;
        Ok(value)
    }

    pub fn event(&self, task: &str, time: &str, kind: &str, text: &str) -> Result<()> {
        const UTF16_LIMIT: usize = 32_000;
        // A UTF-8 byte count never undercounts the UTF-16 units.
        let end = if text.len() <= UTF16_LIMIT {
            text.len()
        } else {
            let mut units = 0;
            text.char_indices()
                .find_map(|(offset, ch)| {
                    units += ch.len_utf16();
                    (units > UTF16_LIMIT).then_some(offset)
                })
                .unwrap_or(text.len())
        };
        self.connection
            .prepare_cached("INSERT INTO events(task,time,kind,text) VALUES(?,?,?,?)")?
            .execute(params![task, time, kind, &text[..end]])?;
        Ok(())
    }

    pub fn events(&self, task: &str) -> Result<Vec<TaskEvent>> {
        event_history::events(&self.connection, task, None)
    }

    /// The optional cursor is a read optimization only, not a task identity or authority.
    pub fn events_window(&self, task: &str, cursor: Option<&str>) -> Result<TaskEventWindow> {
        event_history::window(&self.connection, self.history_identity, task, cursor)
    }

    /// Call only after filesystem-journal recovery and exclusive application ownership.
    pub fn recover_tasks(&mut self) -> Result<usize> {
        crate::call_log::recover(self)?;
        crate::external_run_records::recover(self)?;
        crate::framework_evidence::recover(self)?;
        crate::framework_operations::recover(self)?;
        crate::asset_task::recover_all(self)?;
        self.transaction(|connection| {
            struct Update {
                id: String,
                value: Box<str>,
                interrupted: bool,
            }

            fn prepare_update(id: String, value: &str) -> Result<Option<Update>> {
                let mut task: Value = serde_json::from_str(value)?;
                let (value, interrupted) = if task["status"] == "waitingChildren" {
                    task["planPaused"] = Value::Bool(true);
                    (task.to_string(), false)
                } else if matches!(
                    task.get("status").and_then(Value::as_str),
                    Some("running" | "queued")
                ) {
                    task["status"] = Value::String("interrupted".into());
                    task["error"] =
                        Value::String("应用退出或执行进程中断，可继续已有任务。".into());
                    (serde_json::to_string(&task)?, true)
                } else {
                    return Ok(None);
                };
                Ok(Some(Update {
                    id,
                    value: value.into_boxed_str(),
                    interrupted,
                }))
            }

            let mut updates = Vec::new();
            let mut task_error = None;
            {
                let mut statement =
                    connection.prepare("SELECT id,value FROM entities WHERE kind='task'")?;
                let rows = statement.query_map([], |row| {
                    Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
                })?;
                for row in rows {
                    let (id, value) = row?;
                    // SQL row conversion used to complete before any task was
                    // applied. Preserve its error priority without retaining
                    // every completed task's raw JSON.
                    if task_error.is_none() {
                        match prepare_update(id, &value) {
                            Ok(Some(update)) => updates.push(update),
                            Ok(None) => {}
                            Err(error) => task_error = Some(error),
                        }
                    }
                }
            }

            let mut count = 0;
            for update in updates {
                connection.execute(
                    "UPDATE entities SET value=? WHERE kind='task' AND id=?",
                    params![&*update.value, update.id],
                )?;
                count += usize::from(update.interrupted);
            }
            // Apply the preceding updates first so their SQL errors keep
            // precedence; any failure rolls back this entire task transaction.
            task_error.map_or(Ok(count), Err)
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn entity_listing_preserves_owned_keys_order_and_typed_values() -> Result<()> {
        #[derive(Debug, Deserialize, PartialEq, Serialize)]
        #[serde(deny_unknown_fields)]
        struct Checkpoint {
            label: String,
            revision: u64,
        }
        let temp = tempfile::tempdir()?;
        let store = Store::open(temp.path())?;
        let first = Checkpoint {
            label: "原场景".into(),
            revision: 1,
        };
        let latest = Checkpoint {
            label: "替换场景 🎨".into(),
            revision: u64::MAX,
        };
        assert!(store.list_with_ids::<Checkpoint>("checkpoint")?.is_empty());
        store.put("checkpoint", "z-first", &first)?;
        store.put("checkpoint", "a-older-key", &latest)?;
        assert_eq!(
            store.list_with_ids::<Checkpoint>("checkpoint")?,
            [("a-older-key".into(), latest), ("z-first".into(), first)]
        );
        store.put(
            "checkpoint",
            "z-first",
            &json!({"label":"更新","revision":9}),
        )?;
        let values: Vec<Checkpoint> = store.list("checkpoint")?;
        assert_eq!(values[0].revision, u64::MAX);
        assert_eq!(values[1].label, "更新");
        assert_eq!(values[1].revision, 9);
        Ok(())
    }

    #[test]
    fn entity_listing_keeps_column_errors_and_rejects_late_bad_json() -> Result<()> {
        use rusqlite::{types::Type, Error};
        use serde_json::error::Category;

        let temp = tempfile::tempdir()?;
        let store = Store::open(temp.path())?;
        store.connection.execute_batch(concat!(
            "INSERT INTO entities VALUES('bad-key',X'aa',X'ff');",
            "INSERT INTO entities VALUES('bad-value','one',X'ff');",
            "INSERT INTO entities VALUES('bad-key-encoding',CAST(X'ff' AS TEXT),'[');",
            "INSERT INTO entities VALUES('bad-value-encoding','one',CAST(X'ff' AS TEXT));",
            "INSERT INTO entities VALUES('bad-json','old','[');",
            "INSERT INTO entities VALUES('bad-json','recent','{}');"
        ))?;

        for (kind, index, column) in [("bad-key", 0, "id"), ("bad-value", 1, "value")] {
            let error = store.list_with_ids::<Value>(kind).unwrap_err();
            assert!(matches!(
                error.downcast_ref::<Error>(),
                Some(Error::InvalidColumnType(i, name, Type::Blob))
                    if *i == index && name == column
            ));
        }
        for (kind, index) in [("bad-key-encoding", 0), ("bad-value-encoding", 1)] {
            let error = store.list::<Value>(kind).unwrap_err();
            assert!(matches!(
                error.downcast_ref::<Error>(),
                Some(Error::Utf8Error(i, _)) if *i == index
            ));
        }
        let error = store.list_with_ids::<Value>("bad-json").unwrap_err();
        assert_eq!(
            error
                .downcast_ref::<serde_json::Error>()
                .map(serde_json::Error::classify),
            Some(Category::Eof)
        );
        assert!(store.list::<Value>("not-affected")?.is_empty());
        Ok(())
    }

    #[test]
    fn preserves_legacy_rows_and_unknown_fields() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut store = Store::open(temp.path())?;
        let task = json!({"status":"running","prompt":"世界观","future":{"keep":true}});
        store.put("task", "first", &task)?;
        store.put("task", "second", &json!({"status":"awaitingInput"}))?;
        store.put("secret", "code", &"opaque-legacy-ciphertext")?;
        assert_eq!(store.recover_tasks()?, 1);
        assert_eq!(store.recover_tasks()?, 0);
        let saved = store.get::<Value>("task", "first")?.unwrap();
        assert_eq!(saved["future"], task["future"]);
        assert_eq!(saved["status"], "interrupted");
        assert_eq!(
            store.get::<String>("secret", "code")?.unwrap(),
            "opaque-legacy-ciphertext"
        );
        assert_eq!(store.list::<Value>("task")?[0]["status"], "awaitingInput");
        drop(store);
        let reopened = Store::open(temp.path())?;
        assert_eq!(reopened.get::<Value>("task", "first")?, Some(saved));
        Ok(())
    }

    #[test]
    fn failed_transaction_rolls_back_all_writes() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut store = Store::open(temp.path())?;
        let result: Result<()> = store.transaction(|connection| {
            connection.execute("INSERT INTO entities VALUES('test','one','{}')", [])?;
            anyhow::bail!("injected failure");
        });
        assert!(result.is_err());
        assert!(store.get::<Value>("test", "one")?.is_none());
        Ok(())
    }

    #[test]
    fn events_keep_latest_five_hundred_in_chronological_order() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let store = Store::open(temp.path())?;
        for i in 0..505 {
            store.event("one", &i.to_string(), "message", "正文")?;
        }
        let events = store.events("one")?;
        assert_eq!(events.len(), 500);
        assert_eq!(events[0].time, "5");
        assert_eq!(events[499].time, "504");
        assert!(store.events("other")?.is_empty());
        Ok(())
    }
}

#[cfg(test)]
#[path = "store_event_write_tests.rs"]
mod event_write_tests;

#[cfg(test)]
#[path = "store_task_recovery_tests.rs"]
mod task_recovery_tests;
