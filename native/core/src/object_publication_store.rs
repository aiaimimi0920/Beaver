//! Durable operation identity and exclusion; no project files are read here.
use super::{commit, integrity, prepare, Operation, Request, State, Stored};
use crate::{object_task_storage as store, project_runtime::ProjectRuntime};
use anyhow::{ensure, Context, Result};
use rusqlite::Connection;

const KIND: &str = "object_publication";

fn key(project: &str, request: &str) -> Result<String> {
    crate::framework_checks::digest(&(project, request))
}

fn read_entry(db: &Connection, project: &str, request: &str) -> Result<Option<Stored>> {
    let saved: Option<Stored> = store::read(db, KIND, &key(project, request)?)?;
    if let Some(saved) = &saved {
        ensure!(
            saved.operation.request.project_id == project
                && saved.operation.request.request_id == request,
            "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
        );
    }
    Ok(saved)
}

pub(super) fn read(db: &Connection, project: &str, request: &str) -> Result<Option<Stored>> {
    let saved = read_entry(db, project, request)?;
    if let Some(saved) = &saved {
        integrity::validate(db, saved)?;
    }
    Ok(saved)
}

pub(super) fn visit_validated(
    db: &Connection,
    project: &str,
    mut visit: impl FnMut(Stored),
) -> Result<()> {
    let mut statement = db.prepare("SELECT id,value FROM entities WHERE kind=? ORDER BY id")?;
    let rows = statement.query_map([KIND], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
    })?;
    for row in rows {
        let (id, json) = row?;
        let saved: Stored = serde_json::from_str(&json)?;
        let request = &saved.operation.request;
        ensure!(
            id == key(&request.project_id, &request.request_id)?,
            "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
        );
        if request.project_id == project {
            integrity::validate(db, &saved)?;
            visit(saved);
        }
    }
    Ok(())
}

pub(super) fn all(db: &Connection, project: &str) -> Result<Vec<Stored>> {
    let mut operations = Vec::new();
    visit_validated(db, project, |saved| operations.push(saved))?;
    Ok(operations)
}

fn any_pending(db: &Connection, project: &str, task: Option<&str>) -> Result<bool> {
    let mut pending = false;
    // A match does not end the scan: later corrupt receipts must still fail closed.
    visit_validated(db, project, |saved| {
        pending |= saved.operation.pending()
            && task.is_none_or(|task| saved.operation.request.target.task_id == task);
    })?;
    Ok(pending)
}

pub(crate) fn blocked(db: &Connection, project: &str) -> Result<bool> {
    any_pending(db, project, None)
}

pub(crate) fn require_task_idle(db: &Connection, project: &str, task: &str) -> Result<()> {
    ensure!(
        !task_pending(db, project, task)?,
        "OBJECT_PUBLICATION_PENDING"
    );
    Ok(())
}

pub(crate) fn task_pending(db: &Connection, project: &str, task: &str) -> Result<bool> {
    any_pending(db, project, Some(task))
}

pub(super) fn replay(db: &Connection, request: &Request) -> Result<Option<Stored>> {
    let saved = read(db, &request.project_id, &request.request_id)?;
    if let Some(saved) = &saved {
        ensure!(
            saved.operation.request == *request,
            "OBJECT_PUBLICATION_REQUEST_CONFLICT"
        );
    }
    Ok(saved)
}

pub(super) fn validate_current(
    runtime: &ProjectRuntime,
    db: &Connection,
    saved: &Stored,
) -> Result<()> {
    let (source, review, preview) = prepare::load(runtime, db, &saved.operation.request.review())?;
    ensure!(
        source == saved.source && review == saved.review && preview == saved.operation.preview,
        "OBJECT_PUBLICATION_SOURCE_CHANGED"
    );
    super::relocation::validate(db, &saved.operation.request, &preview)?;
    commit::validate_headroom(db, saved)
}

pub(super) fn begin(runtime: &ProjectRuntime, db: &Connection, saved: &Stored) -> Result<()> {
    let request = &saved.operation.request;
    ensure!(
        !blocked(db, &request.project_id)?,
        "OBJECT_PUBLICATION_PENDING"
    );
    let legacy: Vec<crate::journal::FileOperation> = store::read_all(db, "operation")?;
    ensure!(
        !legacy.iter().any(|op| op.project_id == request.project_id
            && matches!(
                op.state,
                crate::journal::OperationState::Applying | crate::journal::OperationState::Aborting
            )),
        "OBJECT_PUBLICATION_PROJECT_RECOVERY_PENDING"
    );
    validate_current(runtime, db, saved)?;
    integrity::validate(db, saved)?;
    ensure!(
        commit::command(runtime, saved)?.replay(db)?.is_none(),
        "OBJECT_REQUEST_CONFLICT"
    );
    store::insert(
        db,
        KIND,
        &key(&request.project_id, &request.request_id)?,
        saved,
    )
}

