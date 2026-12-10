//! One transactional review of queue order, eligibility and optimistic version.
use crate::{
    object_task_coarse_dispatch, object_task_dispatch,
    object_task_queue::{self as queue, claim},
    object_task_storage as storage,
    object_task_types::{RunRecord, TaskRecord},
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Result};
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::HashSet;

pub(crate) const ORDER_KIND: &str = "object_task_queue_order_revision";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Item {
    pub task_id: String,
    pub object_id: String,
    pub title: String,
    pub state: String,
    pub blockers: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct View {
    pub project_id: String,
    pub version: String,
    pub items: Vec<Item>,
}

pub fn get(runtime: &ProjectRuntime, project_id: &str) -> Result<View> {
    ensure!(
        project_id == runtime.project_id(),
        "PROJECT_RUNTIME_MISMATCH"
    );
    let handle = runtime.store();
    let mut store = handle
        .lock()
        .map_err(|_| anyhow::anyhow!("object task store lock poisoned"))?;
    store.transaction(|connection| read_in(connection, project_id))
}

pub(crate) fn read_in(connection: &Connection, project_id: &str) -> Result<View> {
    let entries = queue::list_in(connection, project_id)?;
    let tasks: Vec<_> = storage::all_tasks(connection)?
        .into_iter()
        .filter(|task| task.project_id == project_id)
        .collect();
    let controls = object_task_dispatch::snapshot_in(connection, &tasks)?;
    let coarse = object_task_coarse_dispatch::snapshot_in(connection, &tasks)?;
    let mut held = HashSet::new();
    let mut records = Vec::new();
    for entry in &entries {
        let (task, run) = claim::read_medium(connection, project_id, &entry.task_id)?;
        claim::validate_state(entry, &task, &run)?;
        if entry.holds_object() {
            ensure!(
                held.insert(run.object_id.clone()),
                "OBJECT_TASK_QUEUE_MULTIPLE_OWNERS"
            );
        }
        records.push((task, run));
    }
    let order_revision = storage::read::<u64>(connection, ORDER_KIND, project_id)?.unwrap_or(0);
    // Include eligibility/identity records, not only positions: claims, cancellation,
    // definition changes and pause changes all invalidate an outstanding review.
    let version = review_version((
        order_revision,
        &entries,
        &tasks,
        &records,
        &controls,
        &coarse,
    ))?;
    let mut heads = HashSet::new();
    let mut items = Vec::new();
    for (entry, (task, run)) in entries.iter().zip(records) {
        let mut blockers = Vec::new();
        if entry.state == "queued" {
            if held.contains(&run.object_id) {
                blockers.push("objectHeld".into());
            }
            if !heads.insert(run.object_id.clone()) {
                blockers.push("earlierQueued".into());
            }
            if object_task_dispatch::read_in(connection, &task, &run)?.paused {
                blockers.push("paused".into());
            }
            if object_task_coarse_dispatch::parent_paused(connection, &task)? {
                blockers.push("coarsePaused".into());
            }
            if task.depends_on.iter().any(|id| {
                !tasks
                    .iter()
                    .any(|dependency| dependency.id == *id && dependency.status == "accepted")
            }) {
                blockers.push("dependencies".into());
            }
        }
        items.push(Item {
            task_id: task.id,
            object_id: run.object_id,
            title: task.title,
            state: entry.state.clone(),
            blockers,
        });
    }
    Ok(View {
        project_id: project_id.into(),
        version,
        items,
    })
}

// The persisted review commitment remains the original six-element JSON tuple.
type ReviewInput<'a> = (
    u64,
    &'a [queue::QueueEntry],
    &'a [TaskRecord],
    &'a [(TaskRecord, RunRecord)],
    &'a [object_task_dispatch::Control],
    &'a [object_task_coarse_dispatch::Control],
);

fn review_version(input: ReviewInput<'_>) -> Result<String> {
    let mut digest = Sha256::new();
    if input.2.len() <= 4 {
        digest.update(serde_json::to_vec(&input)?);
    } else {
        write_review(input, |bytes| digest.update(bytes))?;
    }
    Ok(format!("{:x}", digest.finalize()))
}

