use super::*;
use beaver_core::project_storage::ProjectStore;
use std::fs;

#[test]
fn native_history_cursor_never_bypasses_the_authoritative_task_route() -> anyhow::Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("project");
    fs::create_dir(&root)?;
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    let host_root = temp.path().join("host");
    let host = Arc::new(Mutex::new(Store::open(&host_root)?));
    let project = json!({"id":"project","name":"Fixture","path":root});
    let task = json!({"id":"task","projectId":"project","status":"running"});
    {
        let host = host.lock().unwrap();
        host.put("project", "project", &project)?;
        host.put("task", "task", &task)?;
        host.event("task", "now", "message", "must not read host shadow")?;
    }
    {
        let project_store = ProjectStore::initialize(&root, "project")?;
        project_store.store().put("project", "project", &project)?;
        project_store.store().put("task", "task", &task)?;
        project_store
            .store()
            .event("task", "now", "message", "project history")?;
    }
    let router = ProjectStorageRouter::new(host.clone());
    let runtime = router.open_registered("project")?;
    let read = |input| task_events(&router, host.clone(), &host_root, Some(input));
    let legacy = read(json!({"id":"task"}))?;
    let initial = read(json!({"id":"task","historyCursor":null}))?;
    assert_eq!(
        legacy,
        json!([{"time":"now","kind":"message","text":"project history"}])
    );
    assert_eq!(initial["events"], legacy);
    let same_input = json!({"id":"task","historyCursor":initial["cursor"]});
    let unchanged = read(same_input.clone())?;
    assert_eq!(unchanged["retained"], 1);
    assert_eq!(unchanged["events"], json!([]));

    runtime.store().lock().unwrap().remove("task", "task")?;
    assert!(read(same_input).is_err());
    Ok(())
}
