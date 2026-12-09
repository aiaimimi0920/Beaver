use super::{
    flow::{Action, Reference},
    model::{Evidence, Run},
    repository,
    sandbox::{check_output, engine_path, reports_engine_error, Sandbox},
};
use crate::{files::file_hash, process::Output};
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use std::{collections::HashSet, fs, path::Path, sync::atomic::AtomicBool, thread, time::Duration};

mod initial_saves;
mod record;

#[cfg(test)]
mod startup_locale_tests;

pub fn execute(
    engine: &Path,
    ffmpeg: Option<&Path>,
    sandbox: &Sandbox,
    run: &mut Run,
    cancelled: &AtomicBool,
    progress: &impl Fn(&Run),
) -> Result<()> {
    let flow = run.flow.as_ref().context("Visual run has no flow")?.clone();
    flow.definition.validate()?;
    if flow.definition.video && ffmpeg.is_none() {
        bail!("Video requires FFmpeg; configure its executable in Tests & Visuals settings");
    }
    let runtime = sandbox.project.join("beaver_validation_runtime");
    if runtime.exists() {
        bail!("Reserved validation runtime path already exists in project");
    }
    fs::create_dir(&runtime)?;
    fs::write(
        runtime.join("driver.gd"),
        include_str!("../../../../resources/validation/driver.gd"),
    )?;
    fs::write(
        runtime.join("capture.gd"),
        include_str!("../../../../resources/validation/capture.gd"),
    )?;
    let mut spec = serde_json::to_value(&flow.definition)?;
    spec["output"] = json!(engine_path(&sandbox.output));
    fs::write(runtime.join("run.json"), serde_json::to_vec_pretty(&spec)?)?;
    let mut overrides = fs::read_to_string(sandbox.project.join("override.cfg"))?;
    overrides.push_str(
        "\n[autoload]\nBeaverValidation=\"*res://beaver_validation_runtime/driver.gd\"\n",
    );
    if !flow.definition.entry.is_empty() {
        let entry = super::flow::relative(&flow.definition.entry)?;
        overrides.push_str(&format!(
            "\n[application]\nrun/main_scene={}\n",
            serde_json::to_string(&format!("res://{entry}"))?
        ));
    }
    fs::write(sandbox.project.join("override.cfg"), overrides)?;
    run.phase = "importing".into();
    progress(run);
    run.log = sandbox.import(engine, cancelled)?;
    // Only the visual process, not the importer, may stage startup saves.
    initial_saves::stage(&sandbox.project, &flow.definition.config.saves)?;
    let fixed_fps = flow.definition.config.fps;
    let fps = fixed_fps.to_string();
    let resolution = format!(
        "{}x{}",
        flow.definition.config.width, flow.definition.config.height
    );
    let movie = engine_path(&sandbox.output.join("recording.avi"));
    let mut args = vec![
        "--path",
        ".",
        "--rendering-method",
        "gl_compatibility",
        "--audio-driver",
        "Dummy",
        "--resolution",
        &resolution,
        "--fixed-fps",
        &fps,
        "--disable-vsync",
    ];
    if run.kind == "visual" {
        // Bind the receipt to the locale decision actually used for this
        // frozen run, not an identity stored before it reached the renderer.
        let locale = &flow.definition.config.locale;
        run.runner_version = super::flow::visual_runner_version(locale).into();
        if let Some(locale) = super::flow::startup_locale(locale) {
            args.extend(["--language", locale]);
        }
    }
    if flow.definition.video {
        args.extend(["--write-movie", &movie]);
    }
    run.phase = "capturing".into();
    progress(run);
    let result = thread::scope(|scope| {
        let process = scope.spawn(|| sandbox.execute(engine, &args, 900, cancelled));
        let mut progress_reader = record::ProgressReader::default();
        while !process.is_finished() {
            thread::sleep(Duration::from_millis(300));
            // record.json is replaced atomically. A transient sharing violation on Windows
            // is retried here; final collection below reports persistent capture errors.
            if progress_reader.collect(&sandbox.output, run).is_ok() {
                progress(run);
            }
        }
        process
            .join()
            .map_err(|_| anyhow::anyhow!("Visual process worker failed"))?
    });
    let output = result?;
    fs::write(sandbox.output.join("visual.log"), &output.text)?;
    run.log.push_str(&output.text);
    let record = record::finish(&sandbox.output, run)?;
    check_render_exit(&output, record.as_ref(), flow.definition.steps.len())?;
    let record = record.context("Final visual capture record missing")?;
    if record["complete"] != true
        || record["completedSteps"].as_u64() != Some(flow.definition.steps.len() as u64)
    {
        bail!("Visual flow incomplete: {}", record["error"]);
    }
    for step in &flow.definition.steps {
        if matches!(step.action, Action::Capture)
            && !run
                .evidence
                .iter()
                .any(|e| e.point == format!("{}:capture", step.id))
        {
            bail!("Required capture point missing: {}", step.id);
        }
    }
    if flow.definition.video {
        encode(
            ffmpeg.context("FFmpeg missing")?,
            sandbox,
            run,
            &record,
            Some(fixed_fps),
            cancelled,
            progress,
        )?;
    }
    Ok(())
}