// Only the tuple and nested array delimiters are emitted here. Serde still
// encodes every row in its original order into one reusable row-sized buffer.
fn write_review(
    (revision, entries, tasks, records, controls, coarse): ReviewInput<'_>,
    mut emit: impl FnMut(&[u8]),
) -> Result<()> {
    let mut row = vec![b'['];
    serde_json::to_writer(&mut row, &revision)?;
    emit(&row);
    write_rows(entries, &mut row, &mut emit)?;
    write_rows(tasks, &mut row, &mut emit)?;
    write_rows(records, &mut row, &mut emit)?;
    write_rows(controls, &mut row, &mut emit)?;
    write_rows(coarse, &mut row, &mut emit)?;
    emit(b"]");
    Ok(())
}

fn write_rows(
    rows: &[impl Serialize],
    row: &mut Vec<u8>,
    mut emit: impl FnMut(&[u8]),
) -> Result<()> {
    emit(b",[");
    for (index, value) in rows.iter().enumerate() {
        row.clear();
        if index != 0 {
            row.push(b',');
        }
        serde_json::to_writer(&mut *row, value)?;
        emit(row);
    }
    emit(b"]");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        object_catalog_test_fixture::Fixture,
        object_task_queue_reorder::{reorder, Request},
        object_tasks,
        project_storage::ProjectStore,
    };
    use serde_json::json;

    const PROJECT: &str = "project-1";

    fn legacy_version(runtime: &ProjectRuntime) -> Result<String> {
        runtime.store().lock().unwrap().transaction(|connection| {
            let entries = queue::list_in(connection, PROJECT)?;
            let tasks: Vec<_> = storage::all_tasks(connection)?
                .into_iter()
                .filter(|task| task.project_id == PROJECT)
                .collect();
            let records = entries
                .iter()
                .map(|entry| claim::read_medium(connection, PROJECT, &entry.task_id))
                .collect::<Result<Vec<_>>>()?;
            let controls = object_task_dispatch::snapshot_in(connection, &tasks)?;
            let coarse = object_task_coarse_dispatch::snapshot_in(connection, &tasks)?;
            let revision = storage::read::<u64>(connection, ORDER_KIND, PROJECT)?.unwrap_or(0);
            for number in [revision, u64::MAX] {
                let input: ReviewInput<'_> =
                    (number, &entries, &tasks, &records, &controls, &coarse);
                let bytes = serde_json::to_vec(&input)?;
                let mut chunks = Vec::new();
                write_review(input, |chunk| chunks.extend_from_slice(chunk))?;
                assert_eq!(chunks, bytes);
            }
            Ok(format!(
                "{:x}",
                Sha256::digest(serde_json::to_vec(&(
                    revision, &entries, &tasks, &records, &controls, &coarse,
                ))?)
            ))
        })
    }

    #[test]
    fn canonical_queue_review_matches_original_bytes_and_keeps_cas() -> Result<()> {
        let f = Fixture::new()?;
        assert_eq!(
            get(&f.runtime, PROJECT)?.version,
            "759a448b2977fdb8a94c3cfef78a128c9cb584e2aca3617e7975462cba63ec35",
        );
        assert_eq!(
            get(&f.runtime, PROJECT)?.version,
            legacy_version(&f.runtime)?
        );

        let mut definitions = Vec::new();
        for (id, position) in [("root", 0), ("history", 1), ("note", 2)] {
            definitions.push(json!({
                "id":id,"granularity":"coarse","position":position,
                "title":"布置 🦝","prompt":"Exact owner brief: \"原图\" \\ board\n保持",
                "acceptance":"unchanged",
            }));
        }
        for (id, object, position) in [
            ("head", "town", 3),
            ("second", "woods", 4),
            ("peer", "ocean", 5),
        ] {
            definitions.push(json!({
                "id":id,"granularity":"medium","position":position,
                "objectId":object,"parentTaskId":"root",
                "title":format!("Asset {id}"),"prompt":"可编辑\nPreserve existing setup",
                "acceptance":"Ready","baseline":{"basePolicy":"empty"},
            }));
        }
        let draft = object_tasks::save_draft(
            &f.runtime,
            &serde_json::from_value(json!({
                "projectId":PROJECT,"draftId":"draft-queue","expectedRevision":0,"expectedPlanRevision":0,
                "plan":{
                    "objects":[{"id":"town","name":"Town"},{"id":"woods","name":"Woods"},
                               {"id":"ocean","name":"Ocean"}],"tasks":definitions,
                },
            }))?,
        )?;
        object_tasks::commit(
            &f.runtime,
            &object_tasks::CommitRequest {
                project_id: PROJECT.into(),
                request_id: "commit-queue".into(),
                draft_id: draft.id,
                expected_draft_revision: draft.revision,
                expected_plan_revision: 0,
            },
        )?;
        queue::enqueue(
            &f.runtime,
            PROJECT,
            &["head".into(), "second".into(), "peer".into()],
        )?;
        let old_review = legacy_version(&f.runtime)?;
        assert_eq!(get(&f.runtime, PROJECT)?.version, old_review);
        let request = Request {
            project_id: PROJECT.into(),
            request_id: "move".into(),
            expected_version: old_review,
            task_id: "second".into(),
            previous_task_id: None,
            next_task_id: Some("head".into()),
        };
        let receipt = reorder(&f.runtime, &request)?;
        assert_eq!(receipt.result.items[0].task_id, "second");
        assert_eq!(receipt.result.version, legacy_version(&f.runtime)?);

        let peer = object_tasks::get_task(&f.runtime, PROJECT, "peer")?.unwrap();
        object_task_dispatch::set_paused(
            &f.runtime,
            &object_task_dispatch::SetPausedRequest {
                project_id: PROJECT.into(),
                task_id: peer.id,
                object_id: peer.object_id.unwrap(),
                run_id: peer.run_id.unwrap(),
                request_id: "pause-peer".into(),
                expected_task_revision: peer.revision,
                expected_control_revision: 0,
                paused: true,
            },
        )?;
        let root = object_tasks::get_task(&f.runtime, PROJECT, "root")?.unwrap();
        object_task_coarse_dispatch::set_paused(
            &f.runtime,
            &object_task_coarse_dispatch::SetPausedRequest {
                project_id: PROJECT.into(),
                task_id: root.id,
                request_id: "control-root".into(),
                expected_task_revision: root.revision,
                expected_control_revision: 0,
                paused: false,
            },
        )?;
        let claim = queue::claim_next(&f.runtime, PROJECT, "creative-worker")?.unwrap();
        assert_eq!(claim.task.id, "second");
        let reviewed = get(&f.runtime, PROJECT)?;
        assert_eq!(reviewed.version, legacy_version(&f.runtime)?);
        // An older view can drive reorder, and replay is still the original
        // receipt after mutable control and ownership fields change.
        assert_eq!(reorder(&f.runtime, &request)?, receipt);

        let peer = Connection::open(f.temp.path().join(".beaver/project.sqlite"))?;
        assert_eq!(
            peer.execute(
                "UPDATE entities SET value=json_set(value,'$.prompt',?)
             WHERE kind='object_task' AND id='history'",
                ["Second connection changed historical context"],
            )?,
            1
        );
        let current = get(&f.runtime, PROJECT)?;
        assert_eq!(current.items, reviewed.items);
        assert_ne!(current.version, reviewed.version);
        assert_eq!(current.version, legacy_version(&f.runtime)?);
        let mut stale = request.clone();
        stale.request_id = "stale-move".into();
        stale.expected_version = reviewed.version;
        assert_eq!(
            reorder(&f.runtime, &stale).unwrap_err().to_string(),
            "OBJECT_TASK_QUEUE_VERSION_CONFLICT",
        );
        assert_eq!(get(&f.runtime, PROJECT)?, current);

        let original: String = peer.query_row(
            "SELECT value FROM entities WHERE kind='object_task' AND id='history'",
            [],
            |row| row.get(0),
        )?;
        peer.execute(
            "UPDATE entities SET value='{' WHERE kind='object_task' AND id='history'",
            [],
        )?;
        let actual = get(&f.runtime, PROJECT).unwrap_err();
        assert_eq!(
            actual.to_string(),
            legacy_version(&f.runtime).unwrap_err().to_string()
        );
        peer.execute(
            "UPDATE entities SET value=? WHERE kind='object_task' AND id='history'",
            [original],
        )?;
        drop(peer);
        let Fixture { runtime, temp } = f;
        drop(runtime);
        let reopened = ProjectStore::open(temp.path(), PROJECT)?.into_runtime();
        assert_eq!(get(&reopened, PROJECT)?, current);
        assert_eq!(reorder(&reopened, &request)?, receipt);
        Ok(())
    }
}
