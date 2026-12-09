use super::{dependencies, PROJECT_CONFIG, RUNNER};
use crate::{
    files::Snapshot,
    object_catalog::ObjectFile,
    object_catalog_test_fixture::{capture_request, Fixture},
    object_registration, object_scene_preview, object_version_capture,
    validation::{evidence, model::Run, repository, runner},
};
use anyhow::Result;
use serde_json::{json, Value};
use std::{
    fs,
    path::Path,
    sync::{atomic::AtomicBool, Arc},
};

const MODEL: &str = "models/scene/edge.gltf";
const BUFFER: &str = "models/assets/position data.bin";
const URI: &str = "../assets/position%20data.bin";

fn triangle() -> Vec<u8> {
    [14.0f32, -35.0, -5.0, 14.8, -35.0, -5.0, 14.0, -15.0, -5.0]
        .into_iter()
        .flat_map(f32::to_le_bytes)
        .collect()
}

fn document() -> Value {
    json!({
        "asset":{"version":"2.0"},"buffers":[{"byteLength":36,"uri":URI}],
        "bufferViews":[{"buffer":0,"byteLength":36,"target":34962}],
        "accessors":[{"bufferView":0,"componentType":5126,"count":3,"type":"VEC3",
                      "min":[14,-35,-5],"max":[14.8,-15,-5]}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0},"mode":4}]}],
        "nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0
    })
}

fn write(root: &Path, path: &str, data: impl AsRef<[u8]>) -> Result<()> {
    let path = root.join(path);
    fs::create_dir_all(path.parent().unwrap())?;
    fs::write(path, data)?;
    Ok(())
}

fn snapshot(f: &Fixture, document: &Value) -> Result<Snapshot> {
    write(f.temp.path(), MODEL, serde_json::to_vec(document)?)?;
    write(f.temp.path(), BUFFER, triangle())?;
    write(
        f.temp.path(),
        "project.godot",
        b"config_version=5\n[autoload]\nNo=".as_slice(),
    )?;
    write(f.temp.path(), "unrelated.gd", "extends Node\n")?;
    Ok(f.runtime.files().capture(f.temp.path())?)
}

#[test]
fn gltf_static_preview_stages_only_exact_frozen_model_and_local_sidecars() -> Result<()> {
    let f = Fixture::new()?;
    let snapshot = snapshot(&f, &document())?;
    write(f.temp.path(), BUFFER, "different live data")?;
    let sandbox = tempfile::tempdir()?;
    let result = dependencies::stage(
        &f.runtime.files(),
        &snapshot,
        MODEL,
        sandbox.path(),
        &AtomicBool::new(false),
    )?;
    assert_eq!(result.sha256, snapshot[MODEL]);
    assert_eq!(fs::read(sandbox.path().join(BUFFER))?, triangle());
    assert!(!sandbox.path().join("project.godot").exists());
    assert!(!sandbox.path().join("unrelated.gd").exists());
    assert_eq!(
        fs::read(f.temp.path().join(BUFFER))?,
        b"different live data"
    );
    Ok(())
}

#[test]
fn gltf_static_preview_parses_one_bom_without_rewriting_frozen_bytes() -> Result<()> {
    const BOM: &[u8] = b"\xef\xbb\xbf";
    let f = Fixture::new()?;
    let source = f.temp.path();
    let files = f.runtime.files();
    let json = serde_json::to_vec(&document())?;
    let original = [BOM, &json].concat();
    let vertices = triangle();
    write(source, MODEL, &original)?;
    write(source, BUFFER, &vertices)?;
    write(source, "unrelated.gd", "extends Node\n")?;
    let frozen = files.capture(source)?;
    write(source, MODEL, b"changed live model")?;
    write(source, BUFFER, b"changed live sidecar")?;
    let sandbox = tempfile::tempdir()?;
    let result = dependencies::stage(
        &files,
        &frozen,
        MODEL,
        sandbox.path(),
        &AtomicBool::new(false),
    )?;
    assert_eq!(result.path, MODEL);
    assert_eq!(result.sha256, frozen[MODEL]);
    assert_eq!(fs::read(files.blob(&frozen[MODEL])?)?, original);
    assert_eq!(fs::read(sandbox.path().join(MODEL))?, original);
    assert_eq!(fs::read(sandbox.path().join(BUFFER))?, vertices);
    assert_eq!(fs::read(source.join(MODEL))?, b"changed live model");
    assert_eq!(fs::read(source.join(BUFFER))?, b"changed live sidecar");
    assert!(!sandbox.path().join("unrelated.gd").exists());

    write(source, MODEL, [BOM, BOM, &json].concat())?;
    let invalid = files.capture(source)?;
    let refused = tempfile::tempdir()?;
    let error = dependencies::stage(
        &files,
        &invalid,
        MODEL,
        refused.path(),
        &AtomicBool::new(false),
    )
    .err()
    .expect("a second BOM must remain invalid");
    assert!(error.to_string().contains("PREVIEW_GLTF_MANIFEST_INVALID"));
    Ok(())
}

