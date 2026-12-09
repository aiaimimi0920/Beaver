//! Frozen viewer frames may authorize only follow-up work for their exact published version.
use super::{storage, tasks, transact, State};
use crate::project_runtime::ProjectRuntime;
use anyhow::{ensure, Context, Result};
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};
use serde_json::Value;

#[path = "object_publication_frame_choices.rs"]
mod choices;
pub use choices::list_choices;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Reference {
    pub run_id: String,
    pub frame_id: String,
}

pub(crate) fn resolve(
    db: &Connection,
    project: &str,
    object: &str,
    version: &str,
    reference: &Reference,
) -> Result<Value> {
    let item = load(db, project, reference)?;
    verify_target(&item, object, version)?;
    Ok(item)
}

fn verify_target(item: &Value, object: &str, version: &str) -> Result<()> {
    let target = &item["source"]["target"];
    ensure!(
        target["objectId"] == object
            && target["versionId"] == version
            && target.get("attemptId").is_none(),
        "PREVIEW_FEEDBACK_SOURCE_MISMATCH"
    );
    Ok(())
}

pub(crate) fn load(db: &Connection, project: &str, reference: &Reference) -> Result<Value> {
    #[cfg(test)]
    OBSERVED_LOADS.with(|loads| {
        if let Some(observed) = loads.borrow_mut().as_mut() {
            observed.push(reference.clone());
        }
    });
    ensure!(
        valid_reference(reference),
        "INVALID_PREVIEW_FRAME_REFERENCE"
    );
    let item = read_archive(db, reference)?
        .into_iter()
        .find(|item| item["id"] == reference.frame_id)
        .context("PREVIEW_SAVED_NOT_FOUND")?;
    verify_item(db, project, reference, &item)?;
    Ok(item)
}

fn valid_reference(reference: &Reference) -> bool {
    crate::object_task_types::valid_id(&reference.run_id)
        && crate::object_task_types::valid_id(&reference.frame_id)
}

fn read_archive(db: &Connection, reference: &Reference) -> Result<Vec<Value>> {
    #[cfg(test)]
    list_tests::observe_archive_row();
    tasks::read::<Vec<Value>>(db, "objectPreviewFrames", &reference.run_id)?
        .context("PREVIEW_SAVED_NOT_FOUND")
}

fn verify_item(db: &Connection, project: &str, reference: &Reference, item: &Value) -> Result<()> {
    let run = tasks::read::<Value>(db, "validationRun", &reference.run_id)?
        .context("PREVIEW_RUN_NOT_FOUND")?;
    let target = &item["source"]["target"];
    ensure!(
        item["projectId"] == project
            && item["runId"] == reference.run_id
            && item["source"]["runId"] == reference.run_id
            && run["id"] == reference.run_id
            && run["projectId"] == project
            && run["kind"] == "objectPreview"
            && run["status"] == "completed"
            && item["snapshotId"] == run["snapshotId"]
            && target["projectId"] == project,
        "PREVIEW_FEEDBACK_SOURCE_MISMATCH"
    );
    let path = target["path"].as_str().context("PREVIEW_SOURCE_MISSING")?;
    ensure!(
        target["sha256"].is_string() && run["snapshot"][path] == target["sha256"],
        "PREVIEW_SOURCE_HASH_MISMATCH"
    );
    crate::validation::preview_frames::validate_saved(item)?;
    ensure!(
        item.get("selection").is_some(),
        "PREVIEW_FEEDBACK_SELECTION_REQUIRED"
    );
    Ok(())
}

pub fn list(runtime: &ProjectRuntime, project: &str, publication: &str) -> Result<Vec<Value>> {
    list_exact(runtime, project, publication, None)
}

pub fn list_exact(
    runtime: &ProjectRuntime,
    project: &str,
    publication: &str,
    reference: Option<&Reference>,
) -> Result<Vec<Value>> {
    super::validate(runtime, project, publication)?;
    transact(runtime, |db| {
        let saved =
            storage::read(db, project, publication)?.context("OBJECT_PUBLICATION_NOT_FOUND")?;
        ensure!(
            saved.operation.state == State::Published,
            "OBJECT_PUBLICATION_NOT_PUBLISHED"
        );
        let object = &saved.operation.request.target.object_id;
        let version = &saved.operation.version_id;
        if let Some(reference) = reference {
            return Ok(vec![resolve(db, project, object, version, reference)?]);
        }
        list_available(db, project, object, version)
    })
}

