use super::*;

fn fixture() -> Result<(tempfile::TempDir, Context, Value)> {
    let tmp = tempfile::tempdir()?;
    let store = Store::open(tmp.path())?;
    let mut state = asset_task::enable(
        &store,
        &json!({"id":"asset","projectId":"project","status":"running","threadId":"thread","turnId":"turn"}),
    )?;
    state.session_id = Some("session".into());
    state.stages.push(asset_task::Stage {
        id: "stage".into(),
        name: "Review materials".into(),
        status: "pending".into(),
        dependencies: Vec::new(),
        objects: Vec::new(),
        evidence: "".into(),
        round: 1,
    });
    asset_task::save(&store, &state)?;
    let client = Client::new(
        0,
        "fixture".into(),
        "asset".into(),
        "project".into(),
        "session".into(),
        tmp.path().to_path_buf(),
    )?;
    let context = Context {
        store: Arc::new(Mutex::new(store)),
        files: Arc::new(Files::new(tmp.path().to_path_buf())),
        client,
    };
    Ok((
        tmp,
        context,
        json!({"threadId":"thread","turnId":"turn","arguments":{"operation":"state"}}),
    ))
}

#[tokio::test]
async fn asset_agent_state_preserves_wire_bytes_and_legacy_store_normalization() -> Result<()> {
    let (temp, context, params) = fixture()?;
    let state = {
        let store = context.store.lock().unwrap();
        let mut legacy = serde_json::to_value(asset_task::get(&store, "asset")?)?;
        legacy.as_object_mut().unwrap().remove("work");
        legacy["legacyAdvisory"] = json!("ignored");
        store.put("asset-task", "asset", &legacy)?;
        asset_task::get(&store, "asset")?
    };
    let expected = asset_tool::text_result(asset_tool::projection(&state));
    let actual = context.call(&params).await?;
    assert_eq!(
        serde_json::to_vec(&actual.value)?,
        serde_json::to_vec(&expected)?
    );
    assert!(actual.delivered.is_none());
    let connection = rusqlite::Connection::open_with_flags(
        temp.path().join("beaver.sqlite"),
        rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
    )?;
    let saved: String = connection.query_row(
        "SELECT value FROM entities WHERE kind='asset-task' AND id='asset'",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(saved, serde_json::to_string(&state)?);
    assert!(context.store.lock().unwrap().events("asset")?.is_empty());

    // An empty poll uses its existing dispatch and does not contact the observer.
    let mut poll = params;
    poll["arguments"]["operation"] = json!("poll");
    let polled = context.call(&poll).await?;
    assert_eq!(polled.value, expected);
    assert!(polled.delivered.is_none());
    Ok(())
}

#[tokio::test]
async fn asset_agent_state_rechecks_turn_and_session_before_returning_history() -> Result<()> {
    let (_temp, context, params) = fixture()?;
    assert!(context.call(&params).await?.value["success"] == true);
    let mut missing = params.clone();
    missing["arguments"] = Value::Null;
    let mut stale = missing.clone();
    stale["turnId"] = json!("old");
    assert_eq!(
        context.call(&stale).await.err().unwrap().to_string(),
        "Stale asset tool invocation"
    );
    assert_eq!(
        context.call(&missing).await.err().unwrap().to_string(),
        "Missing asset operation"
    );
    let before = {
        let store = context.store.lock().unwrap();
        let mut state = asset_task::get(&store, "asset")?;
        state.session_id = Some("replacement".into());
        asset_task::save(&store, &state)?;
        serde_json::to_value(state)?
    };
    assert_eq!(
        context.call(&params).await.err().unwrap().to_string(),
        "Blender session changed"
    );
    let store = context.store.lock().unwrap();
    assert_eq!(store.get::<Value>("asset-task", "asset")?, Some(before));
    assert!(store.events("asset")?.is_empty());
    Ok(())
}

#[tokio::test]
async fn asset_agent_poll_reserves_once_and_retries_the_same_verified_png() -> Result<()> {
    use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};
    use std::fs;

    let (_temp, context, mut params) = fixture()?;
    params["arguments"]["operation"] = json!("poll");
    let mut feedback_only = params.clone();
    feedback_only["arguments"]["feedbackOnly"] = json!(true);
    let mut png = Vec::new();
    PngEncoder::new(&mut png).write_image(
        &[128_u8, 48, 64, 255].repeat(16 * 12),
        16,
        12,
        ExtendedColorType::Rgba8,
    )?;
    let image_path = {
        let db = context.store.lock().unwrap();
        let frame = asset_task::Frame {
            id: "fixture-frame".into(),
            session_id: "session".into(),
            generation: "1".into(),
            scene_revision: 1,
            view_revision: 1,
            captured_at: 1,
            width: 16,
            height: 12,
            view_matrix: [0.0; 16],
            projection_matrix: [0.0; 16],
        };
        let reference = asset_reference::capture(&db, &context.files, "asset", frame, &png)?;
        for (id, timing) in [("first", "now"), ("later", "afterRound")] {
            asset_feedback::accept(
                &db,
                asset_feedback::Submission {
                    id: "asset".into(),
                    feedback_id: id.into(),
                    timing: timing.into(),
                    text: "保留角色轮廓。".into(),
                    reference_id: reference.id.clone(),
                    annotations: vec![asset_task::Annotation {
                        kind: "box".into(),
                        points: vec![[0.1, 0.1], [0.6, 0.8]],
                    }],
                },
                reference.clone(),
            )?;
        }
        // capture() used the private temporary Files fixture above.
        std::path::PathBuf::from(reference.image_path)
    };
    let read = || asset_task::get(&context.store.lock().unwrap(), "asset");
    fs::write(&image_path, b"fixture invalid PNG")?;
    assert_eq!(
        context.call(&params).await.err().unwrap().to_string(),
        "Reference image integrity check failed"
    );
    assert_eq!(
        context
            .call(&feedback_only)
            .await
            .err()
            .unwrap()
            .to_string(),
        "Reference image integrity check failed"
    );
    let saved = read()?;
    assert_eq!(saved.feedback[0].status, "delivering");
    assert_eq!(saved.feedback[0].history.len(), 1);
    assert_eq!(saved.feedback[1].status, "received");

    fs::write(&image_path, &png)?;
    let first = context.call(&params).await?;
    let repeated = context.call(&feedback_only).await?;
    assert_eq!(first.delivered.as_deref(), Some("first"));
    assert_eq!(repeated.delivered, first.delivered);
    assert_eq!(
        serde_json::to_vec(&first.value)?,
        serde_json::to_vec(&repeated.value)?
    );
    assert_eq!(first.value["contentItems"][1]["type"], "inputImage");
    assert!(first.value["contentItems"][1]["imageUrl"]
        .as_str()
        .unwrap()
        .starts_with("data:image/png;base64,"));
    assert_eq!(read()?.feedback[0].history, saved.feedback[0].history);

    context.delivered("first")?;
    context.delivered("first")?;
    let settled = read()?;
    assert_eq!(settled.feedback[0].status, "waitingSwitch");
    assert_eq!(settled.feedback[0].history.len(), 2);
    assert_eq!(settled.feedback[1].status, "received");
    assert!(settled.feedback[1].history.is_empty());

    // Once the current item is settled, deferred feedback is not eligible.
    // Opting into the short view must not expose its description or image.
    {
        let db = context.store.lock().unwrap();
        let mut state = asset_task::get(&db, "asset")?;
        state.feedback[0].status = "completed".into();
        asset_task::save(&db, &state)?;
    }
    let summary = context.call(&feedback_only).await?;
    assert!(summary.delivered.is_none());
    let summary: Value = serde_json::from_str(model_response_text(&summary))?;
    assert_eq!(summary["feedbackAvailable"], false);
    assert_eq!(summary["deferredCount"], 1);
    assert_eq!(summary["terminalFeedbackCount"], 1);
    assert!(summary.get("currentFeedback").is_none());
    let full: Value = serde_json::from_str(model_response_text(&context.call(&params).await?))?;
    assert_eq!(full["deferredCount"], 1);
    assert_eq!(full["currentFeedback"], Value::Null);
    assert_eq!(full["completedFeedback"][0]["id"], "first");
    Ok(())
}