/// A controlled Godot exit already failed. Prefer its validated terminal
/// replay reason over a startup banner, never over an actual engine error.
fn check_render_exit(output: &Output, record: Option<&Value>, expected_steps: usize) -> Result<()> {
    let Err(engine_error) = check_output(output) else {
        return Ok(());
    };
    if output.code == 2 && !reports_engine_error(&output.text) {
        if let Some(reason) = terminal_failure_reason(record, expected_steps) {
            bail!("Visual flow incomplete: {reason}");
        }
    }
    Err(engine_error)
}

fn terminal_failure_reason(record: Option<&Value>, expected_steps: usize) -> Option<String> {
    let record = record?;
    // Only finish() writes duration; intermediate progress is not terminal.
    if record["complete"].as_bool() != Some(false)
        || !record["duration"]
            .as_f64()
            .is_some_and(|seconds| seconds.is_finite() && seconds >= 0.0)
        || !record["completedSteps"]
            .as_u64()
            .is_some_and(|completed| completed <= expected_steps as u64)
    {
        return None;
    }
    let bounded: String = record["error"]
        .as_str()?
        .chars()
        .take(480)
        .map(|ch| if ch.is_whitespace() { ' ' } else { ch })
        .filter(|ch| !ch.is_control())
        .collect();
    let bounded = bounded.trim();
    (!bounded.is_empty()).then(|| bounded.to_owned())
}

pub fn collect(sandbox: &Sandbox, run: &mut Run) -> Result<()> {
    record::collect(&sandbox.output, run)
}

fn encode(
    ffmpeg: &Path,
    sandbox: &Sandbox,
    run: &mut Run,
    record: &Value,
    fixed_godot_fps: Option<u32>,
    cancelled: &AtomicBool,
    progress: &impl Fn(&Run),
) -> Result<()> {
    run.phase = "encoding".into();
    progress(run);
    let source = engine_path(&sandbox.output.join("recording.avi"));
    let target = engine_path(&sandbox.output.join("recording.webm"));
    let (filter, observed_fps) =
        super::video_presentation::filter(ffmpeg, sandbox, record, cancelled)?;
    let output = sandbox.execute(
        ffmpeg,
        &[
            "-nostdin",
            "-xerror",
            "-y",
            "-i",
            &source,
            "-vf",
            &filter,
            "-c:v",
            "libvpx-vp9",
            "-deadline",
            "realtime",
            "-cpu-used",
            "8",
            "-crf",
            "32",
            "-b:v",
            "0",
            "-c:a",
            "libopus",
            "-progress",
            "pipe:1",
            &target,
        ],
        900,
        cancelled,
    )?;
    fs::write(sandbox.output.join("encoding.log"), &output.text)?;
    if output.code != 0
        || !output.text.contains("progress=end")
        || fs::metadata(&target)?.len() < 1000
    {
        bail!("Video encoding did not complete");
    }
    let duration = record["duration"]
        .as_f64()
        .context("Video duration missing")?;
    let encoded = output
        .text
        .lines()
        .filter_map(|line| line.strip_prefix("out_time_us=")?.parse::<f64>().ok())
        .last()
        .unwrap_or(0.0)
        / 1_000_000.0;
    let definition = &run.flow.as_ref().context("Missing flow")?.definition;
    // Only this runner's fixed-rate Godot recording is eligible for the
    // picture-count check, and only when the decoded cadence agrees.
    let picture_fps =
        fixed_godot_fps.filter(|fps| *fps == definition.config.fps && Some(*fps) == observed_fps);
    if !recording_timeline_matches(
        duration,
        encoded,
        definition.config.fps,
        picture_fps,
        &output.text,
    ) {
        bail!("Encoded video is truncated or its timeline is inconsistent");
    }
    let references = video_references(
        &definition.references,
        run.evidence.iter().flat_map(|frame| &frame.references),
    );
    run.evidence.push(Evidence {
        id: repository::id(),
        file: "recording.webm".into(),
        sha256: file_hash(Path::new(&target))?.context("Video missing")?,
        kind: "video".into(),
        point: "recording".into(),
        start: 0.0,
        end: duration,
        references,
        state: json!({"events":record["events"],"duration":duration}),
    });
    // The encoded, verified recording is durable; the intermediate can be very large.
    fs::remove_file(sandbox.output.join("recording.avi"))?;
    Ok(())
}

