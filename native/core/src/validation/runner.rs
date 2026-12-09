use super::{code, model::Run, repository, sandbox::Sandbox, visual};
use crate::files::Files;
use anyhow::Result;
use std::{
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
};

pub fn execute(
    files: &Files,
    engine: &Path,
    ffmpeg: Option<&Path>,
    run: &mut Run,
    cancelled: &AtomicBool,
    progress: impl Fn(&Run),
) {
    run.status = "running".into();
    run.phase = "preparing".into();
    progress(run);
    let result = (|| -> Result<()> {
        if super::blender_preview::engine(run) == "blender" {
            return super::blender_preview::execute(files, engine, run, cancelled, &progress);
        }
        if super::gltf_preview::is_model_run(run) {
            return super::gltf_preview::execute(files, engine, run, cancelled, &progress);
        }
        let sandbox = Sandbox::prepare(files, run)?;
        let version = sandbox.execute(engine, &["--version"], 15, cancelled)?;
        run.engine_version = godot_version(version)?;
        if run.kind == "code" {
            code::execute(engine, &sandbox, run, cancelled, &progress)
        } else {
            visual::execute(engine, ffmpeg, &sandbox, run, cancelled, &progress)
        }
    })();
    run.finished_at = Some(repository::now());
    match result {
        Ok(()) => {
            run.status = "completed".into();
            run.phase = "completed".into();
        }
        Err(error) => {
            run.status = if cancelled.load(Ordering::SeqCst) {
                "cancelled"
            } else {
                "failed"
            }
            .into();
            run.phase = run.status.clone();
            run.verdict = "needsReview".into();
            let message = error.to_string();
            // Only this typed failure contains a host-generated reason/reference.
            // Other errors can contain raw output and keep their previous contract.
            if let Some(process) = error.downcast_ref::<crate::process::ProcessLogError>() {
                run.log.push_str("\nValidation failed: ");
                run.log.push_str(&process.to_string());
                run.log.push('\n');
            }
            run.error = Some(message);
        }
    }
    progress(run);
}

pub(super) fn godot_version(output: crate::process::Output) -> Result<String> {
    let version = output.text.trim();
    let minor = version
        .split('.')
        .nth(1)
        .and_then(|s| s.parse::<u32>().ok());
    if output.code != 0 || !version.starts_with("4.") || minor.is_none_or(|n| n < 4) {
        anyhow::bail!("Validation requires a Godot 4.4 or newer 4.x editor (GUT 9.4.0)");
    }
    Ok(version.into())
}