#[tokio::test]
async fn asset_agent_poll_observes_stale_and_corrupt_rows_without_writing() -> Result<()> {
    let (temp, context, mut poll) = fixture()?;
    poll["arguments"]["operation"] = json!("poll");
    poll["arguments"]["feedbackOnly"] = json!(true);
    let peer = rusqlite::Connection::open(temp.path().join("beaver.sqlite"))?;
    let stored = |kind: &str| {
        peer.query_row(
            "SELECT value FROM entities WHERE kind=?1 AND id='asset'",
            [kind],
            |row| row.get::<_, String>(0),
        )
    };
    let update = |kind: &str, value: &str| {
        peer.execute(
            "UPDATE entities SET value=?1 WHERE kind=?2 AND id='asset'",
            [value, kind],
        )
    };
    let task = stored("task")?;
    let state = stored("asset-task")?;
    let mut cancelled: Value = serde_json::from_str(&task)?;
    cancelled["status"] = json!("cancelled");
    update("task", &serde_json::to_string(&cancelled)?)?;
    assert_eq!(
        context.call(&poll).await.err().unwrap().to_string(),
        "Stale asset tool invocation"
    );
    assert_eq!(stored("asset-task")?, state);
    update("task", &task)?;

    let mut obsolete = poll.clone();
    obsolete["turnId"] = json!("other-turn");
    assert_eq!(
        context.call(&obsolete).await.err().unwrap().to_string(),
        "Stale asset tool invocation"
    );
    assert_eq!(stored("asset-task")?, state);
    let mut replacement: Value = serde_json::from_str(&state)?;
    replacement["sessionId"] = json!("replacement");
    let replacement = serde_json::to_string(&replacement)?;
    update("asset-task", &replacement)?;
    assert_eq!(
        context.call(&poll).await.err().unwrap().to_string(),
        "Blender session changed"
    );
    assert_eq!(stored("asset-task")?, replacement);

    let mut invalid: Value = serde_json::from_str(&state)?;
    invalid["feedback"] = json!([{"id":"broken-closed-history","status":"completed"}]);
    let invalid = serde_json::to_string(&invalid)?;
    update("asset-task", &invalid)?;
    assert_eq!(
        context.call(&poll).await.err().unwrap().to_string(),
        "invalid stored entity JSON"
    );
    assert_eq!(stored("asset-task")?, invalid);
    assert!(context.store.lock().unwrap().events("asset")?.is_empty());
    Ok(())
}

