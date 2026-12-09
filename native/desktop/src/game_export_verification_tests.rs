use super::verify_export;
use crate::game_storage::ExportVerification;
use anyhow::{Context, Result};
use beaver_core::{
    export_bundle, project_storage::ProjectStore, project_storage_router::ProjectStorageRouter,
    store::Store,
};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
};

fn bundle(parent: &Path, name: &str, validation: &Value) -> Result<PathBuf> {
    let root = parent.join(name);
    fs::create_dir(&root)?;
    let mut payload = vec![0; 2048];
    payload[..4].copy_from_slice(b"\x7fELF");
    fs::write(root.join("game"), payload)?;
    let manifest = json!({
        "version": 2,
        "entry": "game",
        "platform": "Linux",
        "files": export_bundle::capture(&root)?,
        "validation": validation,
    });
    fs::write(root.join("export-manifest.json"), manifest.to_string())?;
    Ok(root)
}

fn store(parent: &Path) -> Result<Arc<Mutex<Store>>> {
    Ok(Arc::new(Mutex::new(Store::open(&parent.join("host"))?)))
}

fn register_local(
    parent: &Path,
    host: &Arc<Mutex<Store>>,
    id: &str,
    delivery: &Value,
) -> Result<()> {
    let root = parent.join(id);
    fs::create_dir(&root)?;
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    let mut project = json!({"id": id, "path": root});
    // A real host registration can predate the local delivery receipt.
    host.lock().unwrap().put("project", id, &project)?;
    project["delivery"] = delivery.clone();
    let project_store = ProjectStore::initialize(&root, id)?;
    project_store.store().put("project", id, &project)?;
    Ok(())
}

fn project(store: &Arc<Mutex<Store>>, id: &str) -> Result<Value> {
    store
        .lock()
        .unwrap()
        .get("project", id)?
        .context("fixture project missing")
}

#[test]
fn scoped_verification_records_only_the_healthy_owner() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let host = store(temp.path())?;
    let provenance = json!({"purpose":"formal","releaseCheckId":"a-check"});
    let a_bundle = bundle(temp.path(), "a-export", &provenance)?;
    register_local(
        temp.path(),
        &host,
        "a",
        &json!({"status":"exported","path":a_bundle,"validation":provenance}),
    )?;
    let b_bundle = bundle(temp.path(), "b-export", &Value::Null)?;
    let b = json!({
        "id":"b",
        "path":temp.path().join("offline-b"),
        "delivery":{"status":"exported","path":b_bundle},
    });
    host.lock().unwrap().put("project", "b", &b)?;
    let router = ProjectStorageRouter::new(host.clone());

    let result = verify_export(&router, &host, &json!({"projectId":"a","path":a_bundle}))
        .map_err(anyhow::Error::msg)?;
    assert_eq!(result["files"], 1);
    let runtime = router.runtime_for_project("a")?;
    let a = project(&runtime.store(), "a")?;
    assert_eq!(a["delivery"]["status"], "verified");
    assert_eq!(a["delivery"]["validation"], provenance);
    assert!(project(&host, "a")?["delivery"].is_null());

    let error = verify_export(&router, &host, &json!({"projectId":"b","path":b_bundle}))
        .expect_err("an offline recorded owner must not fall back to the host");
    assert!(error.contains("无法打开导出关联项目"), "{error}");
    assert_eq!(project(&host, "b")?, b);
    Ok(())
}

#[test]
fn scoped_verification_never_falls_back_to_untracked_or_other_project() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let host = store(temp.path())?;
    let tracked = bundle(temp.path(), "tracked", &Value::Null)?;
    let untracked = bundle(temp.path(), "untracked", &Value::Null)?;
    let delivery = json!({"status":"exported","path":tracked});
    register_local(temp.path(), &host, "a", &delivery)?;
    let router = ProjectStorageRouter::new(host.clone());

    for wrong in [
        json!({"projectId":"a","path":untracked}),
        json!({"projectId":"unknown","path":tracked}),
        json!({"projectId":"a","id":"b","path":tracked}),
        json!({"projectId":"","path":tracked}),
        json!({"projectId":null,"path":tracked}),
    ] {
        assert!(verify_export(&router, &host, &wrong).is_err(), "{wrong}");
    }
    // A path-only request can still check an unregistered bundle without writing a receipt.
    let result =
        verify_export(&router, &host, &json!({"path":untracked})).map_err(anyhow::Error::msg)?;
    assert_eq!(result["files"], 1);
    let local = router.runtime_for_project("a")?.store();
    assert_eq!(project(&local, "a")?["delivery"], delivery);
    Ok(())
}

#[test]
fn verification_cannot_overwrite_a_receipt_that_changed_mid_check() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let host = store(temp.path())?;
    let path = temp.path().join("export");
    register_local(temp.path(), &host, "a", &json!({"path":path,"revision":1}))?;
    let router = ProjectStorageRouter::new(host.clone());
    let input = json!({"projectId":"a","path":path});
    let request = ExportVerification::from_input(&input)?;
    let selection = request.resolve(&router, &host)?.context("missing owner")?;
    let local = router.runtime_for_project("a")?.store();
    let mut newer = project(&local, "a")?;
    newer["delivery"]["revision"] = json!(2);
    local.lock().unwrap().put("project", "a", &newer)?;

    let mut result = Ok(json!({"path":path,"files":1}));
    assert!(selection
        .record_verification(&router, &host, request.path, &mut result)
        .is_err());
    assert_eq!(project(&local, "a")?, newer);
    Ok(())
}
