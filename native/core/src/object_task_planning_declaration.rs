//! Owner acknowledgement of a concrete planning scope, never task acceptance.
use crate::{
    object_task_definition::{DefinitionAdopter, TaskDefinition},
    object_task_storage as storage,
    object_task_types::{valid_id, Granularity, TaskRecord, MAX_REVISION},
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use rusqlite::Connection;
use serde::{Deserialize, Serialize, Serializer};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    io::{BufWriter, Write},
};

const KIND: &str = "object_task_planning_declaration";
const RECEIPT_KIND: &str = "object_task_planning_declaration_receipt";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Request {
    pub project_id: String,
    pub task_id: String,
    pub request_id: String,
    pub expected_plan_revision: u64,
    pub expected_scope_hash: String,
    pub reason: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Declaration {
    pub request: Request,
    pub declared_by: DefinitionAdopter,
    pub created_at: String,
    pub task_ids: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct State {
    pub task_id: String,
    pub scope_hash: String,
    pub blockers: Vec<String>,
    pub declaration: Option<Declaration>,
    pub current: bool,
}

pub(crate) fn scope<'a>(tasks: &'a [TaskRecord], root: &TaskRecord) -> Vec<&'a TaskRecord> {
    let mut ids = BTreeSet::from([root.id.clone()]);
    loop {
        let count = ids.len();
        for task in tasks {
            if task.project_id == root.project_id
                && task
                    .parent_task_id
                    .as_ref()
                    .is_some_and(|id| ids.contains(id))
            {
                ids.insert(task.id.clone());
            }
        }
        if count == ids.len() {
            break;
        }
    }
    let mut result: Vec<_> = tasks.iter().filter(|task| ids.contains(&task.id)).collect();
    result.sort_by(|a, b| a.id.cmp(&b.id));
    result
}

fn hash_scope(members: &[&TaskRecord]) -> Result<String> {
    // Ignore execution revisions and non-cancellation status transitions.
    // Keep the original JSON values and array order for every saved approval.
    let definitions = members.iter().map(|task| {
        serde_json::json!({
            "task":TaskDefinition::from_task(task).proposal(task),
            "runId":task.run_id,"cancelled":task.status == "cancelled"
        })
    });
    let mut digest = Sha256::new();
    if members.len() > 4 {
        let mut buffer = BufWriter::with_capacity(4096, &mut digest);
        serde_json::Serializer::new(&mut buffer).collect_seq(definitions)?;
        buffer.flush()?;
    } else {
        serde_json::Serializer::new(&mut digest).collect_seq(definitions)?;
    }
    Ok(format!("{:x}", digest.finalize()))
}

pub(crate) fn scope_state(tasks: &[TaskRecord], root: &TaskRecord) -> Result<State> {
    let members = scope(tasks, root);
    let scope_hash = hash_scope(&members)?;
    let mut blockers = Vec::new();
    if root.status == "cancelled" {
        blockers.push("目标任务已撤销".into());
    }
    for task in members.iter().filter(|task| task.status != "cancelled") {
        if !task.pending_planning.trim().is_empty() {
            blockers.push(format!("{}：仍有待规划事项", task.id));
        }
        if task.granularity != Granularity::Fine
            && !members.iter().any(|child| {
                child.parent_task_id.as_deref() == Some(&task.id) && child.status != "cancelled"
            })
        {
            blockers.push(format!("{}：尚无有效子任务", task.id));
        }
    }
    Ok(State {
        task_id: root.id.clone(),
        scope_hash,
        blockers,
        declaration: None,
        current: false,
    })
}

fn project(connection: &Connection, tasks: &[TaskRecord], root: &TaskRecord) -> Result<State> {
    let mut state = scope_state(tasks, root)?;
    state.declaration = storage::read(connection, KIND, &root.id)?;
    state.current = state.declaration.as_ref().is_some_and(|value| {
        value.request.project_id == root.project_id
            && value.request.task_id == root.id
            && value.request.expected_scope_hash == state.scope_hash
            && state.blockers.is_empty()
    });
    Ok(state)
}

pub(crate) fn snapshot_in(connection: &Connection, tasks: &[TaskRecord]) -> Result<Vec<State>> {
    tasks
        .iter()
        .filter(|task| task.granularity != Granularity::Fine)
        .map(|root| project(connection, tasks, root))
        .collect()
}

