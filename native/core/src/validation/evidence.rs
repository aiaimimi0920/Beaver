use super::{
    flow::{Action, Definition},
    model::{Evidence, Run},
    repository,
};
use crate::{
    assets::{read_verified_asset, AssetResponse},
    files::{file_hash, safe_path, Files},
};
use anyhow::{ensure, Context, Result};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::Read,
    path::PathBuf,
};

pub(super) mod png_receipt;

fn registered_media<'a>(
    files: &Files,
    run: &'a Run,
    evidence_id: &str,
) -> Result<(PathBuf, &'a str)> {
    let evidence = run
        .evidence
        .iter()
        .find(|e| e.id == evidence_id)
        .context("Evidence not registered")?;
    let path = safe_path(&repository::run_dir(files, &run.id)?, &evidence.file)?;
    Ok((path, &evidence.sha256))
}

pub fn media_path(files: &Files, run: &Run, evidence_id: &str) -> Result<PathBuf> {
    let (path, expected) = registered_media(files, run, evidence_id)?;
    ensure!(
        file_hash(&path)?.as_deref() == Some(expected),
        "Evidence is missing or changed"
    );
    Ok(path)
}

pub fn read_media(
    files: &Files,
    run: &Run,
    evidence_id: &str,
    range: Option<&str>,
    head: bool,
) -> Result<AssetResponse> {
    let (path, expected) = registered_media(files, run, evidence_id)?;
    read_verified_asset(&path, expected, range, head)
}

pub fn validate(files: &Files, run: &Run) -> Result<()> {
    visual_capture(files, run)?.verify_all()
}

pub fn validate_capture(files: &Files, run: &Run) -> Result<()> {
    capture(files, run)?.verify_all()
}

pub(super) fn visual_capture<'a>(files: &Files, run: &'a Run) -> Result<Capture<'a>> {
    ensure!(
        run.kind == "visual",
        "Only visual validation runs can be confirmed"
    );
    capture(files, run)
}

/// Frozen identity, timeline and capture coverage. File verification is separate
/// so comparison can authenticate each frame while reading its pixels.
pub(super) struct Capture<'a> {
    directory: PathBuf,
    definition: &'a Definition,
    items: &'a [Evidence],
    points: BTreeMap<(&'a str, &'a str), &'a Evidence>,
}

fn capture<'a>(files: &Files, run: &'a Run) -> Result<Capture<'a>> {
    ensure!(
        ["visual", "objectPreview"].contains(&run.kind.as_str())
            && run.status == "completed"
            && run.error.is_none()
            && !run.evidence.is_empty(),
        "Only a complete visual run with valid evidence can be confirmed"
    );
    let flow = run.flow.as_ref().context("Missing flow")?;
    ensure!(
        run.snapshot_id == repository::digest(&run.snapshot)? && flow.project_id == run.project_id,
        "Evidence candidate or flow ownership changed"
    );
    flow.definition.validate()?;
    ensure!(
        run.completed_steps == flow.definition.steps.len(),
        "Flow has incomplete steps"
    );
    let directory = repository::run_dir(files, &run.id)?;
    let mut ids = BTreeSet::new();
    let mut points = BTreeMap::new();
    for evidence in &run.evidence {
        ensure!(
            ids.insert(&evidence.id)
                && points
                    .insert((evidence.kind.as_str(), evidence.point.as_str()), evidence)
                    .is_none(),
            "Duplicate evidence identifier or point"
        );
        ensure!(
            evidence.start.is_finite()
                && evidence.end.is_finite()
                && evidence.start >= 0.0
                && evidence.end >= evidence.start,
            "Invalid evidence timeline"
        );
    }
    for step in &flow.definition.steps {
        let suffix = if matches!(step.action, Action::Capture) {
            "capture"
        } else if flow.definition.video {
            "keyframe"
        } else {
            continue;
        };
        let point = format!("{}:{suffix}", step.id);
        ensure!(
            points.contains_key(&("image", point.as_str())),
            "Required capture point missing: {}",
            step.id
        );
    }
    ensure!(
        !flow.definition.video
            || run
                .evidence
                .iter()
                .filter(|e| e.kind == "video" && e.point == "recording")
                .count()
                == 1,
        "Required video missing"
    );
    Ok(Capture {
        directory,
        definition: &flow.definition,
        items: &run.evidence,
        points,
    })
}

impl<'a> Capture<'a> {
    pub(super) fn items(&self) -> &'a [Evidence] {
        self.items
    }

    pub(super) fn matching(&self, evidence: &Evidence) -> Option<&'a Evidence> {
        self.points
            .get(&(evidence.kind.as_str(), evidence.point.as_str()))
            .copied()
    }

    fn size(&self) -> (u32, u32) {
        (self.definition.config.width, self.definition.config.height)
    }

    pub(super) fn rgba(
        &self,
        evidence: &Evidence,
        retained_bytes: u64,
    ) -> Result<image::RgbaImage> {
        ensure!(
            evidence.kind == "image",
            "Only PNG evidence has comparison pixels"
        );
        png_receipt::rgba(
            &safe_path(&self.directory, &evidence.file)?,
            &evidence.sha256,
            self.size(),
            &evidence.point,
            retained_bytes,
        )
    }

    pub(super) fn verify(&self, evidence: &Evidence) -> Result<()> {
        let path = safe_path(&self.directory, &evidence.file)?;
        if evidence.kind == "image" {
            return png_receipt::verify(&path, &evidence.sha256, self.size(), &evidence.point);
        }
        ensure!(
            file_hash(&path)?.as_ref() == Some(&evidence.sha256),
            "Evidence is missing or has changed: {}",
            evidence.point
        );
        ensure!(evidence.kind == "video", "Unknown evidence media type");
        let mut file = std::fs::File::open(path)?;
        let mut header = [0u8; 4];
        file.read_exact(&mut header)?;
        ensure!(
            header == [0x1a, 0x45, 0xdf, 0xa3]
                && file.metadata()?.len() >= 1000
                && evidence.end > 0.0,
            "Video is empty or invalid"
        );
        let events = evidence.state["events"]
            .as_array()
            .context("Video events missing")?;
        ensure!(
            events.len() == self.definition.steps.len(),
            "Video timeline incomplete"
        );
        for (event, step) in events.iter().zip(&self.definition.steps) {
            ensure!(
                event["step"] == step.id,
                "Video events do not match the recorded flow"
            );
        }
        Ok(())
    }

    fn verify_all(&self) -> Result<()> {
        for evidence in self.items {
            self.verify(evidence)?;
        }
        Ok(())
    }
}
