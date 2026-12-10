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
const MAX_CAPTURE_WIDTH: u32 = 1280;
const MAX_CAPTURE_HEIGHT: u32 = 960;
const MAX_DECODE_BYTES: usize = 16 * 1024 * 1024;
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
        || frame.width > MAX_CAPTURE_WIDTH
        || frame.height > MAX_CAPTURE_HEIGHT
        || frame
            .view_matrix
            .iter()
            .chain(&frame.projection_matrix)
            .any(|v| !v.is_finite())
    {
        bail!("Invalid preview frame");
    }
    verify_capture_pixels(bytes, (frame.width, frame.height))?;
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

fn verify_capture_pixels(bytes: &[u8], size: (u32, u32)) -> Result<()> {
    if !plain_capture_pixels(bytes, size).unwrap_or(false) {
        // Keep the previous decoder, error and dimensional checks for formats
        // outside the observer profile or when streaming verification fails.
        let decoded = decode(bytes)?;
        anyhow::ensure!(
            (decoded.width(), decoded.height()) == size,
            "Frame dimensions do not match pixels"
        );
    }
    Ok(())
}

fn plain_capture_pixels(bytes: &[u8], size: (u32, u32)) -> Result<bool, png::DecodingError> {
    use png::{BitDepth, ColorType, DecodingError, Transformations};
    // The bundled Blender observer writes IDAT immediately after IHDR.
    // This fixed-offset test selects the fast path; the codec verifies it.
    if bytes.get(37..41) != Some(b"IDAT") {
        return Ok(false);
    }
    let mut decoder = png::Decoder::new_with_limits(
        std::io::Cursor::new(bytes),
        png::Limits {
            bytes: MAX_DECODE_BYTES,
        },
    );
    decoder.set_ignore_text_chunk(false);
    let header = decoder.read_header_info()?;
    if header.interlaced
        || header.bit_depth != BitDepth::Eight
        || !matches!(header.color_type, ColorType::Rgb | ColorType::Rgba)
        || (header.width, header.height) != size
        || size.0 > MAX_CAPTURE_WIDTH
        || size.1 > MAX_CAPTURE_HEIGHT
    {
        return Ok(false);
    }
    decoder.set_transformations(Transformations::EXPAND);
    let mut reader = decoder.read_info()?;
    if reader.info().animation_control.is_some()
        || reader
            .output_buffer_size()
            .is_none_or(|length| length > MAX_DECODE_BYTES)
    {
        return Ok(false);
    }
    let length = reader
        .output_line_size(size.0)
        .ok_or(DecodingError::LimitsExceeded)?;
    let mut row = vec![0; length];
    let mut rows = 0;
    // The final None flushes remaining image data and validates its CRC,
    // like the full decoder's next_frame, without inspecting more chunks.
    while reader.read_row(&mut row)?.is_some() {
        rows += 1;
    }
    Ok(rows == size.1)
}

fn decode(bytes: &[u8]) -> Result<image::DynamicImage> {
    let mut reader =
        image::ImageReader::with_format(std::io::Cursor::new(bytes), image::ImageFormat::Png);
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(MAX_CAPTURE_WIDTH);
    limits.max_image_height = Some(MAX_CAPTURE_HEIGHT);
    limits.max_alloc = Some(MAX_DECODE_BYTES as u64);
    reader.limits(limits);
    Ok(reader.decode()?)
}

#[cfg(test)]
#[path = "asset_reference_verify_tests.rs"]
mod verify_tests;

#[cfg(test)]
#[path = "asset_reference_capture_tests.rs"]
mod capture_tests;
