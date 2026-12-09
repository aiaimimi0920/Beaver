use super::{inspect, select, BrowseManifest, BrowseMemo, ImportVersion, BROWSE_MEMO_BYTES};
use crate::{
    object_catalog::{ObjectRecord, ObjectVersion},
    object_external_snapshot,
    project_storage::ProjectStore,
};
use anyhow::{Context, Result};
use serde_json::{json, Value};
use std::{fs, rc::Rc};

fn catalog_object(id: &str, version_ids: &[&str], reference: Option<&str>) -> ObjectRecord {
    let versions = version_ids
        .iter()
        .map(|version| {
            let references = match reference {
                Some(version_id) => {
                    json!([{"projectId":"studio","objectId":"library","versionId":version_id}])
                }
                None => json!([]),
            };
            ObjectVersion {
                version_id: (*version).into(),
                manifest: json!({
                    "schemaVersion":1,"projectId":"studio","objectId":id,"versionId":version,
                    "status":"accepted","name":id,"category":"Props",
                    "components":[],"references":references,
                    "files":[{"path":format!("{id}.tscn"),"role":"scene","bytes":4,"sha256":"0".repeat(64)}]
                }),
            }
        })
        .collect();
    ObjectRecord {
        id: id.into(),
        project_id: "studio".into(),
        name: id.into(),
        category: "Props".into(),
        tags: vec![],
        thumbnail_path: None,
        parent_object_id: None,
        revision: 0,
        components: vec![],
        files: vec![],
        references: vec![],
        versions,
    }
}

fn independent_selections(objects: &[ObjectRecord]) -> Vec<ImportVersion> {
    let mut result = Vec::new();
    for object in objects {
        for version in &object.versions {
            let (source_digest, blocker) =
                match select(objects, "studio", &object.id, &version.version_id) {
                    Ok(selection) => (Some(selection.digest), None),
                    Err(error) => (None, Some(error.to_string())),
                };
            result.push(ImportVersion {
                object_id: object.id.clone(),
                version_id: version.version_id.clone(),
                source_digest,
                blocker,
            });
        }
    }
    result
}

#[test]
fn import_catalog_inspection_preserves_wire_receipts_from_an_isolated_sqlite_snapshot() -> Result<()>
{
    let temp = tempfile::tempdir()?;
    fs::write(temp.path().join("project.godot"), "config_version=5\n")?;
    let owner = ProjectStore::initialize(temp.path(), "studio")?;
    owner
        .store()
        .put("project", "studio", &json!({"id":"studio"}))?;
    let hero = catalog_object(
        "hero",
        &["hero-1", "hero-2", "hero-3", "hero-4", "hero-5"],
        Some("lib-1"),
    );
    let library = catalog_object("library", &["lib-1", "lib-2"], None);
    owner.store().put("object", "hero", &hero)?;
    owner.store().put("object", "library", &library)?;
    drop(owner);

    let initial = object_external_snapshot::read(temp.path(), "studio", None)?;
    assert_eq!(
        serde_json::to_vec(&initial.import_versions)?,
        serde_json::to_vec(&independent_selections(&initial.objects))?
    );
    assert_eq!(initial.import_versions.len(), 7);
    assert!(initial
        .import_versions
        .iter()
        .all(|version| version.source_digest.is_some()));
    let filtered = object_external_snapshot::read(temp.path(), "studio", Some("hero"))?;
    assert_eq!(filtered.objects.len(), 1);
    // A hidden dependency must still participate in the visible version digest.
    assert_eq!(filtered.import_versions, initial.import_versions[..5]);

    let owner = ProjectStore::open(temp.path(), "studio")?;
    let mut library: ObjectRecord = owner
        .store()
        .get("object", "library")?
        .context("library absent")?;
    library.versions[0].manifest["files"][0]["sha256"] = Value::String("1".repeat(64));
    owner.store().put("object", "library", &library)?;
    drop(owner);
    let next = object_external_snapshot::read(temp.path(), "studio", None)?;
    for (updated, old) in next.import_versions[..5]
        .iter()
        .zip(&initial.import_versions)
    {
        assert_ne!(
            updated, old,
            "each visible root depends on the changed source"
        );
    }
    assert_eq!(
        serde_json::to_vec(&next.import_versions)?,
        serde_json::to_vec(&independent_selections(&next.objects))?
    );
    Ok(())
}