pub(super) fn save(db: &Connection, saved: &Stored) -> Result<()> {
    let request = &saved.operation.request;
    let previous = read_entry(db, &request.project_id, &request.request_id)?
        .context("OBJECT_PUBLICATION_NOT_FOUND")?;
    integrity::validate_progress(db, &previous, saved)?;
    store::replace(
        db,
        KIND,
        &key(&request.project_id, &request.request_id)?,
        saved,
    )
}

pub(super) fn record_error(db: &Connection, mut saved: Stored, error: String) -> Result<Operation> {
    saved.operation.error = Some(error);
    save(db, &saved)?;
    Ok(saved.operation)
}

#[cfg(test)]
mod tests {
    use super::super::super::{summary, Request as ReviewRequest, Source, Stored as ReviewReceipt};
    use super::super::{Feedback, FeedbackDecision, Resolution, Target};
    use super::*;
    use crate::store::Store;
    use serde_json::json;

    fn signed_zero_receipt() -> Result<(Stored, ReviewReceipt)> {
        signed_zero_receipt_for("medium", "review")
    }

    fn signed_zero_receipt_for(task_id: &str, review_id: &str) -> Result<(Stored, ReviewReceipt)> {
        let hash = "ab".repeat(32);
        let run = json!({"id":"run","projectId":"p","objectId":"hero","mediumTaskId":task_id,"baselineVersionId":null,"status":"awaitingAcceptance","revision":1});
        let medium = json!({
            "id":task_id,"projectId":"p","granularity":"medium","title":"Hero","prompt":"draw","acceptance":"opaque",
            "objectId":"hero","parentTaskId":null,"dependsOn":[],"runId":"run","stageId":null,
            "identity":{"layer":"medium","schemaVersion":1,"objectId":"hero","baseline":{"basePolicy":"empty"}},
            "status":"awaitingAcceptance","revision":1
        });
        let fine = json!({
            "id":"fine","projectId":"p","granularity":"fine","title":"Contour","prompt":"draw","acceptance":"opaque",
            "objectId":"hero","parentTaskId":task_id,"dependsOn":[],"runId":"run","stageId":"outline",
            "identity":{"layer":"fine","schemaVersion":1,"objectId":"hero","mediumTaskId":task_id,"runId":"run","stageId":"outline"},
            "status":"awaitingAcceptance","revision":1
        });
        let preparation = json!({
            "schemaVersion":1,"id":"run","projectId":"p","owner":"worker","claimToken":"lease","generation":1,
            "medium":medium,"run":run,"workspace":"workspace","state":"ready","error":null,
            "baseline":{"policy":{"basePolicy":"empty"},"resolvedVersionId":null,"acceptedVersionIdAtClaim":null,
                "objectRevisionAtClaim":1,"versions":[],"contentDigest":crate::framework_checks::digest(&[();0])?}
        });
        let object = json!({"id":"hero","projectId":"p","name":"Hero","category":"其他","tags":[],"components":[],
            "files":[{"path":"art.png","role":"resource"}],"references":[],"versions":[],"revision":1});
        let source: Source = serde_json::from_value(json!({
            "records":{
                "object":object,"acceptedVersionId":null,"medium":medium,"run":run,"preparation":preparation,"fine":fine,
                "queue":{"id":format!("p:{task_id}"),"projectId":"p","taskId":task_id,"position":1,"state":"awaitingAcceptance",
                    "claimToken":"lease","owner":"worker","generation":1,"enqueuedAt":1},
                "control":{"schemaVersion":1,"projectId":"p","taskId":task_id,"objectId":"hero","runId":"run","paused":false,"revision":0},
                "attempt":{"schemaVersion":1,"id":"attempt","preparation":preparation,"fine":fine,"input":{},
                    "state":"awaitingGate","threadId":null,"turnId":null,"output":{"art.png":hash},"error":null},
                "interrupts":[],"baselineSources":[]
            },"fines":[fine],"objects":[object]
        }))?;
        let target = Target::from_record(source.records.attempt.as_ref().unwrap());
        let checked = ReviewRequest {
            project_id: "p".into(),
            request_id: review_id.into(),
            target: target.clone(),
            check_request_id: "check".into(),
        };
        let review = summary::build(&source, &checked, vec![], "fixture".into(), 2)?;
        let feedback: Feedback = serde_json::from_value(json!({
            "requestId":"feedback","attemptId":"attempt","feedback":"edge",
            "image":{"path":"art.png","sha256":hash,"width":16,"height":16,
                "regions":[{"x":-0.0,"y":0.1,"width":0.3,"height":0.3,"prompt":"left edge"}]}
        }))?;
        let preview = prepare::build(&source, &review, vec![feedback])?;
        let request = Request {
            project_id: "p".into(),
            request_id: "publish".into(),
            target,
            review_request_id: review_id.into(),
            preview_digest: preview.digest.clone(),
            acceptance_note: "checked".into(),
            confirm_files: true,
            confirm_replacement: false,
            feedback: vec![FeedbackDecision {
                request_id: "feedback".into(),
                resolution: Resolution::Resolved,
                note: "checked region".into(),
                final_relocation: None,
            }],
        };
        let stored = Stored {
            operation: Operation {
                schema_version: 1,
                request,
                preview,
                version_id: "version".into(),
                state: State::Applying,
                error: None,
                result: None,
            },
            source: source.clone(),
            review: review.clone(),
            manifest: serde_json::from_value(
                json!({"schemaVersion":1,"projectId":"p","objectId":"hero",
                "versionId":"version","status":"accepted","name":"Hero","category":"其他","components":[],"references":[],
                "files":[{"path":"art.png","role":"resource","bytes":8,"sha256":hash}]}),
            )?,
            writes: vec![],
        };
        Ok((
            stored,
            ReviewReceipt {
                source,
                report: review,
            },
        ))
    }

