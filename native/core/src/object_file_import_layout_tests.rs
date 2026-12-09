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

fn nested_model(root: &Path) -> Result<[PathBuf; 3]> {
    let textures = root.join("textures");
    fs::create_dir_all(&textures)?;
    let model = root.join("hero.gltf");
    let buffer = root.join("mesh.bin");
    let texture = textures.join("tile green.png");
    fs::write(
        &model,
        serde_json::to_vec(&json!({
            "asset":{"version":"2.0"},
            "buffers":[{"uri":"mesh.bin","byteLength":60}],
            "bufferViews":[{"buffer":0,"byteLength":36},
                           {"buffer":0,"byteOffset":36,"byteLength":24}],
            "accessors":[{"bufferView":0,"componentType":5126,"count":3,"type":"VEC3",
                "min":[0,0,0],"max":[1,1,0]},
                {"bufferView":1,"componentType":5126,"count":3,"type":"VEC2"}],
            "images":[{"uri":"textures/tile%20green.png"}],
            "textures":[{"source":0}],
            "materials":[{"pbrMetallicRoughness":{"baseColorTexture":{"index":0}}}],
            "meshes":[{"primitives":[{"attributes":{"POSITION":0,"TEXCOORD_0":1},"material":0}]}],
            "nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0
        }))?,
    )?;
    let vertices_and_uv = [
        0.0_f32, 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 1.,
    ];
    fs::write(
        &buffer,
        vertices_and_uv
            .into_iter()
            .flat_map(f32::to_le_bytes)
            .collect::<Vec<_>>(),
    )?;
    let mut png = std::io::Cursor::new(Vec::new());
    image::RgbImage::from_pixel(3, 2, image::Rgb([47, 185, 129]))
        .write_to(&mut png, image::ImageFormat::Png)?;
    fs::write(&texture, png.into_inner())?;
    fs::write(textures.join("private.txt"), b"not selected")?;
    Ok([model, buffer, texture])
}

fn path_selected(path: &Path) -> Result<String> {
    Ok(fs::canonicalize(path)?.to_string_lossy().replace('\\', "/"))
}

fn texture_reference(project: &Path, op: &Operation) -> Result<String> {
    let model_path = op
        .writes
        .iter()
        .find(|path| path.ends_with("/hero.gltf"))
        .context("missing imported model")?;
    let model: Value = serde_json::from_slice(&fs::read(project.join(model_path))?)?;
    let uri = model["images"][0]["uri"]
        .as_str()
        .context("missing texture")?;
    crate::object_run_recovery::candidate::publication::relative_model_resource(model_path, uri)?
        .context("missing local dependency")
}

#[test]
fn grouped_model_tree_restores_nested_selected_texture_with_exact_bytes_after_reopen() -> Result<()>
{
    let f = Fixture::new()?;
    let source = tempfile::tempdir()?;
    let [model, buffer, texture] = nested_model(&source.path().join("model folder"))?;
    let other = source.path().join("unrelated");
    fs::create_dir(&other)?;
    let same_name = other.join("tile green.png");
    fs::write(&same_name, b"separate explicit file")?;
    let input = [model, buffer, texture, same_name];
    let original = fs::read(&input[0])?;
    let png = fs::read(&input[2])?;
    let request = request(&input, true)?;
    let prepared = prep::prepare(&f.runtime.store(), &request)?;
    assert_eq!(
        prepared.layout_version,
        prep::FileLayout::GroupedModelTreeV3
    );
    let id = &prepared.preparation_id;
    let partial = execute_with(&f.runtime, id, &mut |point| {
        ensure!(point != "written", "fixture stop");
        Ok(())
    })?;
    assert_eq!(partial.state, State::Applying);
    assert_eq!(partial.writes.len(), 1);

    drop(source);
    let Fixture { runtime, temp } = f;
    drop(runtime);
    let reopened = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
    assert_eq!(prep::prepare(&reopened.store(), &request)?, prepared);
    let operation = execute(&reopened, id)?;
    assert_eq!(operation.state, State::ImportedPendingValidation);
    assert_eq!(operation.writes.len(), 4);
    assert_eq!(operation.object_ids.len(), 1);
    assert_eq!(execute(&reopened, id)?, operation);
    let project = reopened.project_root();
    let path = texture_reference(project, &operation)?;
    assert!(path.ends_with("/textures/tile green.png"));
    assert_eq!(fs::read(project.join(&path))?, png);
    let model_path = operation
        .writes
        .iter()
        .find(|p| p.ends_with("/hero.gltf"))
        .unwrap();
    assert_eq!(fs::read(project.join(model_path))?, original);
    let other_path = operation
        .writes
        .iter()
        .find(|p| p.ends_with("/tile green.png") && p.as_str() != path.as_str())
        .unwrap();
    assert_eq!(
        fs::read(project.join(other_path))?,
        b"separate explicit file"
    );
    assert!(!project.join(&path).with_file_name("private.txt").exists());
    assert_eq!(
        fs::read(project.join(model_path).with_file_name("mesh.bin"))?.len(),
        60
    );
    let record =
        crate::object_catalog::get(&reopened.store().lock().unwrap(), &operation.object_ids[0])?
            .unwrap();
    let manifest = crate::object_version_manifest::read_version(&record, &record.versions[0])?;
    assert_eq!(
        manifest.status,
        crate::object_version_manifest::VersionStatus::ImportedPendingValidation
    );
    for file in manifest.files {
        assert_eq!(
            crate::files::file_hash(&project.join(file.path))?,
            Some(file.sha256)
        );
    }
    Ok(())
}