fn recording_timeline_matches(
    duration: f64,
    encoded: f64,
    fps: u32,
    picture_fps: Option<u32>,
    progress: &str,
) -> bool {
    if duration <= 0.0 {
        return false;
    }
    let final_progress = final_video_progress(progress);
    if let Some(clock) = picture_fps.filter(|clock| *clock > 0 && *clock == fps) {
        // Audio can determine the muxer's end time after the picture ends.
        // Check picture coverage with the existing one-second tolerance.
        let Some([Some(frames), ..]) = final_progress else {
            return false;
        };
        if frames == 0 || duration - frames as f64 / f64::from(clock) > 1.0 {
            return false;
        }
    }
    if (encoded - duration).abs() <= 1.0 {
        return true;
    }
    // The replay clock counts engine process frames; Movie Maker also writes
    // its two boundary frames. At 1 fps those alone exceed the legacy second.
    // Allow only the observed fixed-rate, unmodified complete output, not an
    // audio timeline that merely reaches the expected end after a missing frame.
    if fps != 1 || !duration.is_finite() || duration.fract() != 0.0 {
        return false;
    }
    let Some(expected_frames) = (duration as u64).checked_add(2) else {
        return false;
    };
    let Some(expected_time) = expected_frames.checked_mul(1_000_000) else {
        return false;
    };
    encoded == expected_frames as f64
        && final_progress == Some([Some(expected_frames), Some(expected_time), Some(0), Some(0)])
}

fn final_video_progress(progress: &str) -> Option<[Option<u64>; 4]> {
    let mut lines = progress
        .lines()
        .rev()
        .map(str::trim)
        .skip_while(|line| !line.starts_with("progress="));
    if lines.next()? != "progress=end" {
        return None;
    }
    let mut values = [None; 4];
    for line in lines.take_while(|line| !line.starts_with("progress=")) {
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let slot = match key {
            // The console status line is not one of the structured fields.
            "frame" if value.contains(" fps=") => continue,
            "frame" => 0,
            "out_time_us" => 1,
            "dup_frames" => 2,
            "drop_frames" => 3,
            _ => continue,
        };
        if values[slot].replace(value.trim().parse().ok()?).is_some() {
            return None;
        }
    }
    Some(values)
}

fn video_references<'a>(
    declared: &'a [Reference],
    captured: impl IntoIterator<Item = &'a Reference>,
) -> Vec<Reference> {
    // Keep authored declaration order and duplicates. The index is local and
    // only decides whether a captured reference is new, not its output order.
    let mut references = declared.to_vec();
    let mut seen: HashSet<&Reference> = declared.iter().collect();
    for reference in captured {
        if seen.insert(reference) {
            references.push(reference.clone());
        }
    }
    references
}

#[cfg(test)]
#[path = "visual/encode_tests.rs"]
mod encode_tests;

#[cfg(test)]
#[path = "visual/exit_tests.rs"]
mod exit_tests;

#[cfg(test)]
#[path = "visual/reference_tests.rs"]
mod reference_tests;
