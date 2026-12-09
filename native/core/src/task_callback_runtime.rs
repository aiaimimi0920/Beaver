use crate::{
    asset_task,
    files::Files,
    store::Store,
    task_callback,
    task_callback_contract::Request,
    task_callback_prepare::{self, Prepared},
};
use anyhow::{ensure, Context, Result};
use serde_json::Value;
use std::{
    path::Path,
    sync::{Arc, Mutex},
};

pub async fn dynamic(
    store: Arc<Mutex<Store>>,
    files: Arc<Files>,
    id: &str,
    params: &Value,
) -> Result<Value> {
    call(
        store,
        files,
        id.into(),
        params["threadId"]
            .as_str()
            .context("Missing callback threadId")?
            .into(),
        params["turnId"]
            .as_str()
            .context("Missing callback turnId")?
            .into(),
        params
            .get("arguments")
            .context("Missing callback arguments")?
            .clone(),
    )
    .await
}

/// Hash/copy outside the database mutex; recheck identity and revisions on commit.
pub async fn call(
    store: Arc<Mutex<Store>>,
    files: Arc<Files>,
    id: String,
    thread: String,
    turn: String,
    input: Value,
) -> Result<Value> {
    tokio::task::spawn_blocking(move || blocking(store, files, id, thread, turn, input, None))
        .await?
}

pub(crate) fn operation(
    store: Arc<Mutex<Store>>,
    files: Arc<Files>,
    operation: &crate::framework_operations::Operation,
    input: Value,
) -> Result<()> {
    blocking(
        store,
        files,
        operation.task_id.clone(),
        operation
            .thread_id
            .clone()
            .context("Missing operation thread")?,
        operation
            .turn_id
            .clone()
            .context("Missing operation turn")?,
        input,
        Some(operation),
    )?;
    Ok(())
}

fn commit(
    db: &mut Store,
    id: &str,
    thread: &str,
    turn: &str,
    input: &Value,
    captured: Option<&Prepared>,
    operation: Option<&crate::framework_operations::Operation>,
) -> Result<Value> {
    if let Some(operation) = operation {
        crate::framework_operations::require_running(db, id, &operation.id)?;
    } else {
        crate::framework_operations::idle(db, id)?;
    }
    let result = task_callback::call_prepared(db, id, thread, turn, input, captured)?;
    if let Some(operation) = operation {
        let mut saved = operation.clone();
        saved.status = "succeeded".into();
        saved.ended_at = Some(asset_task::now());
        saved.result = Some(result.clone());
        db.put(crate::framework_operations::KIND, &operation.id, &saved)?;
    }
    Ok(result)
}