fn model_response_text(reply: &Reply) -> &str {
    reply.value["contentItems"][0]["text"].as_str().unwrap()
}

#[tokio::test]
async fn asset_agent_feedback_only_poll_keeps_full_history_available() -> Result<()> {
    let (_temp, context, state_request) = fixture()?;
    let history = {
        let db = context.store.lock().unwrap();
        let mut state = asset_task::get(&db, "asset")?;
        for index in 0..12 {
            state.work.attempts.push(serde_json::from_value(json!({
                "id":format!("previous-{index}"),"subtaskId":"previous-unit","stageId":"stage",
                "definition":{
                    "title":"Review eye contour",
                    "goal":"冻结现有骨骼和角色轮廓，只精修左眼。Use the exact current topology. ".repeat(35),
                    "acceptance":"Verify the annotated side and preserve the original materials. ".repeat(20)
                },
                "status":"completed","threadId":"previous-thread","turnId":"previous-turn",
                "sessionId":"session","checkpoint":null,"endCheckpoint":null,"assetRevision":index,
                "inputCandidates":[],"inputFiles":[],"inputs":{"object":"hero"},
                "outputs":{"result":"reviewed"},"tools":[],"summary":"Preserved all checked constraints.",
                "recoveryNote":"","startedAt":"2026-12-01T00:00:00Z","endedAt":"2026-12-01T00:00:01Z"
            }))?);
        }
        state.revision = 37;
        asset_task::save(&db, &state)?;
        serde_json::to_value(&state)?
    };
    let full = context.call(&state_request).await?;
    let mut poll = state_request;
    poll["arguments"]["operation"] = json!("poll");
    assert_eq!(context.call(&poll).await?.value, full.value);
    poll["arguments"]["feedbackOnly"] = json!(false);
    assert_eq!(context.call(&poll).await?.value, full.value);
    poll["arguments"]["feedbackOnly"] = json!(true);
    let compact = context.call(&poll).await?;
    assert!(compact.delivered.is_none());
    assert_eq!(
        serde_json::from_str::<Value>(model_response_text(&compact))?,
        json!({
            "taskId":"asset","round":1,"phase":"producing","revision":37,"feedbackAvailable":false,
            "deferredCount":0,"terminalFeedbackCount":0
        })
    );
    assert!(model_response_text(&full).len() > 32 * 1024);
    assert!(model_response_text(&compact).len() < 256);
    let stored = context
        .store
        .lock()
        .unwrap()
        .get::<Value>("asset-task", "asset")?;
    assert_eq!(stored, Some(history));
    let schema = asset_tool::definition();
    assert_eq!(
        schema["inputSchema"]["properties"]["feedbackOnly"]["type"],
        "boolean"
    );
    assert_eq!(schema["inputSchema"]["required"], json!(["operation"]));
    Ok(())
}