#[test]
fn gltf_static_preview_glb_json_uses_the_same_frozen_sidecar_gate() -> Result<()> {
    const GLB: &str = "models/scene/edge.GLB";
    let f = Fixture::new()?;
    let mut json = serde_json::to_vec(&document())?;
    json.resize((json.len() + 3) & !3, b' ');
    let mut glb = b"glTF".to_vec();
    glb.extend(2u32.to_le_bytes());
    glb.extend((20 + json.len() as u32).to_le_bytes());
    glb.extend((json.len() as u32).to_le_bytes());
    glb.extend(b"JSON");
    glb.extend(json);
    write(f.temp.path(), GLB, &glb)?;
    write(f.temp.path(), BUFFER, triangle())?;
    let frozen = f.runtime.files().capture(f.temp.path())?;
    let sandbox = tempfile::tempdir()?;
    let staged = dependencies::stage(
        &f.runtime.files(),
        &frozen,
        GLB,
        sandbox.path(),
        &AtomicBool::new(false),
    )?;
    assert_eq!(staged.sha256, frozen[GLB]);
    assert_eq!(fs::read(sandbox.path().join(GLB))?, glb);
    assert_eq!(fs::read(sandbox.path().join(BUFFER))?, triangle());
    Ok(())
}

#[test]
fn gltf_static_preview_fails_closed_for_missing_corrupt_or_untrusted_dependencies() -> Result<()> {
    for (mode, expected) in [
        ("live-only", "NOT_FROZEN"),
        ("damaged", "BLOB_CHANGED"),
        ("short", "TOO_SHORT"),
        ("network", "URI_UNSUPPORTED"),
        ("escape", "DEPENDENCY_PATH"),
        ("script-file", "TYPE_UNSUPPORTED"),
        ("extension", "EXTENSION_UNSUPPORTED"),
    ] {
        let f = Fixture::new()?;
        let mut doc = document();
        match mode {
            "network" => {
                doc["buffers"][0]["uri"] = json!("https://example.invalid/never-fetch.bin")
            }
            "escape" => doc["buffers"][0]["uri"] = json!("../../../outside.bin"),
            "script-file" => doc["buffers"][0]["uri"] = json!("../../unrelated.gd"),
            // Even undeclared extension payloads are inspected, not just extensionsUsed.
            "extension" => {
                doc["meshes"][0]["extensions"] = json!({"UNKNOWN_looks_like_geometry":{}})
            }
            _ => {}
        }
        let mut frozen = snapshot(&f, &doc)?;
        if mode == "live-only" {
            frozen.remove(BUFFER);
        }
        if mode == "damaged" {
            fs::write(f.runtime.files().blob(&frozen[BUFFER])?, vec![0; 36])?;
        }
        if mode == "short" {
            write(f.temp.path(), BUFFER, b"short")?;
            frozen = f.runtime.files().capture(f.temp.path())?;
        }
        let sandbox = tempfile::tempdir()?;
        let result = dependencies::stage(
            &f.runtime.files(),
            &frozen,
            MODEL,
            sandbox.path(),
            &AtomicBool::new(false),
        );
        let error = result.err().expect("unsupported input should fail");
        assert!(format!("{error:#}").contains(expected), "{mode}: {error:#}");
        assert!(f.temp.path().join(BUFFER).is_file());
    }
    Ok(())
}

fn queued(f: &Fixture, with_sidecar: bool) -> Result<(Run, object_scene_preview::Target)> {
    let _snapshot = snapshot(f, &document())?;
    let files: Vec<_> = [MODEL, BUFFER, "project.godot", "unrelated.gd"]
        .into_iter()
        .filter(|&path| with_sidecar || path != BUFFER)
        .collect();
    queue_version(f, MODEL, &files)
}

pub(super) fn queue_version(
    f: &Fixture,
    model: &str,
    paths: &[&str],
) -> Result<(Run, object_scene_preview::Target)> {
    queue_version_at(f, model, paths, "540p")
}