pub fn declare(runtime: &ProjectRuntime, request: &Request) -> Result<Declaration> {
    ensure!(
        runtime.project_id() == request.project_id,
        "PROJECT_RUNTIME_MISMATCH"
    );
    ensure!(
        [&request.project_id, &request.task_id, &request.request_id]
            .into_iter()
            .all(|id| valid_id(id)),
        "INVALID_OBJECT_PLANNING_DECLARATION_ID"
    );
    ensure!(
        request.expected_plan_revision <= MAX_REVISION
            && request.expected_scope_hash.len() == 64
            && request
                .expected_scope_hash
                .bytes()
                .all(|b| b.is_ascii_hexdigit()),
        "INVALID_OBJECT_PLANNING_DECLARATION_REVISION"
    );
    ensure!(
        !request.reason.trim().is_empty() && request.reason.len() <= 2000,
        "INVALID_OBJECT_PLANNING_DECLARATION_REASON"
    );
    let handle = runtime.store();
    let mut store = handle
        .lock()
        .map_err(|_| anyhow::anyhow!("object task store lock poisoned"))?;
    store.transaction(|connection| {
        if let Some(receipt) =
            storage::read::<Declaration>(connection, RECEIPT_KIND, &request.request_id)?
        {
            ensure!(
                receipt.request == *request,
                "OBJECT_PLANNING_DECLARATION_REQUEST_CONFLICT"
            );
            return Ok(receipt);
        }
        ensure!(
            storage::plan_state(connection, &request.project_id)?.revision
                == request.expected_plan_revision,
            "OBJECT_TASK_PLAN_REVISION_CONFLICT"
        );
        let tasks: Vec<_> = storage::all_tasks(connection)?
            .into_iter()
            .filter(|task| task.project_id == request.project_id)
            .collect();
        let root = tasks
            .iter()
            .find(|task| task.id == request.task_id)
            .context("OBJECT_TASK_NOT_FOUND")?;
        ensure!(
            root.granularity != Granularity::Fine,
            "OBJECT_PLANNING_DECLARATION_PARENT_REQUIRED"
        );
        let state = project(connection, &tasks, root)?;
        ensure!(
            state.scope_hash == request.expected_scope_hash,
            "OBJECT_PLANNING_DECLARATION_SCOPE_CONFLICT"
        );
        ensure!(
            state.blockers.is_empty(),
            "OBJECT_PLANNING_DECLARATION_INCOMPLETE: {}",
            state.blockers.join("; ")
        );
        let receipt = Declaration {
            request: request.clone(),
            declared_by: DefinitionAdopter::Owner,
            created_at: chrono::Utc::now().to_rfc3339(),
            task_ids: scope(&tasks, root)
                .iter()
                .map(|task| task.id.clone())
                .collect(),
        };
        storage::replace(connection, KIND, &request.task_id, &receipt)?;
        storage::insert(connection, RECEIPT_KIND, &request.request_id, &receipt)?;
        Ok(receipt)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        object_catalog_test_fixture::Fixture, object_tasks, project_storage::ProjectStore,
    };
    use serde_json::json;

    fn previous_hash(tasks: &[TaskRecord], root: &TaskRecord) -> Result<String> {
        let definitions: Vec<_> = scope(tasks, root)
            .iter()
            .map(|task| {
                json!({"task":TaskDefinition::from_task(task).proposal(task),
                "runId":task.run_id,"cancelled":task.status == "cancelled"})
            })
            .collect();
        Ok(format!(
            "{:x}",
            Sha256::digest(serde_json::to_vec(&definitions)?)
        ))
    }

    fn golden_tasks() -> Result<Vec<TaskRecord>> {
        let mut rows = Vec::new();
        for (id, layer, parent, stage, status) in [
            ("z-root", "coarse", None, None, "planned"),
            ("m-owned", "medium", Some("z-root"), None, "running"),
            ("f-a", "fine", Some("m-owned"), Some("check"), "planned"),
            ("f-b", "fine", Some("m-owned"), Some("model"), "cancelled"),
            ("f-c", "fine", Some("m-owned"), Some("shape"), "planned"),
        ] {
            let identity = match layer {
                "coarse" => json!({"layer":"coarse","schemaVersion":1}),
                "medium" => json!({"layer":"medium","schemaVersion":1,"objectId":"hero","baseline":
                    {"basePolicy":"pinnedVersion","selectedVersionId":"frozen"}}),
                _ => json!({"layer":"fine","schemaVersion":1,"objectId":"hero",
                    "mediumTaskId":"m-owned","runId":"run-frozen","stageId":stage}),
            };
            rows.push(serde_json::from_value(json!({
                "id":id,"position":1_000_000_000u64,"projectId":"p","granularity":layer,
                "title":"角色 🦝","prompt":concat!(r#"保留 "边线""#, "\n\t").repeat(if id=="f-b"{900}else{2}),
                "acceptance":"清晰","requirement":if id=="f-a"{"optional"}else{"required"},
                "pendingPlanning":if id=="m-owned"{"Check 底色"}else{""},
                "objectId":(layer!="coarse").then_some("hero"),"parentTaskId":parent,
                "dependsOn":if id=="f-c"{json!(["f-a"])}else{json!([])},
                "runId":(layer!="coarse").then_some("run-frozen"),"stageId":stage,
                "identity":identity,"status":status,"revision":12
            }))?);
        }
        Ok(rows)
    }

    #[test]
    fn streamed_scope_keeps_previous_unicode_and_cancellation_digests() -> Result<()> {
        let mut tasks = golden_tasks()?;
        let state = scope_state(&tasks, &tasks[0])?;
        assert_eq!(state.scope_hash, previous_hash(&tasks, &tasks[0])?);
        assert_eq!(
            state.scope_hash,
            "21070d1fbb8cdfb34e7efa1bfcdf1bd65bfa1918298bc21bf8af4956c3b641a2"
        );
        // The shorter scope exercises direct hashing rather than the buffered writer.
        tasks.pop();
        let short = scope_state(&tasks, &tasks[0])?;
        assert_eq!(short.scope_hash, previous_hash(&tasks, &tasks[0])?);
        assert_eq!(
            short.scope_hash,
            "fd14f227dcd0822759b14ea7cb12296a0fc2d7afef6765b0a415e38e64990cfd"
        );
        tasks[2].status = "running".into();
        tasks[2].revision += 1;
        tasks.reverse();
        assert_eq!(scope_state(&tasks, tasks.last().unwrap())?, short);
        tasks[1].status = "cancelled".into();
        let cancelled = scope_state(&tasks, tasks.last().unwrap())?;
        assert_ne!(cancelled.scope_hash, short.scope_hash);
        assert_eq!(
            cancelled.scope_hash,
            previous_hash(&tasks, tasks.last().unwrap())?
        );
        Ok(())
    }

    #[test]
    fn streamed_scope_still_accepts_and_replays_the_previous_owner_hash_after_reopen() -> Result<()>
    {
        let Fixture { runtime, temp } = Fixture::new()?;
        let project = runtime.project_id().to_owned();
        let mut tasks = vec![
            json!({"id":"root","granularity":"coarse","title":"Level","prompt":"Build a scene","acceptance":"Legible layout"}),
            json!({"id":"middle","granularity":"medium","title":"Group","prompt":"Shape the room","acceptance":"Keep exits clear",
                "objectId":"hero","parentTaskId":"root","baseline":{"basePolicy":"empty"}}),
        ];
        for stage in 0..4 {
            tasks.push(json!({"id":format!("fine-{stage}"),"granularity":"fine","title":"Shape",
                "prompt":"Preserve original \"出口\"\nClear route", "acceptance":"Passable", "position":stage,
                "objectId":"hero","parentTaskId":"middle","stageId":format!("step-{stage}")}));
        }
        object_tasks::save_draft(
            &runtime,
            &object_tasks::SaveDraftRequest {
                project_id: project.clone(),
                draft_id: "plan".into(),
                expected_revision: 0,
                expected_plan_revision: 0,
                plan: serde_json::from_value(
                    json!({"objects":[{"id":"hero","name":"Room"}],"tasks":tasks}),
                )?,
            },
        )?;
        object_tasks::commit(
            &runtime,
            &object_tasks::CommitRequest {
                project_id: project.clone(),
                request_id: "commit".into(),
                draft_id: "plan".into(),
                expected_draft_revision: 1,
                expected_plan_revision: 0,
            },
        )?;
        let before = object_tasks::snapshot(&runtime, &project)?;
        let root = before.tasks.iter().find(|task| task.id == "root").unwrap();
        let expected = previous_hash(&before.tasks, root)?;
        assert_eq!(scope_state(&before.tasks, root)?.scope_hash, expected);
        let input = Request {
            project_id: project.clone(),
            task_id: "root".into(),
            request_id: "ack-scope".into(),
            expected_plan_revision: before.plan_revision,
            expected_scope_hash: expected,
            reason: "Owner checked the scope".into(),
        };
        let receipt = declare(&runtime, &input)?;
        assert_eq!(
            receipt.task_ids,
            ["fine-0", "fine-1", "fine-2", "fine-3", "middle", "root"]
        );
        drop(runtime);
        let runtime = ProjectStore::open(temp.path(), &project)?.into_runtime();
        let after = object_tasks::snapshot(&runtime, &project)?;
        assert_eq!(after.tasks, before.tasks);
        assert!(
            after
                .planning_states
                .iter()
                .find(|state| state.task_id == "root")
                .unwrap()
                .current
        );
        assert_eq!(declare(&runtime, &input)?, receipt);

        let mut changed = receipt.clone();
        changed.request.expected_scope_hash = "0".repeat(64);
        let store = runtime.store();
        store.lock().unwrap().put(KIND, "root", &changed)?;
        assert!(
            !object_tasks::snapshot(&runtime, &project)?
                .planning_states
                .iter()
                .find(|state| state.task_id == "root")
                .unwrap()
                .current
        );
        assert_eq!(declare(&runtime, &input)?, receipt);
        store
            .lock()
            .unwrap()
            .put(KIND, "root", &json!({"invalid":"declaration"}))?;
        assert!(object_tasks::snapshot(&runtime, &project).is_err());
        Ok(())
    }
}
