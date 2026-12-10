use super::repository;
use crate::store::Store;
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};

pub type Record = (&'static str, String, Value);

fn write_record(db: &rusqlite::Connection, kind: &str, id: &str, data: &str) -> Result<()> {
    db.execute(
        "INSERT INTO entities(kind,id,value) VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET value=excluded.value",
        rusqlite::params![kind, id, data],
    )?;
    Ok(())
}

fn write_records(db: &rusqlite::Connection, records: Vec<Record>) -> Result<()> {
    for (kind, id, value) in records {
        write_record(db, kind, &id, &value.to_string())?;
    }
    Ok(())
}

pub fn commit(store: &mut Store, records: Vec<Record>) -> Result<()> {
    store.transaction(|db| write_records(db, records))
}

/// Serialize the same envelope/order as `record` without cloning its result.
struct BorrowedReceipt<'a> {
    fields: &'a serde_json::Map<String, Value>,
    result: &'a Value,
}

impl serde::Serialize for BorrowedReceipt<'_> {
    fn serialize<S: serde::Serializer>(
        &self,
        serializer: S,
    ) -> std::result::Result<S::Ok, S::Error> {
        serializer.collect_map(
            self.fields
                .iter()
                .map(|(key, value)| (key, if key == "result" { self.result } else { value })),
        )
    }
}

fn read_receipt(store: &Store, key: &str) -> Result<Option<Value>> {
    use rusqlite::OptionalExtension;
    let parsed = store
        .connection
        .query_row(
            "SELECT value FROM entities WHERE kind=? AND id=?",
            ["validationRequest", key],
            |row| {
                // Borrow only for the duration of this cursor; the returned JSON
                // owns its contents. Preserve Store's original non-TEXT/UTF-8 errors.
                let result = match row.get_ref(0)?.as_str() {
                    Ok(text) => serde_json::from_str(text),
                    Err(_) => serde_json::from_str(&row.get::<_, String>(0)?),
                };
                Ok(result)
            },
        )
        .optional()?;
    parsed
        .map(|value| value.context("invalid stored entity JSON"))
        .transpose()
}

pub struct Request {
    key: String,
    hash: String,
    project_id: String,
}

impl Request {
    pub fn new(method: &str, input: &Value) -> Result<Self> {
        let id = input["requestId"]
            .as_str()
            .context("A requestId is required for mutations")?;
        if id.is_empty() || id.len() > 100 {
            bail!("Invalid requestId");
        }
        let project_id = input["projectId"]
            .as_str()
            .filter(|id| !id.is_empty())
            .context("A projectId is required for mutations")?;
        Ok(Self {
            key: repository::digest(&json!([input["projectId"], id]))?,
            hash: repository::digest(&json!([method, input]))?,
            project_id: project_id.into(),
        })
    }

    pub fn replay(&self, store: &Store) -> Result<Option<Value>> {
        let record = read_receipt(store, &self.key)?;
        if let Some(mut record) = record {
            if record
                .get("projectId")
                .is_some_and(|id| id != &self.project_id)
            {
                bail!("Validation request belongs to another project");
            }
            if record["hash"] != self.hash {
                bail!("requestId was already used with different parameters");
            }
            return Ok(Some(
                record
                    .as_object_mut()
                    .and_then(|fields| fields.remove("result"))
                    .unwrap_or(Value::Null),
            ));
        }
        Ok(None)
    }

    pub fn record(&self, result: &Value) -> Record {
        (
            "validationRequest",
            self.key.clone(),
            json!({"projectId":self.project_id,"hash":self.hash,"result":result}),
        )
    }

    pub fn finish(&self, store: &mut Store, result: Value, records: Vec<Record>) -> Result<Value> {
        let (kind, id, fields) = self.record(&Value::Null);
        store.transaction(|db| {
            // The receipt remains last in the same transaction.
            write_records(db, records)?;
            let receipt = BorrowedReceipt {
                fields: fields.as_object().context("Invalid validation receipt")?,
                result: &result,
            };
            write_record(db, kind, &id, &serde_json::to_string(&receipt)?)
        })?;
        Ok(result)
    }
}

#[cfg(test)]
#[path = "requests_tests.rs"]
mod tests;