fn list_available(
    db: &Connection,
    project: &str,
    object: &str,
    version: &str,
) -> Result<Vec<Value>> {
    // Select only references before decoding PNGs.
    let mut query = db.prepare(
        "SELECT json_extract(frame.value, '$.runId'), json_extract(frame.value, '$.id')
             FROM entities AS archive, json_each(archive.value) AS frame
             WHERE archive.kind = 'objectPreviewFrames'
               AND json_extract(frame.value, '$.source.target.projectId') = ?
               AND json_extract(frame.value, '$.source.target.objectId') = ?
               AND json_extract(frame.value, '$.source.target.versionId') = ?
               AND json_type(frame.value, '$.selection') = 'object'
             ORDER BY json_extract(frame.value, '$.savedAt') DESC,
                      json_extract(frame.value, '$.id') DESC LIMIT 8",
    )?;
    let references = query
        .query_map(params![project, object, version], |row| {
            Ok(Reference {
                run_id: row.get(0)?,
                frame_id: row.get(1)?,
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    load_in_order(db, project, &references, |item| {
        verify_target(item, object, version)
    })
}

/// Load consecutive references to one archive together without reordering
/// validation or carrying any materialized archive beyond this transaction.
pub(crate) fn load_in_order(
    db: &Connection,
    project: &str,
    references: &[Reference],
    verify_scope: impl Fn(&Value) -> Result<()>,
) -> Result<Vec<Value>> {
    let mut result = Vec::new();
    let mut remaining = references;
    while let Some(first) = remaining.first() {
        let count = remaining
            .iter()
            .take_while(|reference| reference.run_id == first.run_id)
            .count();
        let (group, rest) = remaining.split_at(count);
        if group.len() == 1 {
            let item = load(db, project, first)?;
            verify_scope(&item)?;
            result.push(item);
        } else {
            append_group(db, project, group, &verify_scope, &mut result)?;
        }
        remaining = rest;
    }
    Ok(result)
}

// The caller holds one SQLite transaction. Keep only one archive at a time
// and authenticate each selected frame in the original query order.
fn append_group(
    db: &Connection,
    project: &str,
    references: &[Reference],
    verify_scope: &impl Fn(&Value) -> Result<()>,
    result: &mut Vec<Value>,
) -> Result<()> {
    let first = &references[0];
    ensure!(valid_reference(first), "INVALID_PREVIEW_FRAME_REFERENCE");
    let mut archive = read_archive(db, first)?;
    archive.retain(|item| references.iter().any(|r| item["id"] == r.frame_id));
    for (index, reference) in references.iter().enumerate() {
        ensure!(
            valid_reference(reference),
            "INVALID_PREVIEW_FRAME_REFERENCE"
        );
        let entry = archive
            .iter_mut()
            .find(|item| item["id"] == reference.frame_id)
            .context("PREVIEW_SAVED_NOT_FOUND")?;
        // When a legacy archive repeats a reference, keep its first match
        // until the last request for it. Other entries can move out directly.
        let item = if references[index + 1..]
            .iter()
            .any(|later| later.frame_id == reference.frame_id)
        {
            entry.clone()
        } else {
            std::mem::take(entry)
        };
        verify_item(db, project, reference, &item)?;
        verify_scope(&item)?;
        result.push(item);
    }
    Ok(())
}

#[cfg(test)]
#[path = "object_publication_frame_list_tests.rs"]
mod list_tests;

#[cfg(test)]
pub(crate) use list_tests::observe_archive_rows;

#[cfg(test)]
thread_local! {
    static OBSERVED_LOADS: std::cell::RefCell<Option<Vec<Reference>>> =
        const { std::cell::RefCell::new(None) };
}

/// Attribute load attempts only to one synchronous test operation on its thread.
#[cfg(test)]
pub(crate) fn observe_archive_loads<T>(work: impl FnOnce() -> T) -> (T, Vec<Reference>) {
    struct Reset;
    impl Drop for Reset {
        fn drop(&mut self) {
            OBSERVED_LOADS.with(|loads| {
                loads.borrow_mut().take();
            });
        }
    }
    OBSERVED_LOADS.with(|loads| {
        let mut loads = loads.borrow_mut();
        assert!(loads.is_none(), "nested archive load observations");
        *loads = Some(Vec::new());
    });
    let _reset = Reset;
    let result = work();
    let reads = OBSERVED_LOADS.with(|loads| loads.borrow_mut().take().unwrap());
    (result, reads)
}