    #[test]
    fn publication_progress_rehashes_incoming_signed_zero_preview_and_preserves_bytes() -> Result<()>
    {
        let temp = tempfile::tempdir()?;
        let mut store = Store::open(temp.path())?;
        let (previous, review) = signed_zero_receipt()?;
        let id = key("p", "publish")?;
        store.put(super::super::super::KIND, "review", &review)?;
        store.put(KIND, &id, &previous)?;
        let bytes = |store: &Store| -> Result<String> {
            Ok(store.connection.query_row(
                "SELECT value FROM entities WHERE kind=? AND id=?",
                rusqlite::params![KIND, id],
                |row| row.get(0),
            )?)
        };

        let mut next = previous.clone();
        next.writes.push("art.png".into());
        let mut changed = next.clone();
        changed.operation.preview.feedback[0]
            .image
            .as_mut()
            .unwrap()
            .regions[0]
            .x = 0.0;
        assert_eq!(changed.operation.preview, next.operation.preview);
        assert_ne!(
            serde_json::to_vec(&changed.operation.preview)?,
            serde_json::to_vec(&next.operation.preview)?
        );
        assert_eq!(
            store
                .transaction(|db| save(db, &changed))
                .unwrap_err()
                .to_string(),
            "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
        );
        assert_eq!(bytes(&store)?, serde_json::to_string(&previous)?);
        store.transaction(|db| save(db, &next))?;
        assert_eq!(bytes(&store)?, serde_json::to_string(&next)?);
        Ok(())
    }

    #[test]
    fn pending_scan_keeps_full_validation_after_an_early_match() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let store = Store::open(temp.path())?;
        let db = &store.connection;
        assert!(!blocked(db, "p")?);
        assert!(!task_pending(db, "p", "medium")?);
        assert!(all(db, "p")?.is_empty());

        let (pending, review) = signed_zero_receipt()?;
        store.put(super::super::super::KIND, "review", &review)?;
        let mut ids = [
            (key("p", "publish")?, "publish"),
            (key("p", "another")?, "another"),
        ];
        ids.sort_by(|a, b| a.0.cmp(&b.0));
        let mut first = pending.clone();
        first.operation.request.request_id = ids[0].1.into();
        let mut last = pending;
        last.operation.request.request_id = ids[1].1.into();
        last.operation.state = State::Aborted;
        store.put(KIND, &ids[0].0, &first)?;
        store.put(KIND, &ids[1].0, &last)?;
        let changes = db.total_changes();
        assert!(blocked(db, "p")?);
        assert!(task_pending(db, "p", "medium")?);
        assert!(!task_pending(db, "p", "other")?);
        assert_eq!(
            serde_json::to_vec(&all(db, "p")?)?,
            serde_json::to_vec(&[&first, &last])?,
        );
        assert_eq!(db.total_changes(), changes);

