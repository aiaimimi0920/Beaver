//! Compare the borrowed manifest decoder with its historical owned wire path.
use super::{read, read_frozen_version, read_version, VersionManifest};
use crate::{object_catalog::ObjectRecord, project_storage::ProjectStore};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

const DIGEST: &str = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";

fn retained() -> Result<ObjectRecord> {
    Ok(serde_json::from_value(json!({
    "id":"warehouse","projectId":"p","name":"夜景仓库","category":"Scenes",
    "tags":["interior"],"thumbnailPath":"cover/warehouse.png","parentObjectId":"district",
    "components":[],"files":[],"references":[],"versions":[{
        "versionId":"retained-1","manifest":{
            "schemaVersion":1,"projectId":"p","objectId":"warehouse","versionId":"retained-1",
            "status":"accepted","name":"夜景仓库\nA \"gate\"","category":"Scenes",
            "tags":["interior"],"thumbnailPath":"cover/warehouse.png","parentObjectId":"district",
            "components":[{"id":"doorway","kind":"static-mesh","name":"入口"}],
            "files":[{"path":"scenes/仓库/墙面.tscn","role":"scene","bytes":5,"sha256":DIGEST}],
            "references":[{"projectId":"p","objectId":"door-frame","versionId":"door-frame-v1"}]
        }
    }]}))?)
}

#[test]
fn borrowed_version_manifest_keeps_legacy_defaults_and_exact_validated_wire() -> Result<()> {
    let temp = tempfile::tempdir()?;
    fs::write(temp.path().join("project.godot"), "config_version=5\n")?;
    let project = ProjectStore::initialize(temp.path(), "p")?;
    project.store().put("object", "warehouse", &retained()?)?;
    let row: ObjectRecord = project.store().get("object", "warehouse")?.unwrap();
    let version = &row.versions[0];
    let raw = serde_json::to_vec(version)?;
    let expected: VersionManifest = serde_json::from_value(version.manifest.clone())?;
    for decoded in [
        read(&row, version)?,
        read_version(&row, version)?,
        read_frozen_version(&row, version)?,
    ] {
        assert_eq!(
            serde_json::to_vec(&decoded)?,
            serde_json::to_vec(&expected)?
        );
    }
    assert_eq!(serde_json::to_vec(version)?, raw);

    let mut legacy = version.clone();
    let body = legacy.manifest.as_object_mut().unwrap();
    for field in ["category", "tags", "thumbnailPath", "parentObjectId"] {
        body.remove(field);
    }
    let expected: VersionManifest = serde_json::from_value(legacy.manifest.clone())?;
    assert_eq!(read_frozen_version(&row, &legacy)?, expected);
    assert!(read_version(&row, &legacy)
        .unwrap_err()
        .to_string()
        .contains("IMPORT_VERSION_METADATA_MISMATCH"));
    legacy.manifest["status"] = json!("captured");
    assert!(read_frozen_version(&row, &legacy).is_ok());
    assert!(read(&row, &legacy)
        .unwrap_err()
        .to_string()
        .contains("IMPORT_VERSION_NOT_ACCEPTED"));
    Ok(())
}

#[test]
fn borrowed_version_manifest_preserves_serde_and_provenance_failures() -> Result<()> {
    let row = retained()?;
    let version = &row.versions[0];
    let mut unknown = version.clone();
    unknown.manifest["files"][0]["extra"] = json!("unexpected");
    let mut wrong_size = version.clone();
    wrong_size.manifest["files"][0]["bytes"] = json!("5");
    let mut unknown_status = version.clone();
    unknown_status.manifest["status"] = json!("unknown");
    for bad in [unknown, wrong_size, unknown_status] {
        let legacy_error =
            serde_json::from_value::<VersionManifest>(bad.manifest.clone()).unwrap_err();
        assert_eq!(
            read_frozen_version(&row, &bad).unwrap_err().to_string(),
            format!("IMPORT_VERSION_UNSUPPORTED: warehouse/retained-1: {legacy_error}")
        );
    }

    for (field, value, code) in [
        (
            "/projectId",
            json!("other-project"),
            "IMPORT_VERSION_IDENTITY_MISMATCH",
        ),
        (
            "/files/0/sha256",
            json!("invalid"),
            "IMPORT_VERSION_INVALID_FILE",
        ),
        (
            "/references/0/versionId",
            Value::Null,
            "IMPORT_REFERENCE_NOT_PINNED",
        ),
    ] {
        let mut bad = version.clone();
        *bad.manifest.pointer_mut(field).unwrap() = value;
        assert!(read_frozen_version(&row, &bad)
            .unwrap_err()
            .to_string()
            .contains(code));
    }
    Ok(())
}
