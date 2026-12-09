use super::*;
use std::fs;

#[test]
fn run_all_keeps_each_durable_snapshot_and_exact_replay() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("stage");
    let data = temp.path().join("data");
    fs::create_dir(&root)?;
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    fs::write(root.join("hero.gd"), "extends Node\n")?;
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    for id in ["project", "outside"] {
        store.put("project", id, &json!({"id":id,"path":root}))?;
    }
    let mut flow_ids = Vec::new();
    for (project, key, retired) in [
        ("project", "scene", ""),
        ("project", "combat", ""),
        ("project", "retired", "old fixture"),
        ("outside", "outside", ""),
    ] {
        let def = serde_json::from_value(json!({
            "key":key,"name":"Inspect game state","category":"feature","purpose":"Review the authored scene",
            "entry":"hero.gd","retiredReason":retired,
            "steps":[{"id":"before","kind":"capture"}],
        }))?;
        let flow = repository::save_flow(&mut store, project, def, 0)?;
        if project == "project" && retired.is_empty() {
            flow_ids.insert(0, Some(flow.id));
        }
    }
    flow_ids.insert(0, None); // Code validation remains first.

    let original_snapshot = files.capture(&root)?;
    for (task, project) in [("owned-task", "project"), ("other-task", "outside")] {
        store.put("task", task, &json!({"id":task, "projectId":project}))?;
    }
    let foreign_request = json!({
        "projectId":"project","requestId":"foreign-batch","taskId":"other-task"
    });
    let refused = enqueue(&mut store, &files, "validation.run.all", &foreign_request).unwrap_err();
    assert_eq!(refused.to_string(), "Task belongs to another project");
    assert!(store.list::<Run>("validationRun")?.is_empty());
    let request = json!({"projectId":"project","requestId":"first-batch","taskId":"owned-task"});
    let first = enqueue(&mut store, &files, "validation.run.all", &request)?;
    assert_eq!(first["snapshotId"], repository::digest(&original_snapshot)?);
    let read_batch = |store: &Store, receipt: &Value| -> Result<Vec<Run>> {
        let ids = receipt["runIds"].as_array().context("missing run ids")?;
        ids.iter()
            .map(|id| repository::get(store, "validationRun", id.as_str().unwrap()))
            .collect()
    };
    let first_rows = read_batch(&store, &first)?;
    assert_eq!(
        first_rows
            .iter()
            .map(|run| run.flow.as_ref().map(|flow| flow.id.clone()))
            .collect::<Vec<_>>(),
        flow_ids
    );
    assert!(first_rows.iter().all(|run| {
        run.managed
            && run.task_id.as_deref() == Some("owned-task")
            && run.snapshot == original_snapshot
            && first["snapshotId"] == run.snapshot_id
    }));

    fs::write(root.join("hero.gd"), "extends Node2D\n")?;
    let new_snapshot = files.capture(&root)?;
    assert_ne!(original_snapshot, new_snapshot);
    assert_eq!(
        enqueue(&mut store, &files, "validation.run.all", &request)?,
        first
    );
    let next = enqueue(
        &mut store,
        &files,
        "validation.run.all",
        &json!({
            "projectId":"project","requestId":"next-batch"
        }),
    )?;
    assert_eq!(next["snapshotId"], repository::digest(&new_snapshot)?);
    let next_rows = read_batch(&store, &next)?;
    assert!(next_rows
        .iter()
        .all(|run| { run.snapshot == new_snapshot && next["snapshotId"] == run.snapshot_id }));
    assert!(read_batch(&store, &first)?
        .iter()
        .all(|run| run.snapshot == original_snapshot));
    assert_eq!(
        store.list::<Run>("validationRun")?.len(),
        2 * flow_ids.len()
    );
    Ok(())
}