#[test]
fn import_catalog_inspection_keeps_global_and_version_specific_blockers() {
    let hero = catalog_object("hero", &["hero-1"], Some("lib-1"));
    let library = catalog_object("library", &["lib-1"], None);
    let mut unrelated_foreign = catalog_object("foreign", &[], None);
    unrelated_foreign.project_id = "other-project".into();
    let wrong_project = vec![hero.clone(), library.clone(), unrelated_foreign];
    let duplicate_object = vec![hero.clone(), library.clone(), library.clone()];
    for malformed in [wrong_project, duplicate_object] {
        let inspected = inspect(&malformed, "studio");
        assert_eq!(inspected, independent_selections(&malformed));
        assert!(inspected.iter().all(|version| {
            version.source_digest.is_none()
                && version
                    .blocker
                    .as_deref()
                    .is_some_and(|message| message.starts_with("IMPORT_INVALID_OBJECT_CATALOG:"))
        }));
    }

    let mut pending = library.clone();
    pending.versions[0].manifest["status"] = json!("captured");
    let mut duplicate_version = library.clone();
    duplicate_version.versions.push(library.versions[0].clone());
    let mut conflict = library;
    conflict.versions[0].manifest["files"][0]["path"] = json!("hero.tscn");
    for (catalog, blocker) in [
        (vec![hero.clone(), pending], "IMPORT_VERSION_NOT_ACCEPTED"),
        (
            vec![hero.clone(), duplicate_version],
            "IMPORT_VERSION_MISSING_OR_DUPLICATE",
        ),
        (vec![hero.clone(), conflict], "IMPORT_FILE_OWNER_CONFLICT"),
        (vec![hero], "IMPORT_REFERENCE_MISSING"),
    ] {
        let inspected = inspect(&catalog, "studio");
        assert_eq!(inspected, independent_selections(&catalog));
        assert!(inspected[0].source_digest.is_none());
        assert!(inspected[0]
            .blocker
            .as_deref()
            .unwrap()
            .starts_with(blocker));
    }
}

#[test]
fn browse_memo_reuses_only_one_bounded_immutable_dependency() -> Result<()> {
    let original = catalog_object("library", &["lib-1"], None);
    let mut different = original.clone();
    different.versions[0].manifest["files"][0]["sha256"] = json!("1".repeat(64));
    let mut oversized = original.clone();
    oversized.versions[0].manifest["files"][0]["role"] = json!("x".repeat(BROWSE_MEMO_BYTES));
    let sibling = catalog_object("different", &["different-1"], None);
    let owned_version = &original.versions[0];

    let mut memo = BrowseMemo::default();
    assert!(matches!(
        memo.read(&original, owned_version, false)?,
        BrowseManifest::Fresh(_)
    ));
    assert!(memo.previous.is_none());
    assert!(matches!(
        memo.read(&original, owned_version, true)?,
        BrowseManifest::Fresh(_)
    ));
    let BrowseManifest::Shared(first) = memo.read(&original, owned_version, true)? else {
        panic!("the second validated dependency should be retained");
    };
    let BrowseManifest::Shared(reused) = memo.read(&original, owned_version, true)? else {
        panic!("the same immutable manifest should reuse its validation");
    };
    assert!(Rc::ptr_eq(&first, &reused));
    assert_eq!(
        serde_json::to_vec(&BrowseManifest::Shared(reused))?,
        serde_json::to_vec(first.as_ref())?
    );
    assert!(matches!(
        memo.read(&original, owned_version, false)?,
        BrowseManifest::Fresh(_)
    ));
    let BrowseManifest::Fresh(current) = memo.read(&different, &different.versions[0], true)?
    else {
        panic!("equal logical identity must not stand in for an independent record");
    };
    assert_ne!(&current, first.as_ref());
    for _ in 0..3 {
        assert!(matches!(
            memo.read(&sibling, &sibling.versions[0], true)?,
            BrowseManifest::Fresh(_)
        ));
    }
    assert!(Rc::ptr_eq(&memo.saved.as_ref().unwrap().1, &first));

    let mut cold = BrowseMemo::default();
    for _ in 0..3 {
        assert!(matches!(
            cold.read(&oversized, &oversized.versions[0], true)?,
            BrowseManifest::Fresh(_)
        ));
    }
    assert!(cold.saved.is_none());
    assert!(cold.disabled);
    Ok(())
}
