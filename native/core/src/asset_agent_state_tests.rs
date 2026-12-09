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
