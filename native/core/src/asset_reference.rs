use crate::{
    asset_task::{self, Annotation, Frame, Reference},
    files::{copy_with_digest, Files},
    store::Store,
};
use anyhow::{bail, Context, Result};
use image::ImageEncoder;
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{self, Read},
};

pub const MAX_IMAGE: usize = 4 * 1024 * 1024;
const INTEGRITY_ERROR: &str = "Reference image integrity check failed";
mod marks;

pub fn capture(
    store: &Store,
    files: &Files,
    task_id: &str,
    frame: Frame,
    bytes: &[u8],
) -> Result<Reference> {
    let mut state = asset_task::get(store, task_id)?;
    if state.session_id.as_deref() != Some(&frame.session_id) {
        bail!("Preview session changed");
    }
    if bytes.len() > MAX_IMAGE
        || frame.width == 0
        || frame.height == 0
        || frame.width > 1280
        || frame.height > 960
        || frame
            .view_matrix
            .iter()
            .chain(&frame.projection_matrix)
            .any(|v| !v.is_finite())
    {
        bail!("Invalid preview frame");
    }
    let decoded = decode(bytes)?;
    if decoded.width() != frame.width || decoded.height() != frame.height {
        bail!("Frame dimensions do not match pixels");
    }
    let mut unused = Vec::new();
    let mut used = 0;
    store.visit_entities("asset-reference", |_, reference: Reference| {
        if reference.task_id == task_id {
            if reference.used {
                used += 1;
            } else {
                unused.push((reference.id, reference.frame.captured_at));
            }
        }
    })?;
    unused.sort_by_key(|(_, captured_at)| *captured_at);
    for (id, _) in unused.iter().take(unused.len().saturating_sub(7)) {
        let location = files.observer_reference_location(task_id, id)?;
        let path = files.resolve_observer_reference(task_id, id, &location)?;
        if path.exists() {
            fs::remove_file(path)?;
        }
        store.remove("asset-reference", id)?;
    }
    if used >= 2 * asset_task::MAX_FEEDBACK + 4 {
        bail!("Task reference retention limit reached");
    }
    let id = uuid::Uuid::new_v4().to_string();
    let image_path = files.observer_reference_location(task_id, &id)?;
    let path = files.resolve_observer_reference(task_id, &id, &image_path)?;
    fs::create_dir_all(path.parent().context("Reference directory missing")?)?;
    fs::write(&path, bytes)?;
    let reference = Reference {
        id,
        task_id: task_id.into(),
        project_id: state.project_id.clone(),
        frame,
        pick: None,
        image_path,
        sha256: format!("{:x}", Sha256::digest(bytes)),
        used: false,
    };
    store.put("asset-reference", &reference.id, &reference)?;
    crate::framework_evidence::observation(store, task_id, &reference)?;
    state.last_frame = Some(reference.clone());
    asset_task::save(store, &state)?;
    Ok(reference)
}

pub fn get(store: &Store, task_id: &str, id: &str) -> Result<Reference> {
    asset_task::validate_id(id)?;
    let reference: Reference = store
        .get("asset-reference", id)?
        .context("Reference image expired; freeze a new frame")?;
    if reference.task_id != task_id {
        bail!("Reference belongs to another task");
    }
    Ok(reference)
}

fn open_reference(files: &Files, reference: &Reference) -> Result<io::Take<fs::File>> {
    let path = files.resolve_observer_reference(
        &reference.task_id,
        &reference.id,
        &reference.image_path,
    )?;
    Ok(fs::File::open(path)?.take((MAX_IMAGE + 1) as u64))
}

pub fn read(files: &Files, reference: &Reference) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    open_reference(files, reference)?.read_to_end(&mut bytes)?;
    if bytes.len() > MAX_IMAGE || format!("{:x}", Sha256::digest(&bytes)) != reference.sha256 {
        bail!("{INTEGRITY_ERROR}");
    }
    Ok(bytes)
}

pub(crate) fn verify(files: &Files, reference: &Reference) -> Result<()> {
    let mut source = open_reference(files, reference)?;
    let (bytes, hash) = copy_with_digest(&mut source, &mut io::sink(), None)?;
    if bytes > MAX_IMAGE as u64 || hash != reference.sha256 {
        bail!("{INTEGRITY_ERROR}");
    }
    Ok(())
}

pub fn same_scene(reference: &Frame, current: &Frame) -> Result<()> {
    if reference.session_id != current.session_id
        || reference.generation != current.generation
        || reference.scene_revision != current.scene_revision
    {
        bail!("Reference frame expired; refresh and select again");
    }
    Ok(())
}

pub fn set_pick(
    store: &Store,
    task_id: &str,
    id: &str,
    pick: crate::asset_task::Pick,
) -> Result<Reference> {
    let mut reference = get(store, task_id, id)?;
    if reference.used {
        bail!("Submitted reference is immutable; freeze another frame");
    }
    if pick.frame_id != reference.frame.id {
        bail!("Pick belongs to another frame");
    }
    reference.pick = Some(pick);
    store.put("asset-reference", id, &reference)?;
    Ok(reference)
}

pub fn validate_annotations(annotations: &[Annotation]) -> Result<()> {
    if annotations.len() > 64 || annotations.iter().map(|a| a.points.len()).sum::<usize>() > 4096 {
        bail!("Too many annotation points");
    }
    for mark in annotations {
        if !["box", "arrow", "brush"].contains(&mark.kind.as_str())
            || mark.points.len() < 2
            || (mark.kind != "brush" && mark.points.len() != 2)
            || mark
                .points
                .iter()
                .flatten()
                .any(|v| !v.is_finite() || !(0.0..=1.0).contains(v))
        {
            bail!("Annotations require normalized image coordinates");
        }
    }
    Ok(())
}

pub fn annotated(
    files: &Files,
    reference: &Reference,
    annotations: &[Annotation],
) -> Result<Vec<u8>> {
    validate_annotations(annotations)?;
    let bytes = read(files, reference)?;
    if annotations.is_empty() && reference.pick.is_none() {
        return Ok(bytes);
    }
    let mut image = decode(&bytes)?.to_rgba8();
    marks::paint(
        &mut image,
        (reference.frame.width, reference.frame.height),
        annotations,
        reference.pick.as_ref().map(|pick| pick.point),
    );
    let mut png = Vec::new();
    image::codecs::png::PngEncoder::new(&mut png).write_image(
        image.as_raw(),
        image.width(),
        image.height(),
        image::ExtendedColorType::Rgba8,
    )?;
    Ok(png)
}

fn decode(bytes: &[u8]) -> Result<image::DynamicImage> {
    let mut reader =
        image::ImageReader::with_format(std::io::Cursor::new(bytes), image::ImageFormat::Png);
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(1280);
    limits.max_image_height = Some(960);
    limits.max_alloc = Some(16 * 1024 * 1024);
    reader.limits(limits);
    Ok(reader.decode()?)
}

#[cfg(test)]
#[path = "asset_reference_verify_tests.rs"]
mod verify_tests;

#[cfg(test)]
#[path = "asset_reference_capture_tests.rs"]
mod capture_tests;
