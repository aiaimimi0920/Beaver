use crate::{
    object_task_planning_types::{Head, Receipt, Record, Session, StartRequest, Status},
    object_task_storage::{self as storage, DRAFT_KIND},
    object_task_types::{valid_id, Draft, PlanProposal, MAX_REVISION},
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use rusqlite::Connection;
use serde_json::Value;

pub(crate) const KIND: &str = "object_task_planning";
pub(crate) const HEAD_KIND: &str = "object_task_planning_head";
const RECEIPT_KIND: &str = "object_task_planning_receipt";

pub(crate) fn transact<T>(
    runtime: &ProjectRuntime,
    project_id: &str,
    action: impl FnOnce(&Connection) -> Result<T>,
) -> Result<T> {
    ensure!(
        runtime.project_id() == project_id,
        "PROJECT_RUNTIME_MISMATCH"
    );
    let handle = runtime.store();
    let mut store = handle
        .lock()
        .map_err(|_| anyhow::anyhow!("planning store lock poisoned"))?;
    store.transaction(action)
}

pub(crate) fn read(db: &Connection, project_id: &str, id: &str) -> Result<Record> {
    ensure!(valid_id(id), "INVALID_PLANNING_ID");
    let record: Record = storage::read(db, KIND, id)?.context("OBJECT_PLANNING_NOT_FOUND")?;
    ensure!(
        record.project_id == project_id && record.session.project_id == project_id,
        "OBJECT_PLANNING_PROJECT_MISMATCH"
    );
    ensure!(
        record.session.id == id && record.session.input.project_id == project_id,
        "OBJECT_PLANNING_IDENTITY_MISMATCH"
    );
    Ok(record)
}

pub(crate) fn current(db: &Connection, project_id: &str, draft_id: &str) -> Result<Option<Record>> {
    ensure!(valid_id(draft_id), "INVALID_PLANNING_DRAFT_ID");
    let Some(head) = storage::read::<Head>(db, HEAD_KIND, draft_id)? else {
        return Ok(None);
    };
    ensure!(
        head.project_id == project_id,
        "OBJECT_PLANNING_PROJECT_MISMATCH"
    );
    let record = read(db, project_id, &head.session_id)?;
    ensure!(
        record.session.input.draft_id == draft_id,
        "OBJECT_PLANNING_IDENTITY_MISMATCH"
    );
    Ok(Some(record))
}

pub(crate) fn save(db: &Connection, record: &mut Record) -> Result<()> {
    ensure!(
        record.session.revision < MAX_REVISION,
        "OBJECT_PLANNING_REVISION_EXHAUSTED"
    );
    record.session.revision += 1;
    storage::replace(db, KIND, &record.session.id, record)
}

pub(crate) fn scope(db: &Connection, input: &StartRequest) -> Result<PlanProposal> {
    let state = storage::plan_state(db, &input.project_id)?;
    ensure!(
        state.project_id == input.project_id,
        "OBJECT_TASK_PLAN_PROJECT_MISMATCH"
    );
    ensure!(
        state.revision == input.expected_plan_revision,
        "OBJECT_TASK_PLAN_REVISION_CONFLICT"
    );
    let draft = storage::read::<Draft>(db, DRAFT_KIND, &input.draft_id)?;
    if let Some(draft) = &draft {
        ensure!(
            draft.committed_request_id.is_none(),
            "OBJECT_TASK_DRAFT_LOCKED"
        );
        ensure!(
            draft.project_id == input.project_id && draft.id == input.draft_id,
            "OBJECT_TASK_DRAFT_IDENTITY_MISMATCH"
        );
        ensure!(
            draft.plan_revision == state.revision,
            "OBJECT_TASK_PLAN_REVISION_CONFLICT"
        );
    }
    ensure!(
        draft.as_ref().map_or(0, |d| d.revision) == input.expected_draft_revision,
        "OBJECT_TASK_DRAFT_REVISION_CONFLICT"
    );
    Ok(draft.map(|d| d.plan).unwrap_or_default())
}

pub(crate) fn repeat(
    db: &Connection,
    project_id: &str,
    request_id: &str,
    operation: &str,
    request: &Value,
) -> Result<Option<Session>> {
    ensure!(valid_id(request_id), "INVALID_PLANNING_REQUEST_ID");
    let Some(receipt) = storage::read::<Receipt>(db, RECEIPT_KIND, request_id)? else {
        return Ok(None);
    };
    ensure!(
        receipt.project_id == project_id
            && receipt.operation == operation
            && receipt.request == *request,
        "OBJECT_PLANNING_REQUEST_ID_REUSED"
    );
    Ok(Some(read(db, project_id, &receipt.session_id)?.session))
}

pub(crate) fn receipt(
    db: &Connection,
    session: &Session,
    request_id: &str,
    operation: &str,
    request: Value,
) -> Result<()> {
    storage::insert(
        db,
        RECEIPT_KIND,
        request_id,
        &Receipt {
            project_id: session.project_id.clone(),
            session_id: session.id.clone(),
            operation: operation.into(),
            request,
        },
    )
}

pub(crate) fn active(
    db: &Connection,
    project_id: &str,
    session_id: &str,
    round_id: &str,
) -> Result<Record> {
    let record = read(db, project_id, session_id)?;
    ensure!(
        record.session.status == Status::Running && record.session.round_id == round_id,
        "OBJECT_PLANNING_STALE_ROUND"
    );
    Ok(record)
}

const CONTEXT_LIMIT_BYTES: usize = 256 * 1024;

#[derive(Default)]
struct ContextSize(usize);

impl std::io::Write for ContextSize {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        self.0 = self.0.saturating_add(bytes.len());
        Ok(bytes.len())
    }

    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

fn check_context_size(value: &impl serde::Serialize) -> Result<()> {
    let mut size = ContextSize::default();
    serde_json::to_writer(&mut size, value)?;
    ensure!(
        size.0 <= CONTEXT_LIMIT_BYTES,
        "OBJECT_PLANNING_CONTEXT_LIMIT"
    );
    Ok(())
}

pub(crate) fn context(db: &Connection, project_id: &str) -> Result<Value> {
    let objects = storage::read_all::<crate::object_catalog::ObjectRecord>(db, "object")?
        .into_iter()
        .filter(|o| o.project_id == project_id)
        .collect::<Vec<_>>();
    let tasks = storage::all_tasks(db)?
        .into_iter()
        .filter(|t| t.project_id == project_id)
        .collect::<Vec<_>>();
    let runs = storage::all_runs(db)?
        .into_iter()
        .filter(|r| r.project_id == project_id)
        .collect::<Vec<_>>();
    let assumptions = storage::plan_state(db, project_id)?.assumptions;
    #[derive(serde::Serialize)]
    struct Context<'a> {
        objects: &'a [crate::object_catalog::ObjectRecord],
        tasks: &'a [crate::object_task_types::TaskRecord],
        runs: &'a [crate::object_task_types::RunRecord],
        assumptions: &'a [crate::object_task_types::PlanAssumptionRecord],
    }
    let snapshot = Context {
        objects: &objects,
        tasks: &tasks,
        runs: &runs,
        assumptions: &assumptions,
    };
    // Validate the complete snapshot before allocating its JSON value.
    check_context_size(&snapshot)?;
    Ok(serde_json::to_value(snapshot)?)
}