#[allow(clippy::too_many_arguments)]
fn blocking(
    store: Arc<Mutex<Store>>,
    files: Arc<Files>,
    id: String,
    thread: String,
    turn: String,
    input: Value,
    operation: Option<&crate::framework_operations::Operation>,
) -> Result<Value> {
    ensure!(
        serde_json::to_vec(&input)?.len() <= 64 * 1024,
        "Callback input exceeds 64 KiB"
    );
    let request: Request =
        serde_json::from_value(input.clone()).context("Invalid task callback request")?;
    if !task_callback_prepare::required(&request) {
        let mut db = store
            .lock()
            .map_err(|_| anyhow::anyhow!("Database lock unavailable"))?;
        if matches!(request, Request::State | Request::Receipt { .. }) {
            return task_callback::call(&mut db, &id, &thread, &turn, &input);
        }
        return commit(&mut db, &id, &thread, &turn, &input, None, operation);
    }
    let (request_id, expected_revision) = match &request {
        Request::Work {
            request_id,
            expected_revision,
            ..
        }
        | Request::SubmitDelivery {
            request_id,
            expected_revision,
            ..
        } => (request_id, *expected_revision),
        _ => unreachable!(),
    };
    let (workspace, state) = {
        let mut db = store
            .lock()
            .map_err(|_| anyhow::anyhow!("Database lock unavailable"))?;
        if let Some(operation) = operation {
            crate::framework_operations::require_running(&db, &id, &operation.id)?;
        }
        if task_callback::inspect(&db, &id, Some(request_id))?["receipt"].is_object() {
            return commit(&mut db, &id, &thread, &turn, &input, None, operation);
        }
        let task = task_callback::active(&db.connection, &id, &thread, &turn)?;
        ensure!(
            task_callback::preflight_revision(&db.connection, &id)? == expected_revision,
            "Callback revision changed"
        );
        let state = asset_task::get(&db, &id)?;
        task_callback_prepare::preflight(&state, &request)?;
        (
            files.resolve_workspace(
                &id,
                Path::new(task["workspace"].as_str().context("Missing workspace")?),
            )?,
            state,
        )
    };
    let captured = Prepared::capture(&files, &workspace, &state, &request, &input)?;
    let mut db = store
        .lock()
        .map_err(|_| anyhow::anyhow!("Database lock unavailable"))?;
    commit(
        &mut db,
        &id,
        &thread,
        &turn,
        &input,
        Some(&captured),
        operation,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use rusqlite::{params, Connection};
    use serde_json::json;
    use sha2::{Digest, Sha256};
    use std::fs;

    #[tokio::test]
    async fn file_preflight_preserves_recent_receipt_validation_and_exact_replay() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path().join("data");
        let workspace = temp.path().join("workspace");
        fs::create_dir(&workspace)?;
        let source = b"isolated source sketch";
        fs::write(workspace.join("sketch.txt"), source)?;
        let files = Arc::new(Files::new(root.clone()));
        let blob = files.blob(&format!("{:x}", Sha256::digest(source)))?;
        let mut db = Store::open(&root)?;
        let task = json!({"id":"scene","projectId":"isolation","status":"running",
            "threadId":"thread","turnId":"turn","workspace":workspace});
        db.put("task", "scene", &task)?;
        asset_task::enable(&db, &task)?;
        task_callback::call(
            &mut db,
            "scene",
            "thread",
            "turn",
            &json!({
                "operation":"deliveryPlan","requestId":"plan","expectedRevision":0,"assetRevision":0,
                "template":{"id":"test","version":1,"stages":[{"id":"draft","name":"Draft"},
                    {"id":"work","name":"Work"}]}
            }),
        )?;
        let work = task_callback::call(
            &mut db,
            "scene",
            "thread",
            "turn",
            &json!({
                "operation":"work","requestId":"create","expectedRevision":1,"assetRevision":1,"stageId":"draft",
                "change":{"action":"create","definition":{"title":"Sketch","goal":"Outline subject",
                    "acceptance":"Legible subject"}}
            }),
        )?;
        let request = json!({
            "operation":"work","requestId":"begin","expectedRevision":2,"assetRevision":2,"stageId":"draft",
            "change":{"action":"begin","subtaskId":work["subtaskId"],"inputs":{},
                "inputFiles":[{"path":"sketch.txt","role":"source"}]}
        });
        let db = Arc::new(Mutex::new(db));
        let invoke = |input: Value, thread: &str| {
            call(
                db.clone(),
                files.clone(),
                "scene".into(),
                thread.into(),
                "turn".into(),
                input,
            )
        };
        let writer = Connection::open(root.join("beaver.sqlite"))?;
        writer.execute(
            "INSERT INTO entities(kind,id,value) VALUES('task-callback/scene','damaged',x'3132')",
            [],
        )?;
        let owner_error = task_callback::inspect(&db.lock().unwrap(), "scene", None)
            .unwrap_err()
            .to_string();
        assert!(owner_error.contains("Invalid column type"), "{owner_error}");
        let mut stale_revision = request.clone();
        stale_revision["expectedRevision"] = json!(1);
        for input in [&request, &stale_revision] {
            assert_eq!(
                invoke(input.clone(), "thread")
                    .await
                    .unwrap_err()
                    .to_string(),
                owner_error
            );
        }
        let stale_thread = invoke(request.clone(), "past-thread")
            .await
            .unwrap_err()
            .to_string();
        assert!(stale_thread.contains("Stale execution"), "{stale_thread}");
        assert!(!blob.exists());
        assert!(
            task_callback::inspect(&db.lock().unwrap(), "scene", Some("begin"))?["receipt"]
                .is_null()
        );

        // Move the damaged row to 21st by adding twenty newer valid rows.
        let summary = "草".repeat(201);
        for index in 0..20 {
            let id = format!("recent-{index:02}");
            let receipt = json!({"requestId":id,"request":{"operation":"report",
                "report":{"stageId":"draft","kind":"progress","summary":summary}},
                "response":{"revision":2}});
            writer.execute(
                "INSERT INTO entities(kind,id,value) VALUES('task-callback/scene',?,?)",
                params![id, receipt.to_string()],
            )?;
        }
        let state = task_callback::inspect(&db.lock().unwrap(), "scene", None)?;
        let visible = state["receipts"].as_array().unwrap();
        assert_eq!(visible.len(), 20);
        assert_eq!(visible[0]["requestId"], "recent-19");
        assert_eq!(visible[19]["requestId"], "recent-00");
        assert_eq!(visible[0]["summary"], "草".repeat(200));
        assert_eq!(state["asset"]["work"]["attempts"], json!([]));
        assert_eq!(
            invoke(stale_revision, "thread")
                .await
                .unwrap_err()
                .to_string(),
            "Callback revision changed"
        );
        assert!(!blob.exists());

        let saved = invoke(request.clone(), "thread").await?;
        assert_eq!(saved["revision"], 3);
        assert!(saved["attemptId"].is_string());
        assert_eq!(fs::read(blob)?, source);
        writer.execute(
            "INSERT INTO entities(kind,id,value) VALUES('task-callback/scene','not-json','!')",
            [],
        )?;
        assert!(task_callback::inspect(&db.lock().unwrap(), "scene", None).is_err());
        assert_eq!(invoke(request, "thread").await?, saved);
        assert_eq!(
            asset_task::get(&db.lock().unwrap(), "scene")?
                .work
                .attempts
                .len(),
            1
        );
        Ok(())
    }
}
