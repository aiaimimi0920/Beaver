//! Static model captures never start a game project or its scripts.
use super::{
    flow::Action,
    model::{Evidence, Run},
    repository,
    sandbox::engine_path,
};
use crate::{files::Files, process};
use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs,
    io::{Cursor, Read},
    path::Path,
    sync::atomic::AtomicBool,
    time::Duration,
};

mod dependencies;

pub(crate) const PROJECT_CONFIG: &str = "gltf-static-v1";
const RUNNER: &str = "beaver-gltf-static-v2";
const CAMERA: &str = "projected-bounds-v2";
const MAX_PNG_BYTES: u64 = 16 * 1024 * 1024;
const MAX_RECEIPT_BYTES: u64 = 16 * 1024;

pub(crate) fn is_model_path(path: &str) -> bool {
    Path::new(path)
        .extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("gltf") || ext.eq_ignore_ascii_case("glb"))
}

pub(super) fn is_model_run(run: &Run) -> bool {
    run.kind == "objectPreview"
        && run
            .flow
            .as_ref()
            .is_some_and(|flow| is_model_path(&flow.definition.entry))
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Receipt {
    status: String,
    source_sha256: Option<String>,
    mesh_count: Option<u64>,
    camera: Option<String>,
}

pub(super) fn execute(
    files: &Files,
    engine: &Path,
    run: &mut Run,
    cancelled: &AtomicBool,
    progress: &impl Fn(&Run),
) -> Result<()> {
    let definition = run
        .flow
        .as_ref()
        .context("PREVIEW_FLOW_MISSING")?
        .definition
        .clone();
    definition.validate()?;
    ensure!(
        definition.steps.len() == 1
            && definition.steps[0].id == "preview"
            && matches!(definition.steps[0].action, Action::Capture)
            && !definition.video,
        "PREVIEW_GLTF_FLOW_INVALID"
    );
    ensure!(
        run.snapshot_id == repository::digest(&run.snapshot)?,
        "PREVIEW_GLTF_SNAPSHOT_CHANGED"
    );
    let output = repository::run_dir(files, &run.id)?;
    fs::create_dir_all(&output)?;
    let temporary = tempfile::Builder::new()
        .prefix("model-preview-")
        .tempdir_in(&output)?;
    let project = temporary.path().join("project");
    let input = project.join("input");
    let user = temporary.path().join("user");
    fs::create_dir_all(&input)?;
    fs::create_dir(&user)?;
    let source = dependencies::stage(files, &run.snapshot, &definition.entry, &input, cancelled)?;
    let size = (definition.config.width, definition.config.height);
    fs::write(project.join("project.godot"), concat!(
        "config_version=5\n[application]\nconfig/name=\"Beaver Static Model Preview\"\n",
        "config/use_custom_user_dir=true\nconfig/custom_user_dir_name=\"BeaverStaticModelPreview\"\n",
        "[rendering]\nrenderer/rendering_method=\"gl_compatibility\"\n"
    ))?;
    fs::write(
        project.join("preview.gd"),
        include_str!("../../../../resources/preview/gltf_static.gd"),
    )?;
    fs::write(
        project.join("preview.json"),
        serde_json::to_vec(&json!({
            "source":format!("res://input/{}", source.path),"sourceSha256":source.sha256,
            "output":engine_path(&output),"width":size.0,"height":size.1
        }))?,
    )?;
    let environment: BTreeMap<_, _> = [
        "APPDATA",
        "LOCALAPPDATA",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "HOME",
        "USERPROFILE",
    ]
    .into_iter()
    .map(|key| (key.into(), engine_path(&user)))
    .collect();
    let version = process::run_cancellable_env(
        engine,
        &["--version"],
        Some(&project),
        Duration::from_secs(10),
        cancelled,
        &environment,
    )?;
    run.engine_version = super::runner::godot_version(version)?;
    run.runner_version = RUNNER.into();
    run.phase = "capturing".into();
    progress(run);
    let resolution = format!("{}x{}", size.0, size.1);
    let result = process::run_cancellable_env_logged(
        engine,
        &[
            "--path",
            ".",
            "--rendering-method",
            "gl_compatibility",
            "--audio-driver",
            "Dummy",
            "--resolution",
            &resolution,
            "--position",
            "-32000,-32000",
            "--max-fps",
            "30",
            "--quit-after",
            "150",
            "--script",
            "res://preview.gd",
        ],
        Some(&project),
        Duration::from_secs(40),
        cancelled,
        &environment,
        &output.join("model-render.log"),
    )?;
    let receipt_file = output.join("model-render.json");
    let mut bytes = vec![];
    fs::File::open(receipt_file)
        .context("PREVIEW_GLTF_CAPTURE_UNAVAILABLE: 图形设备未能生成预览；请查看 model-render.log")?
        .take(MAX_RECEIPT_BYTES + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() as u64 <= MAX_RECEIPT_BYTES,
        "PREVIEW_GLTF_RECEIPT_INVALID"
    );
    let receipt: Receipt = serde_json::from_slice(&bytes)?;
    if receipt.status != "complete" {
        bail!("{}: 未生成可显示的模型预览", receipt.status);
    }
    ensure!(
        result.code == 0
            && receipt.source_sha256.as_deref() == Some(source.sha256.as_str())
            && receipt.mesh_count.is_some_and(|count| count > 0)
            && receipt.camera.as_deref() == Some(CAMERA),
        "PREVIEW_GLTF_RECEIPT_INVALID"
    );
    super::sandbox::check_output(&result)?;
    let path = output.join("model-render.png");
    let sha256 = validate_frame(&path, size)?;
    run.evidence.push(Evidence {
        id: repository::id(),
        file: "model-render.png".into(),
        sha256,
        kind: "image".into(),
        point: "preview:capture".into(),
        start: 0.0,
        end: 0.0,
        references: vec![],
        state: json!({"renderer":PROJECT_CONFIG,"sourceSha256":source.sha256,
            "meshCount":receipt.mesh_count,"cameraSource":receipt.camera}),
    });
    run.completed_steps = definition.steps.len();
    Ok(())
}

fn validate_frame(path: &Path, size: (u32, u32)) -> Result<String> {
    let mut bytes = vec![];
    fs::File::open(path)?
        .take(MAX_PNG_BYTES + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() as u64 <= MAX_PNG_BYTES,
        "PREVIEW_GLTF_FRAME_SIZE_LIMIT"
    );
    let mut reader = image::ImageReader::with_format(Cursor::new(&bytes), image::ImageFormat::Png);
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(size.0);
    limits.max_image_height = Some(size.1);
    limits.max_alloc = Some(64 * 1024 * 1024);
    reader.limits(limits);
    let frame = reader.decode()?;
    ensure!(
        (frame.width(), frame.height()) == size,
        "PREVIEW_GLTF_FRAME_SIZE_MISMATCH"
    );
    Ok(format!("{:x}", Sha256::digest(&bytes)))
}

#[cfg(test)]
#[path = "gltf_preview/tests.rs"]
mod tests;

#[cfg(test)]
#[path = "gltf_preview/framing_tests.rs"]
mod framing_tests;