pub(crate) fn merged(record: &Record, proposal: &PlanProposal) -> PlanProposal {
    let mut plan = record.baseline.clone();
    plan.objects.extend(proposal.objects.clone());
    plan.tasks.extend(proposal.tasks.clone());
    plan.assumptions.extend(proposal.assumptions.clone());
    plan
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        object_catalog::ObjectRecord, object_catalog_test_fixture::Fixture,
        object_task_planning as planning, object_tasks,
    };
    use serde_json::json;

    const PROJECT: &str = "project-1";

    // Independently keep the former Value construction as the wire oracle.
    fn legacy_value(connection: &Connection) -> Result<Value> {
        Ok(json!({
            "objects":storage::read_all::<ObjectRecord>(connection, "object")?,
            "tasks":storage::all_tasks(connection)?,
            "runs":storage::all_runs(connection)?,
            "assumptions":storage::plan_state(connection, PROJECT)?.assumptions,
        }))
    }

    #[test]
    fn typed_context_budget_preserves_legacy_bytes_and_late_decode_errors() -> Result<()> {
        let f = Fixture::new()?;
        let handle = f.runtime.store();
        let manifest: Value = serde_json::from_str(
            r#"{"name":"原型","z":null,"a":{"NFC":"Café","NFD":"Cafe\u0301",
                "z":[],"a":[null,{"b":{},"a":"escaped\u0000\n\"\\"},18446744073709551615,-0.0,1e250]},
                "notes":""}"#,
        )?;
        let original: ObjectRecord = serde_json::from_value(json!({
            "id":"hero","projectId":PROJECT,"name":"Hero","category":"character",
            "revision":0,"tags":[],"thumbnailPath":null,"parentObjectId":null,
            "components":[],"files":[],"references":[],
            "versions":[{"versionId":"fixture-version","manifest":manifest}],
        }))?;
        handle.lock().unwrap().put("object", "hero", &original)?;
        let draft = object_tasks::save_draft(
            &f.runtime,
            &serde_json::from_value(json!({
                "projectId":PROJECT,"draftId":"fixture-draft","expectedRevision":0,"expectedPlanRevision":0,
                "plan":{
                    "tasks":[{"id":"hero-work","granularity":"medium","objectId":"hero",
                        "title":"保持结构","prompt":"Preserve layout","acceptance":"Editable",
                        "baseline":{"basePolicy":"empty"}}],
                    "assumptions":[{"id":"stable","statement":"Use original scene","basis":"Owner review"}],
                },
            }))?,
        )?;
        let committed = object_tasks::commit(
            &f.runtime,
            &object_tasks::CommitRequest {
                project_id: PROJECT.into(),
                request_id: "commit-context".into(),
                draft_id: draft.id,
                expected_draft_revision: draft.revision,
                expected_plan_revision: 0,
            },
        )?;
        let read = || {
            handle
                .lock()
                .unwrap()
                .transaction(|db| context(db, PROJECT))
        };
        let legacy = || handle.lock().unwrap().transaction(legacy_value);
        let canonical = serde_json::to_vec(&legacy()?)?;
        assert_eq!(serde_json::to_vec(&read()?)?, canonical);
        for size in [
            CONTEXT_LIMIT_BYTES - 1,
            CONTEXT_LIMIT_BYTES,
            CONTEXT_LIMIT_BYTES + 1,
        ] {
            let mut padded = original.clone();
            padded.versions[0].manifest["notes"] = json!("x".repeat(size - canonical.len()));
            handle.lock().unwrap().put("object", "hero", &padded)?;
            let reference = serde_json::to_vec(&legacy()?)?;
            assert_eq!(reference.len(), size);
            if size <= CONTEXT_LIMIT_BYTES {
                assert_eq!(serde_json::to_vec(&read()?)?, reference);
            } else {
                assert_eq!(
                    read().unwrap_err().to_string(),
                    "OBJECT_PLANNING_CONTEXT_LIMIT"
                );
            }
        }

        let result = planning::start(
            &f.runtime,
            &planning::StartRequest {
                project_id: PROJECT.into(),
                request_id: "budget-start".into(),
                draft_id: "budget-draft".into(),
                expected_draft_revision: 0,
                expected_plan_revision: committed.plan_revision,
                goal: "Keep the game layout intact".into(),
                acceptance: "Editable".into(),
                ask_ratio: 100,
            },
        );
        assert_eq!(
            result.err().unwrap().to_string(),
            "OBJECT_PLANNING_CONTEXT_LIMIT"
        );
        assert!(planning::get(&f.runtime, PROJECT, "budget-draft")?.is_none());
        assert_eq!(f.count(KIND)?, 0);
        assert_eq!(f.count("object_task_planning_receipt")?, 0);

        for malformed in [
            "INSERT INTO entities(kind,id,value) VALUES('object','zz-late','{')",
            "INSERT INTO entities(kind,id,value) VALUES('object','zz-late',X'414243')",
            "INSERT INTO entities(kind,id,value) VALUES('object','zz-late',CAST(X'FF61' AS TEXT))",
        ] {
            handle.lock().unwrap().connection.execute(malformed, [])?;
            let expected = legacy().unwrap_err().to_string();
            assert_eq!(read().unwrap_err().to_string(), expected);
            assert_ne!(expected, "OBJECT_PLANNING_CONTEXT_LIMIT");
            handle.lock().unwrap().connection.execute(
                "DELETE FROM entities WHERE kind='object' AND id='zz-late'",
                [],
            )?;
        }
        handle.lock().unwrap().connection.execute(
            "UPDATE entities SET value=json_set(value,'$.assumptions','invalid')
             WHERE kind=? AND id=?",
            [storage::STATE_KIND, PROJECT],
        )?;
        let expected = legacy().unwrap_err().to_string();
        assert_ne!(expected, "OBJECT_PLANNING_CONTEXT_LIMIT");
        assert_eq!(read().unwrap_err().to_string(), expected);
        Ok(())
    }

    #[test]
    fn context_size_check_preserves_nested_serializer_errors() {
        struct CannotSerialize;
        impl serde::Serialize for CannotSerialize {
            fn serialize<S: serde::Serializer>(&self, _serializer: S) -> Result<S::Ok, S::Error> {
                Err(serde::ser::Error::custom(
                    "synthetic nested serializer failed",
                ))
            }
        }

        let nested = ("x".repeat(CONTEXT_LIMIT_BYTES + 1), [CannotSerialize]);
        let legacy = serde_json::to_vec(&nested).unwrap_err().to_string();
        assert_eq!(check_context_size(&nested).unwrap_err().to_string(), legacy);
    }
}