pub(super) fn queue_version_at(
    f: &Fixture,
    model: &str,
    paths: &[&str],
    resolution: &str,
) -> Result<(Run, object_scene_preview::Target)> {
    let mut registration = f.request("register-model");
    registration.files = paths
        .iter()
        .map(|&path| ObjectFile {
            path: path.into(),
            role: "resource".into(),
        })
        .collect();
    let object = object_registration::register(&f.runtime, &registration)?.object;
    let object =
        object_version_capture::capture(&f.runtime, &capture_request(&object, "capture-model"))?
            .object;
    let version = &object.versions[0];
    let manifest = crate::object_version_manifest::read_frozen_version(&object, version)?;
    let target = object_scene_preview::Target {
        project_id: object.project_id,
        object_id: object.id,
        version_id: version.version_id.clone(),
        path: model.into(),
        sha256: manifest
            .files
            .iter()
            .find(|f| f.path == model)
            .unwrap()
            .sha256
            .clone(),
    };
    let receipt = object_scene_preview::enqueue(
        &f.runtime,
        &json!({"projectId":target.project_id,
        "requestId":"render-static","target":target,"resolution":resolution}),
    )?;
    let latest = object_scene_preview::latest(&f.runtime, &target)?;
    assert_eq!(latest["projectConfig"], PROJECT_CONFIG);
    assert_eq!(latest["run"]["id"], receipt["runId"]);
    let run: Run = repository::get(
        &f.runtime.store().lock().unwrap(),
        "validationRun",
        receipt["runId"].as_str().unwrap(),
    )?;
    assert!(super::is_model_run(&run));
    assert_eq!(run.kind, "objectPreview");
    assert_eq!(run.flow.as_ref().unwrap().definition.steps.len(), 1);
    Ok((run, target))
}

#[test]
fn gltf_static_preview_missing_frozen_dependency_fails_before_starting_engine() -> Result<()> {
    let f = Fixture::new()?;
    let (mut run, target) = queued(&f, false)?;
    runner::execute(
        &f.runtime.files(),
        &f.temp.path().join("must-not-start.exe"),
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    assert_eq!(run.status, "failed");
    assert!(run
        .error
        .as_deref()
        .is_some_and(|error| error.contains("NOT_FROZEN")));
    assert!(run.engine_version.is_empty() && run.evidence.is_empty());
    assert!(f.temp.path().join(BUFFER).is_file());
    assert_eq!(
        object_scene_preview::latest(&f.runtime, &target)?["target"]["sha256"],
        target.sha256
    );
    Ok(())
}

#[test]
fn gltf_static_preview_cannot_open_an_interactive_scene() -> Result<()> {
    let f = Fixture::new()?;
    let (mut run, _) = queued(&f, true)?;
    run.status = "completed".into();
    f.runtime
        .store()
        .lock()
        .unwrap()
        .put("validationRun", &run.id, &run)?;
    let service = crate::validation::service::Service::start(
        f.runtime.store(),
        f.runtime.files(),
        Arc::new(|_| anyhow::bail!("must not resolve or start graphics for an interactive model")),
        Arc::new(|| {}),
    )?;
    let result = service.preview(
        "validation.preview.open",
        &json!({"projectId":run.project_id,"runId":run.id,"requestId":"no-live"}),
    );
    service.shutdown()?;
    assert!(result
        .unwrap_err()
        .to_string()
        .contains("PREVIEW_STATIC_MODEL_ONLY"));
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_durable_edges_and_integrity() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    let f = Fixture::new()?;
    let (mut run, target) = queued(&f, true)?;
    fs::remove_file(f.temp.path().join(MODEL))?;
    write(f.temp.path(), BUFFER, b"mutated after freeze")?;
    runner::execute(
        &f.runtime.files(),
        Path::new(&engine),
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    assert_eq!(run.status, "completed", "{:?}", run.error);
    assert_eq!(run.runner_version, RUNNER);
    assert_eq!(run.evidence[0].state["sourceSha256"], target.sha256);
    f.runtime
        .store()
        .lock()
        .unwrap()
        .put("validationRun", &run.id, &run)?;
    evidence::validate_capture(&f.runtime.files(), &run)?;
    let latest = object_scene_preview::latest(&f.runtime, &target)?;
    assert!(latest["integrityError"].is_null());
    let path = evidence::media_path(&f.runtime.files(), &run, &run.evidence[0].id)?;
    let frame = image::open(&path)?.to_rgb8();
    assert_eq!(frame.dimensions(), (960, 540));
    let background = frame.get_pixel(0, 0).0;
    let mut extrema = (frame.height(), 0);
    for (_, y, pixel) in frame.enumerate_pixels() {
        if pixel
            .0
            .into_iter()
            .zip(background)
            .map(|(a, b)| u16::from(a.abs_diff(b)))
            .sum::<u16>()
            > 12
        {
            extrema.0 = extrema.0.min(y);
            extrema.1 = extrema.1.max(y);
        }
    }
    assert!(
        (10..=120).contains(&extrema.0) && (420..530).contains(&extrema.1),
        "{extrema:?}"
    );
    fs::write(path, b"corrupt")?;
    assert!(object_scene_preview::latest(&f.runtime, &target)?["integrityError"].is_string());
    Ok(())
}