        let mut damaged = last.clone();
        damaged.operation.request.review_request_id = "missing-late-review".into();
        store.put(KIND, &ids[1].0, &damaged)?;
        assert_eq!(
            blocked(db, "p").unwrap_err().to_string(),
            "OBJECT_CANDIDATE_REVIEW_REQUIRED"
        );
        assert_eq!(
            task_pending(db, "p", "medium").unwrap_err().to_string(),
            "OBJECT_CANDIDATE_REVIEW_REQUIRED"
        );
        store.put(KIND, &ids[1].0, &last)?;

        let mut peer = last.clone();
        peer.operation.schema_version = 99; // Other projects get typed/key checks, not local integrity checks.
        peer.operation.request.project_id = "peer".into();
        let peer_key = key("peer", &peer.operation.request.request_id)?;
        store.put(KIND, &peer_key, &peer)?;
        assert!(blocked(db, "p")?);
        for (id, op) in [
            (
                peer_key.as_str(),
                "UPDATE entities SET value=x'0102' WHERE id=? AND kind='object_publication'",
            ),
            (
                "~late-peer",
                "INSERT INTO entities(kind,id,value) VALUES('object_publication',?,x'0102')",
            ),
        ] {
            db.execute(op, [id])?;
            let changes = db.total_changes();
            let error = blocked(db, "p").unwrap_err();
            assert!(matches!(
                error.downcast_ref::<rusqlite::Error>(),
                Some(rusqlite::Error::InvalidColumnType(..))
            ));
            assert_eq!(
                task_pending(db, "p", "medium").unwrap_err().to_string(),
                error.to_string()
            );
            assert_eq!(db.total_changes(), changes);
            db.execute(
                "DELETE FROM entities WHERE kind=? AND id=?",
                rusqlite::params![KIND, id],
            )?;
        }
        assert!(blocked(db, "p")?);
        Ok(())
    }

    #[test]
    fn publication_history_checks_unrelated_late_receipts_before_returning() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let store = Store::open(temp.path())?;
        let (matching, review) = signed_zero_receipt()?;
        let (mut sibling, sibling_review) =
            signed_zero_receipt_for("other-medium", "other-review")?;
        store.put(super::super::super::KIND, "review", &review)?;
        store.put(super::super::super::KIND, "other-review", &sibling_review)?;
        for entry in [&matching, &sibling] {
            let task = &entry.source.records.medium;
            store.put(store::TASK_KIND, &task.id, task)?;
        }

        let mut ids = ["publish-a", "publish-z", "publish-2"]
            .into_iter()
            .map(|request| Ok((key("p", request)?, request)))
            .collect::<Result<Vec<_>>>()?;
        ids.sort_by(|a, b| a.0.cmp(&b.0));
        let mut expected = Vec::new();
        for (id, request_id) in &ids[..2] {
            let mut receipt = matching.clone();
            receipt.operation.request.request_id = (*request_id).into();
            receipt.operation.state = State::Aborted;
            store.put(KIND, id, &receipt)?;
            expected.push(receipt.operation);
        }
        let (id, request_id) = &ids[2];
        sibling.operation.request.request_id = (*request_id).into();
        sibling.operation.state = State::Aborted;
        store.put(KIND, id, &sibling)?;
        let db = &store.connection;
        let changes = db.total_changes();
        let list = |task| super::super::history::list(db, "p", task);
        expected.sort_by(|a, b| a.request.request_id.cmp(&b.request.request_id));
        assert_eq!(list("medium")?, expected);
        assert_eq!(list("other-medium")?, vec![sibling.operation.clone()]);
        assert_eq!(db.total_changes(), changes);

        let mut damaged = sibling.clone();
        damaged.operation.request.review_request_id = "missing-review".into();
        store.put(KIND, id, &damaged)?;
        assert_eq!(
            list("medium").unwrap_err().to_string(),
            "OBJECT_CANDIDATE_REVIEW_REQUIRED"
        );
        assert_eq!(
            list("unknown").unwrap_err().to_string(),
            "OBJECT_TASK_NOT_FOUND"
        );
        store.put(KIND, id, &sibling)?;
        assert_eq!(list("medium")?, expected);
        Ok(())
    }
}