#[test]
fn stored_v2_grouped_receipt_replays_its_flat_texture_path_after_source_offline() -> Result<()> {
    let f = Fixture::new()?;
    let source = tempfile::tempdir()?;
    let input = nested_model(source.path())?;
    let req = request(&input, true)?;
    let prepared = prep::prepare(&f.runtime.store(), &req)?;
    let mut v2 = serde_json::to_value(&prepared)?;
    v2["layoutVersion"] = json!("siblingFilesV2");
    v2["requestDigest"] = json!(object_import_snapshot::digest(&(
        prep::FileLayout::SiblingFilesV2,
        &req
    ))?);
    let id = &prepared.preparation_id;
    f.runtime
        .store()
        .lock()
        .unwrap()
        .put(prep::PREPARATION_KIND, id, &v2)?;
    let partial = execute_with(&f.runtime, id, &mut |point| {
        ensure!(point != "written", "fixture stop");
        Ok(())
    })?;
    assert_eq!(partial.state, State::Applying);
    drop(source);
    let Fixture { runtime, temp } = f;
    drop(runtime);
    let reopened = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
    assert_eq!(
        serde_json::to_value(prep::prepare(&reopened.store(), &req)?)?,
        v2
    );
    let operation = execute(&reopened, id)?;
    assert_eq!(operation.state, State::ImportedPendingValidation);
    let reference = texture_reference(reopened.project_root(), &operation)?;
    assert!(!reopened.project_root().join(reference).exists());
    assert!(operation.writes.iter().any(
        |path| path.ends_with("/tile green.png") && !path.ends_with("/textures/tile green.png")
    ));
    assert_eq!(get(&reopened, id)?, Some(operation));
    Ok(())
}

#[test]
fn grouped_model_trees_do_not_infer_layout_without_one_explicit_model_owner() -> Result<()> {
    for mode in ["no model", "two models", "different groups"] {
        let f = Fixture::new()?;
        let source = tempfile::tempdir()?;
        let [model, buffer, texture] = nested_model(source.path())?;
        let mut paths = vec![buffer, texture.clone()];
        if mode != "no model" {
            paths.push(model);
        }
        if mode == "two models" {
            let second = source.path().join("textures").join("source.blend");
            fs::write(&second, b"second explicitly selected model")?;
            paths.push(second);
        }
        let mut input = request(&paths, true)?;
        if mode == "different groups" {
            let texture_path = path_selected(&texture)?;
            input.groups[0].paths.retain(|path| path != &texture_path);
            input.groups.push(prep::FileImportGroup {
                id: "texture-only".into(),
                name: "Independent texture".into(),
                paths: vec![texture_path],
            });
        }
        let v3 = prep::prepare(&f.runtime.store(), &input)?;
        assert_eq!(v3.layout_version, prep::FileLayout::GroupedModelTreeV3);
        let v2 = prep::Preparation {
            layout_version: prep::FileLayout::SiblingFilesV2,
            ..v3.clone()
        };
        assert_eq!(
            super::plan::objects(&v3)?,
            super::plan::objects(&v2)?,
            "{mode}"
        );
    }
    Ok(())
}

#[test]
fn grouped_model_tree_detects_case_alias_collision_before_materialization() -> Result<()> {
    let f = Fixture::new()?;
    let source = tempfile::tempdir()?;
    let input = nested_model(source.path())?;
    let requested = request(&input, true)?;
    let mut prepared = prep::prepare(&f.runtime.store(), &requested)?;
    // Synthetic projection test: case variants cannot be created as separate
    // source files on default Windows filesystems.
    let texture_path = path_selected(&input[2])?;
    let mut alias = prepared
        .source
        .files
        .iter()
        .find(|f| f.path == texture_path)
        .unwrap()
        .clone();
    alias.relative_path = "TILE GREEN.PNG".into();
    alias.path = alias.path.replace("tile green.png", "TILE GREEN.PNG");
    alias.source_path = alias.path.clone();
    prepared.groups[0].paths.push(alias.path.clone());
    prepared.source.source.paths.push(alias.path.clone());
    prepared.source.files.push(alias);
    let error = super::plan::objects(&prepared).unwrap_err().to_string();
    assert!(error.contains("IMPORT_TARGET_PATH_COLLISION"));
    assert!(!f.runtime.project_root().join("imports").exists());
    Ok(())
}
