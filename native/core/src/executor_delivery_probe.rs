//! Heartbeats need one delivery bit, not the task's frozen workspace snapshots.
use crate::store::Store;
use rusqlite::OptionalExtension;
use serde_json::Value;
use std::sync::Mutex;

const WAITING: &str = "SELECT CASE
    WHEN typeof(value)='text' AND json_valid(value) THEN (
      SELECT CASE count(*) WHEN 0 THEN 0 WHEN 1 THEN max(type='text') ELSE NULL END
      FROM json_each(entities.value) WHERE key='waitingDelivery'
    )
    ELSE NULL
  END FROM entities WHERE kind='task' AND id=?1";

pub(super) fn waiting(store: &Mutex<Store>, task_id: &str) -> Result<bool, String> {
    let store = store.lock().map_err(|_| "数据库锁不可用")?;
    let delivery: Option<Option<bool>> = store
        .connection
        .prepare_cached(WAITING)
        .and_then(|mut statement| statement.query_row([task_id], |row| row.get(0)).optional())
        .map_err(|error| error.to_string())?;
    match delivery {
        Some(Some(pending)) => Ok(pending),
        None => Err("任务不存在".into()),
        // Keep the normal persisted-JSON error; duplicated keys also retain
        // serde_json's last-value semantics rather than picking SQLite's first.
        Some(None) => store
            .get::<Value>("task", task_id)
            .map_err(|error| error.to_string())?
            .map(|task| task["waitingDelivery"].is_string())
            .ok_or_else(|| "任务不存在".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use anyhow::Result;
    use rusqlite::types::ValueRef;
    use serde_json::json;
    use std::collections::BTreeMap;

    #[test]
    fn heartbeat_observes_delivery_and_clear_without_returning_the_task_payload() -> Result<()> {
        let home = tempfile::tempdir()?;
        let store = Mutex::new(Store::open(home.path())?);
        let baseline = (0..10_000)
            .map(|index| (format!("assets/mesh-{index}.dat"), "a".repeat(64)))
            .collect::<BTreeMap<_, _>>();
        let mut task = json!({"baseline":baseline});
        task["waitingDelivery"] = json!("review");
        {
            let db = store.lock().unwrap();
            db.put("task", "t", &task)?;
            // A different task's pending delivery must not interrupt this one.
            db.put("task", "other", &json!({"waitingDelivery":"different"}))?;
            let old_bytes: u64 = db.connection.query_row(
                "SELECT length(CAST(value AS BLOB)) FROM entities WHERE kind='task' AND id='t'",
                [],
                |row| row.get(0),
            )?;
            assert!(old_bytes > 800_000);
            assert!(db.connection.query_row(WAITING, ["t"], |row| {
                Ok(matches!(row.get_ref(0)?, ValueRef::Integer(1)))
            })?);
        }
        assert!(waiting(&store, "t").map_err(anyhow::Error::msg)?);
        for value in [Value::Null, json!(false), json!(42), json!([]), json!({})] {
            task["waitingDelivery"] = value;
            store.lock().unwrap().put("task", "t", &task)?;
            assert!(!waiting(&store, "t").map_err(anyhow::Error::msg)?);
        }
        task.as_object_mut().unwrap().remove("waitingDelivery");
        store.lock().unwrap().put("task", "t", &task)?;
        assert!(!waiting(&store, "t").map_err(anyhow::Error::msg)?);
        Ok(())
    }

    #[test]
    fn probe_preserves_missing_corrupt_and_ambiguous_task_behavior() -> Result<()> {
        let home = tempfile::tempdir()?;
        let store = Mutex::new(Store::open(home.path())?);
        assert_eq!(waiting(&store, "missing").unwrap_err(), "任务不存在");
        for (raw, expected) in [
            ("{", None),
            ("{waitingDelivery: 'sqlite-only'}", None),
            (
                r#"{"waitingDelivery":"old","waitingDelivery":null}"#,
                Some(false),
            ),
            (
                r#"{"waitingDelivery":null,"waitingDelivery":"new"}"#,
                Some(true),
            ),
            (r#"{"unrelated":{"waitingDelivery":"nested"}}"#, Some(false)),
            ("42", Some(false)),
        ] {
            store.lock().unwrap().connection.execute(
                "INSERT INTO entities(kind,id,value) VALUES('task','t',?)
                 ON CONFLICT(kind,id) DO UPDATE SET value=excluded.value",
                [raw],
            )?;
            let state = waiting(&store, "t");
            if let Some(expected) = expected {
                assert_eq!(state, Ok(expected), "{raw}");
            } else {
                assert_eq!(state.unwrap_err(), "invalid stored entity JSON", "{raw}");
            }
        }
        Ok(())
    }
}
