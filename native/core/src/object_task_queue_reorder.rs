//! Adjacent-anchor move with immutable receipt and transaction-local CAS.
use crate::{
    object_task_queue::{self as queue, QUEUE_KIND},
    object_task_queue_view::{self as view, View, ORDER_KIND},
    object_task_storage as storage,
    object_task_types::valid_id,
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};

const RECEIPT_KIND: &str = "object_task_queue_reorder_receipt";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Request {
    pub project_id: String,
    pub request_id: String,
    pub expected_version: String,
    pub task_id: String,
    pub previous_task_id: Option<String>,
    pub next_task_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Receipt {
    pub request: Request,
    pub result: View,
}

pub(crate) fn move_ids(view: &View, request: &Request) -> Result<Vec<String>> {
    let queued: Vec<_> = view
        .items
        .iter()
        .filter(|item| item.state == "queued")
        .collect();
    ensure!(
        queued.iter().any(|item| item.task_id == request.task_id),
        "OBJECT_TASK_QUEUE_NOT_REORDERABLE"
    );
    let mut ids: Vec<_> = queued
        .iter()
        .filter(|item| item.task_id != request.task_id)
        .map(|item| item.task_id.clone())
        .collect();
    let index = match &request.previous_task_id {
        None => 0,
        Some(id) => {
            ids.iter()
                .position(|current| current == id)
                .context("OBJECT_TASK_QUEUE_ANCHOR_CONFLICT")?
                + 1
        }
    };
    ensure!(
        ids.get(index) == request.next_task_id.as_ref(),
        "OBJECT_TASK_QUEUE_ANCHOR_CONFLICT"
    );
    ids.insert(index, request.task_id.clone());
    let mut distinct = HashSet::new();
    let blocked: Vec<_> = queued
        .into_iter()
        .filter(|head| distinct.insert(head.object_id.as_str()) && !head.blockers.is_empty())
        .collect();
    if ids.len() <= 16 || blocked.len() <= 1 {
        for head in blocked {
            let first = ids.iter().find(|id| {
                view.items
                    .iter()
                    .any(|item| item.task_id == **id && item.object_id == head.object_id)
            });
            ensure!(
                first == Some(&head.task_id),
                "OBJECT_TASK_QUEUE_BLOCKED_HEAD"
            );
        }
    } else {
        let mut rank = HashMap::new();
        for (index, id) in ids.iter().enumerate() {
            rank.entry(id.as_str()).or_insert(index);
        }
        let mut firsts: HashMap<_, _> = blocked
            .iter()
            .map(|head| (head.object_id.as_str(), usize::MAX))
            .collect();
        // Preserve the earliest occurrence of repeated IDs. A matching
        // nonqueued row can also be an alias in a persisted receipt.
        for item in &view.items {
            if let (Some(first), Some(index)) = (
                firsts.get_mut(item.object_id.as_str()),
                rank.get(item.task_id.as_str()),
            ) {
                *first = (*first).min(*index);
            }
        }
        for head in blocked {
            let first = firsts
                .get(head.object_id.as_str())
                .and_then(|index| ids.get(*index));
            ensure!(
                first == Some(&head.task_id),
                "OBJECT_TASK_QUEUE_BLOCKED_HEAD"
            );
        }
    }
    Ok(ids)
}

pub fn reorder(runtime: &ProjectRuntime, request: &Request) -> Result<Receipt> {
    ensure!(
        request.project_id == runtime.project_id(),
        "PROJECT_RUNTIME_MISMATCH"
    );
    ensure!(
        [&request.project_id, &request.request_id, &request.task_id]
            .into_iter()
            .chain(request.previous_task_id.iter())
            .chain(request.next_task_id.iter())
            .all(|id| valid_id(id)),
        "INVALID_OBJECT_TASK_QUEUE_ID"
    );
    ensure!(
        request.expected_version.len() == 64
            && request
                .expected_version
                .bytes()
                .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase()),
        "INVALID_OBJECT_TASK_QUEUE_VERSION"
    );
    let key = format!(
        "{:x}",
        Sha256::digest(serde_json::to_vec(&(
            &request.project_id,
            &request.request_id
        ))?)
    );
    let handle = runtime.store();
    let mut store = handle
        .lock()
        .map_err(|_| anyhow::anyhow!("object task store lock poisoned"))?;
    store.transaction(|connection| {
        if let Some(receipt) = storage::read::<Receipt>(connection, RECEIPT_KIND, &key)? {
            ensure!(
                receipt.request == *request,
                "OBJECT_TASK_QUEUE_REQUEST_CONFLICT"
            );
            let ids: Vec<_> = receipt
                .result
                .items
                .iter()
                .filter(|item| item.state == "queued")
                .map(|item| item.task_id.clone())
                .collect();
            ensure!(
                receipt.result.project_id == request.project_id
                    && receipt.result.version != request.expected_version
                    && move_ids(&receipt.result, request)? == ids,
                "OBJECT_TASK_QUEUE_RECEIPT_MISMATCH"
            );
            return Ok(receipt);
        }
        let current = view::read_in(connection, &request.project_id)?;
        ensure!(
            current.version == request.expected_version,
            "OBJECT_TASK_QUEUE_VERSION_CONFLICT"
        );
        let ids = move_ids(&current, request)?;
        for (position, task_id) in ids.iter().enumerate() {
            let mut entry = queue::read_entry(connection, &request.project_id, task_id)?
                .context("OBJECT_TASK_QUEUE_ENTRY_NOT_FOUND")?;
            entry.position = position as u64;
            storage::replace(connection, QUEUE_KIND, &entry.id, &entry)?;
        }
        let revision = storage::read::<u64>(connection, ORDER_KIND, &request.project_id)?
            .unwrap_or(0)
            .checked_add(1)
            .context("OBJECT_TASK_QUEUE_REVISION_EXHAUSTED")?;
        storage::replace(connection, ORDER_KIND, &request.project_id, &revision)?;
        let receipt = Receipt {
            request: request.clone(),
            result: view::read_in(connection, &request.project_id)?,
        };
        storage::insert(connection, RECEIPT_KIND, &key, &receipt)?;
        Ok(receipt)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{object_catalog_test_fixture::Fixture, object_task_queue_view::Item, object_tasks};
    use serde_json::json;

    const PROJECT: &str = "project-1";

    #[test]
    fn indexed_queue_heads_keep_first_rank_and_match_nonqueued_aliases() -> Result<()> {
        let item = |task: &str, object: &str, state: &str, blocked: bool| Item {
            task_id: task.into(),
            object_id: object.into(),
            state: state.into(),
            title: task.into(),
            blockers: if blocked {
                vec!["dependencies".into()]
            } else {
                vec![]
            },
        };
        let mut items = vec![
            item("a", "alpha", "queued", true),
            item("after-a", "alpha", "queued", false),
            item("b", "beta", "queued", true),
        ];
        for index in 0..20 {
            items.push(item(
                &format!("n-{index}"),
                &format!("object-{index}"),
                "queued",
                false,
            ));
        }
        items.push(item("a", "alias-a", "queued", false));
        items.push(item("moving", "independent", "queued", false));
        let mut view = View {
            project_id: PROJECT.into(),
            version: "0".repeat(64),
            items,
        };
        let request = Request {
            project_id: PROJECT.into(),
            request_id: "move".into(),
            expected_version: view.version.clone(),
            task_id: "moving".into(),
            previous_task_id: None,
            next_task_id: Some("a".into()),
        };

        // Both occurrences of a stay in the ordered result; the first one
        // determines whether its blocked object head is bypassed.
        let ids = move_ids(&view, &request)?;
        assert_eq!(&ids[..3], &["moving", "a", "after-a"]);
        assert_eq!(ids.iter().filter(|id| id.as_str() == "a").count(), 2);
        view.items.push(item("moving", "alpha", "accepted", false));
        assert_eq!(
            move_ids(&view, &request).unwrap_err().to_string(),
            "OBJECT_TASK_QUEUE_BLOCKED_HEAD",
        );
        let wrong_anchor = Request {
            next_task_id: Some("stale".into()),
            ..request
        };
        assert_eq!(
            move_ids(&view, &wrong_anchor).unwrap_err().to_string(),
            "OBJECT_TASK_QUEUE_ANCHOR_CONFLICT",
        );
        Ok(())
    }

    #[test]
    fn crowded_queue_reorder_keeps_blocked_heads_and_replays_after_claim() -> Result<()> {
        let f = Fixture::new()?;
        let mut objects = Vec::new();
        let mut tasks = vec![json!({
            "id":"gate","granularity":"coarse","title":"Approve layout","prompt":"Confirm staging",
            "acceptance":"Owner approved","position":0,
        })];
        let mut ids = Vec::new();
        for index in 0..24 {
            let id = format!("task-{index:02}");
            let object = format!("object-{index:02}");
            let depends = if index == 23 { vec![] } else { vec!["gate"] };
            objects.push(json!({"id":object, "name":object}));
            tasks.push(json!({
                "id":id,"objectId":object,"granularity":"medium","title":"Creative pass",
                "prompt":"Stage editable layout","acceptance":"Ready","position": index+1,
                "baseline":{"basePolicy":"empty"},"dependsOn":depends,
            }));
            ids.push(id);
        }
        tasks.push(json!({
            "id":"sibling","objectId":"object-00","granularity":"medium",
            "title":"Later polish","prompt":"Refine approved layout","acceptance":"Refined",
            "position":25,"baseline":{"basePolicy":"empty"},
        }));
        ids.push("sibling".into());
        let draft = object_tasks::save_draft(
            &f.runtime,
            &serde_json::from_value(json!({
                "projectId":PROJECT,"draftId":"crowded","expectedRevision":0,"expectedPlanRevision":0,
                "plan":{"objects":objects,"tasks":tasks},
            }))?,
        )?;
        object_tasks::commit(
            &f.runtime,
            &object_tasks::CommitRequest {
                project_id: PROJECT.into(),
                request_id: "commit-crowded".into(),
                draft_id: draft.id,
                expected_draft_revision: draft.revision,
                expected_plan_revision: 0,
            },
        )?;
        queue::enqueue(&f.runtime, PROJECT, &ids)?;
        let before = view::get(&f.runtime, PROJECT)?;
        let bypass = Request {
            project_id: PROJECT.into(),
            request_id: "bypass".into(),
            expected_version: before.version.clone(),
            task_id: "sibling".into(),
            previous_task_id: None,
            next_task_id: Some("task-00".into()),
        };
        assert_eq!(
            reorder(&f.runtime, &bypass).unwrap_err().to_string(),
            "OBJECT_TASK_QUEUE_BLOCKED_HEAD",
        );
        assert_eq!(view::get(&f.runtime, PROJECT)?, before);
        let independent = Request {
            request_id: "independent".into(),
            task_id: "task-23".into(),
            ..bypass
        };
        let receipt = reorder(&f.runtime, &independent)?;
        assert_eq!(receipt.result.items[0].task_id, "task-23");
        assert_eq!(receipt.result.items[1].task_id, "task-00");
        let stale = Request {
            request_id: "stale".into(),
            ..independent.clone()
        };
        assert_eq!(
            reorder(&f.runtime, &stale).unwrap_err().to_string(),
            "OBJECT_TASK_QUEUE_VERSION_CONFLICT",
        );
        assert_eq!(view::get(&f.runtime, PROJECT)?, receipt.result);
        let claimed = queue::claim_next(&f.runtime, PROJECT, "creator")?.unwrap();
        assert_eq!(claimed.task.id, "task-23");
        assert_eq!(reorder(&f.runtime, &independent)?, receipt);
        Ok(())
    }
}
