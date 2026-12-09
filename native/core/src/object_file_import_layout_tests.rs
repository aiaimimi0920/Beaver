use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_file_import_preparation as prep,
    object_import_file_source, object_import_snapshot, project_storage::ProjectStore,
};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
};

fn request(paths: &[PathBuf], group: bool) -> Result<prep::Request> {
    let snapshot = object_import_file_source::inspect(paths)?;
    let groups = if group {
        vec![prep::FileImportGroup {
            id: "model-set".into(),
            name: "Model and resources".into(),
            paths: snapshot
                .files
                .iter()
                .map(|file| file.path.clone())
                .collect(),
        }]
    } else {
        vec![]
    };
    Ok(prep::Request {
        target_project_id: "project-1".into(),
        request_id: "import-sidecars".into(),
        snapshot,
        groups,
    })
}

fn model(path: &Path, uri: &str) -> Result<()> {
    let gltf = json!({"asset":{"version":"2.0"},"buffers":[{"uri":uri,"byteLength":4}]});
    fs::write(path, serde_json::to_vec(&gltf)?)?;
    Ok(())
}

fn resolve_buffer(f: &Fixture, operation: &Operation) -> Result<PathBuf> {
    let model = operation
        .writes
        .iter()
        .find(|p| p.ends_with("/model.gltf"))
        .unwrap();
    let model = f.runtime.project_root().join(model);
    let gltf: Value = serde_json::from_slice(&fs::read(&model)?)?;
    Ok(model
        .parent()
        .unwrap()
        .join(gltf["buffers"][0]["uri"].as_str().unwrap()))
}

#[test]
fn selected_gltf_and_sidecar_remain_neighbors_without_importing_unselected_files() -> Result<()> {
    let src = tempfile::tempdir()?;
    let source = src.path().join("模型 01");
    fs::create_dir(&source)?;
    let gltf = source.join("model.gltf");
    let bin = source.join("mesh.bin");
    model(&gltf, "mesh.bin")?;
    fs::write(&bin, [1, 2, 3, 4])?;
    fs::write(source.join("private.txt"), "not selected")?;
    for group in [false, true] {
        let f = Fixture::new()?;
        let request = request(&[gltf.clone(), bin.clone()], group)?;
        let receipt = prep::prepare(&f.runtime.store(), &request)?;
        let op = execute(&f.runtime, &receipt.preparation_id)?;
        assert_eq!(op.state, State::ImportedPendingValidation);
        assert_eq!(op.object_ids.len(), if group { 1 } else { 2 });
        assert_eq!(op.writes.len(), 2);
        let buffer = resolve_buffer(&f, &op)?;
        assert_eq!(fs::read(&buffer)?, [1, 2, 3, 4]);
        assert!(!buffer.with_file_name("private.txt").exists());
    }
    Ok(())
}

#[test]
fn unrelated_directories_with_identically_named_buffers_do_not_collide() -> Result<()> {
    let f = Fixture::new()?;
    let src = tempfile::tempdir()?;
    let left = src.path().join("left");
    let right = src.path().join("right");
    fs::create_dir(&left)?;
    fs::create_dir(&right)?;
    let gltf = left.join("model.gltf");
    model(&gltf, "mesh.bin")?;
    fs::write(left.join("mesh.bin"), b"LEFT")?;
    fs::write(right.join("mesh.bin"), b"RGHT")?;
    let req = request(&[right.join("mesh.bin"), gltf, left.join("mesh.bin")], true)?;
    let receipt = prep::prepare(&f.runtime.store(), &req)?;
    let op = execute(&f.runtime, &receipt.preparation_id)?;
    assert_eq!(op.state, State::ImportedPendingValidation);
    assert_eq!(fs::read(resolve_buffer(&f, &op)?)?, b"LEFT");
    let mut contents = op
        .writes
        .iter()
        .filter(|s| s.ends_with("/mesh.bin"))
        .map(|p| fs::read(f.runtime.project_root().join(p)))
        .collect::<std::io::Result<Vec<_>>>()?;
    contents.sort();
    assert_eq!(contents, [b"LEFT".to_vec(), b"RGHT".to_vec()]);
    Ok(())
}

#[test]
fn redundantly_picking_a_nested_file_keeps_the_selected_folder_layout() -> Result<()> {
    let f = Fixture::new()?;
    let src = tempfile::tempdir()?;
    let nested = src.path().join("nested");
    fs::create_dir(&nested)?;
    model(&src.path().join("model.gltf"), "nested/mesh.bin")?;
    let bin = nested.join("mesh.bin");
    fs::write(&bin, b"mesh")?;
    let req = request(&[src.path().to_owned(), bin], true)?;
    let receipt = prep::prepare(&f.runtime.store(), &req)?;
    let op = execute(&f.runtime, &receipt.preparation_id)?;
    assert_eq!(op.state, State::ImportedPendingValidation);
    assert_eq!(op.writes.len(), 2);
    assert_eq!(fs::read(resolve_buffer(&f, &op)?)?, b"mesh");
    Ok(())
}

#[test]
fn legacy_preparation_resumes_the_original_layout_after_source_disappears() -> Result<()> {
    let f = Fixture::new()?;
    let src = tempfile::tempdir()?;
    let gltf = src.path().join("model.gltf");
    let bin = src.path().join("mesh.bin");
    model(&gltf, "mesh.bin")?;
    fs::write(&bin, b"mesh")?;
    let req = request(&[gltf, bin], true)?;
    let current = prep::prepare(&f.runtime.store(), &req)?;
    let mut legacy = serde_json::to_value(&current)?;
    assert!(legacy
        .as_object_mut()
        .unwrap()
        .remove("layoutVersion")
        .is_some());
    legacy["requestDigest"] = json!(object_import_snapshot::digest(&req)?);
    let id = &current.preparation_id;
    f.runtime
        .store()
        .lock()
        .unwrap()
        .put(prep::PREPARATION_KIND, id, &legacy)?;
    let partial = execute_with(&f.runtime, id, &mut |point| {
        ensure!(point != "written", "interrupted");
        Ok(())
    })?;
    assert_eq!(partial.state, State::Applying);
    assert_eq!(partial.writes.len(), 1);
    drop(src);
    let Fixture { runtime, temp } = f;
    drop(runtime);
    let reopened = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
    assert_eq!(
        serde_json::to_value(prep::prepare(&reopened.store(), &req)?)?,
        legacy
    );
    let finished = execute(&reopened, id)?;
    assert_eq!(finished.state, State::ImportedPendingValidation);
    assert_eq!(finished.writes.len(), 2);
    let mut roots: Vec<_> = finished
        .writes
        .iter()
        .map(|p| {
            Path::new(p)
                .parent()
                .unwrap()
                .file_name()
                .unwrap()
                .to_str()
                .unwrap()
        })
        .collect();
    roots.sort();
    assert_eq!(roots, ["root-0", "root-1"]);
    assert_eq!(get(&reopened, id)?, Some(finished));
    Ok(())
}
