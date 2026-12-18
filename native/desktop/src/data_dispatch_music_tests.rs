use super::*;
use beaver_core::documents;

#[test]
fn music_attach_take_needs_explicit_mode_and_can_be_rolled_back() -> anyhow::Result<()> {
    let temp = tempfile::tempdir()?;
    let (root, host, router, _runtime) = open_project(&temp, "project-a")?;
    fs::write(
        root.join("project.godot"),
        "config_version=5\n[application]\n",
    )?;
    let path = "opening.btake";
    let mut live =
        beaver_music::Session::live(include_str!("../../../resources/music/harbor.bmus"))?;
    live.render(&mut [[0.0; 2]; 512], |_| {});
    let raw = live.snapshot()?;
    fs::write(root.join(path), &raw)?;
    let doc = documents::read_document(&root, path)?;
    let install =
        |input| music_attach_operation(&router, host.clone(), &host_root(temp.path()), Some(input));
    let mut request = json!({"id":"project-a","path":path,"revision":doc["revision"]});
    assert!(install(request.clone()).is_err());
    for mode in [Value::Null, json!("auto"), json!("score")] {
        request["mode"] = mode;
        assert!(install(request.clone()).is_err());
    }
    assert!(!root.join("addons").exists());
    request["mode"] = json!("take");
    let result = install(request);
    if include_bytes!("../../../output/music-addon/embedded.bin").is_empty() {
        assert!(result.unwrap_err().to_string().contains("未内嵌"));
        return Ok(());
    }
    let result = result?;
    let id = result["id"].as_str().unwrap();
    assert_eq!(router.runtime_for_task(id)?.project_id(), "project-a");
    assert_eq!(result["title"], "接入开场演奏 · opening.btake");
    assert_eq!(result["baseline"][path], doc["revision"]);
    let scene = root.join("addons/beaver_music/startup.tscn");
    assert!(fs::read_to_string(&scene)?.contains(doc["revision"].as_str().unwrap()));
    complete_task_action(
        &router,
        host.clone(),
        &host_root(temp.path()),
        "task.rollback",
        Some(json!({"id":id,"keep":[]})),
    )?;
    assert!(!scene.exists());
    assert_eq!(fs::read_to_string(root.join(path))?, raw);
    Ok(())
}

#[test]
fn task_music_comparison_uses_the_project_journal_even_after_rollback() -> anyhow::Result<()> {
    let temp = tempfile::tempdir()?;
    let (root, host, router, runtime) = open_project(&temp, "project-a")?;
    let original = include_str!("../../../resources/music/harbor.bmus");
    let mut score: Value = serde_json::from_str(original)?;
    score["bars"][4]["drums"] = json!("hhhhhhhhhhhhhhhh");
    let edited = score.to_string();
    let relative = "theme.bmus";
    fs::write(root.join(relative), original)?;
    let first = documents::read_document(&root, relative)?;
    let store = runtime.store();
    let files = runtime.files();
    let task = documents::save_document(
        &mut store.lock().unwrap(),
        files.as_ref(),
        "project-a",
        relative,
        &edited,
        first["revision"].as_str(),
    )?;
    let id = task["id"].as_str().unwrap();
    router.index_task(&task)?;
    let get = |input| {
        task_resource_operation(
            &router,
            host.clone(),
            &host_root(temp.path()),
            "task.musicComparison",
            Some(input),
        )
    };
    let input = json!({"id":id,"path":relative});
    let pair = get(input.clone())?;
    assert_eq!(pair["before"]["text"], original);
    assert_eq!(pair["after"]["text"], edited);
    assert_eq!(pair["before"]["revision"], first["revision"]);
    assert_eq!(pair["after"]["revision"], task["changes"][0]["after"]);
    assert_eq!(pair["projectId"], "project-a");
    assert_eq!(pair["id"], id);
    assert_eq!(pair["path"], relative);
    for bad in [
        json!({"id": id, "path": relative, "hash": first["revision"]}),
        json!({"id": id, "path": "missing.bmus"}),
        json!({"id": id, "path": "../theme.bmus"}),
        json!({"id": id, "path": "project.godot"}),
    ] {
        assert!(get(bad).is_err());
    }
    complete_task_action(
        &router,
        host.clone(),
        &host_root(temp.path()),
        "task.rollback",
        Some(json!({"id":id,"keep":[]})),
    )?;
    assert_eq!(fs::read_to_string(root.join(relative))?, original);
    // Saving a chosen snapshot is a separate document task. In particular,
    // null is create-only, not permission to replace a newer document.
    let copy = |path: &str, side: &str| {
        document_save_operation(
            &router,
            host.clone(),
            &host_root(temp.path()),
            Some(
                json!({"id":pair["projectId"],"path":path,"revision":null,"text":pair[side]["text"]}),
            ),
        )
    };
    assert!(copy(relative, "after").is_err());
    let before = "music/task-before-test.bmus";
    let after = "music/task-after-test.bmus";
    let saved = copy(after, "after")?;
    assert_eq!(saved["changes"][0]["after"], pair["after"]["revision"]);
    assert!(copy(after, "before").is_err());
    copy(before, "before")?;
    assert_eq!(documents::read_document(&root, after)?["text"], edited);
    complete_task_action(
        &router,
        host.clone(),
        &host_root(temp.path()),
        "task.rollback",
        Some(json!({"id":saved["id"],"keep":[]})),
    )?;
    assert!(!root.join(after).exists());
    assert_eq!(documents::read_document(&root, before)?["text"], original);
    assert_eq!(fs::read_to_string(root.join(relative))?, original);
    assert_eq!(get(input.clone())?, pair);
    // Neither of these two versions on disk now represents the task output.
    fs::write(root.join(relative), "current")?;
    fs::write(
        root.join(".beaver/workspaces").join(id).join(relative),
        "draft",
    )?;
    assert_eq!(get(input.clone())?, pair);
    // A different but valid score cannot replace the frozen bytes.
    let hash = pair["after"]["revision"].as_str().unwrap();
    fs::write(files.blob(hash)?, original)?;
    let error = get(input).unwrap_err().to_string();
    assert!(
        error.contains("任务后") && error.contains("快照摘要不符"),
        "{error}"
    );
    Ok(())
}