#[tokio::test]
async fn full_asset_state_streams_work_history_without_changing_wire_or_store() -> Result<()> {
    use crate::{asset_work, asset_work_contract};

    let (temp, context, params) = fixture()?;
    let state = {
        let db = context.store.lock().unwrap();
        let mut state = asset_task::get(&db, "asset")?;
        let definition = asset_work_contract::Definition {
            title: "导出角色部件".into(),
            goal: "保留模型原始材质和比例".into(),
            acceptance: "重新打开时核对纹理".into(),
        };
        let details = "部件：R\r\n原图 \"清晰\"，路径 A\\B 🦝".repeat(384);
        for index in 0..24 {
            let subtask = format!("subtask-{index}");
            let attempt = format!("attempt-{index}");
            state.work.subtasks.push(asset_work::Subtask {
                id: subtask.clone(),
                stage_id: "stage".into(),
                definition: definition.clone(),
                status: "completed".into(),
                last_attempt_id: Some(attempt.clone()),
                note: "人工保留原始内容".into(),
            });
            state.work.attempts.push(asset_work::Attempt {
                id: attempt,
                subtask_id: subtask,
                stage_id: "stage".into(),
                definition: definition.clone(),
                status: "completed".into(),
                thread_id: "thread".into(),
                turn_id: format!("old-turn-{index}"),
                session_id: Some("session".into()),
                checkpoint: Some("mesh-original.blend".into()),
                end_checkpoint: Some("mesh-checked.blend".into()),
                asset_revision: state.revision,
                input_candidates: vec!["prior".into()],
                input_files: Some(vec![]),
                inputs: json!({"z":["纹理", null],"a":{"ids":[i64::MIN,u64::MAX]}}),
                outputs: json!({
                    "opaque":details, "nested":{"zeta":-0.0,"alpha":[f64::from_bits(1),1e-40,f64::MAX]},
                    "index":index,
                }),
                tools: vec![json!({"tool":"局部验证","z":"reported","a":{"controls":false}})],
                summary: "当前部件已复核".into(),
                recovery_note: String::new(),
                started_at: "2026-12-01T01:00:00Z".into(),
                ended_at: Some("2026-12-01T01:01:00Z".into()),
            });
        }
        asset_task::save(&db, &state)?;
        asset_task::get(&db, "asset")?
    };
    let expected = asset_tool::text_result(asset_tool::projection(&state));
    let expected_wire = serde_json::to_vec(&expected)?;
    let reply = context.call(&params).await?;
    assert!(reply.delivered.is_none());
    assert_eq!(serde_json::to_vec(&reply.value)?, expected_wire);
    let mut poll = params;
    poll["arguments"]["operation"] = json!("poll");
    assert_eq!(
        serde_json::to_vec(&context.call(&poll).await?.value)?,
        expected_wire
    );
    poll["arguments"]["feedbackOnly"] = json!(true);
    assert_eq!(
        context.call(&poll).await?.value,
        asset_tool::text_result(asset_tool::empty_feedback_poll(&state))
    );
    let connection = rusqlite::Connection::open_with_flags(
        temp.path().join("beaver.sqlite"),
        rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
    )?;
    let saved: String = connection.query_row(
        "SELECT value FROM entities WHERE kind='asset-task' AND id='asset'",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(saved, serde_json::to_string(&state)?);
    assert!(context.store.lock().unwrap().events("asset")?.is_empty());
    Ok(())
}
