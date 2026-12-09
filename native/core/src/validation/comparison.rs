use super::{
    evidence::{self, Capture},
    model::{Baseline, Evidence, Run},
    repository,
};
use crate::{files::Files, store::Store};
use anyhow::{anyhow, bail, ensure, Context, Result};
use image::RgbaImage;
use serde_json::{json, Value};
use std::path::Path;

pub use super::confirmation::confirm;
pub use super::evidence::validate as validate_evidence;

const TILE_EDGE: u32 = 16;
const MIN_TILE_MASKS: usize = 4;

pub fn compare(files: &Files, store: &Store, run: &mut Run) -> Result<()> {
    let baseline = baseline_run(store, run)?;
    compare_with(files, run, baseline.as_ref())
}

pub fn baseline_run(store: &Store, run: &Run) -> Result<Option<(Baseline, Run)>> {
    run.baseline_id
        .as_ref()
        .map(|id| {
            let baseline: Baseline = repository::get(store, "validationBaseline", id)?;
            let previous = repository::get(store, "validationRun", &baseline.run_id)?;
            Ok((baseline, previous))
        })
        .transpose()
}

/// Image decoding and comparison run without holding the database lock.
pub fn compare_with(
    files: &Files,
    run: &mut Run,
    baseline: Option<&(Baseline, Run)>,
) -> Result<()> {
    let current_capture = evidence::visual_capture(files, run)?;
    let Some((baseline, previous)) = baseline else {
        verify_current(&current_capture)?;
        run.verdict = "missingBaseline".into();
        return Ok(());
    };
    let flow = run.flow.as_ref().context("Missing flow")?;
    let compatible = (|| -> Result<bool> {
        super::judgment::baseline_valid(baseline, previous)?;
        Ok(baseline.project_id == run.project_id
            && baseline.flow_id == flow.id
            && baseline.signature == flow.definition.signature()?
            && previous.engine_version == run.engine_version
            && previous.runner_version == run.runner_version)
    })();
    match compatible {
        Ok(true) => {}
        Ok(false) => {
            verify_current(&current_capture)?;
            run.verdict = "stale".into();
            return Ok(());
        }
        Err(error) => {
            verify_current(&current_capture)?;
            return Err(error);
        }
    }
    let previous_capture = match evidence::visual_capture(files, previous) {
        Ok(capture) => capture,
        Err(error) => {
            verify_current(&current_capture)?;
            return Err(error);
        }
    };
    let config = &flow.definition.config;
    let (green, findings) = compare_artifacts(
        &current_capture,
        &previous_capture,
        &config.masks,
        config.threshold,
    )?;
    run.verdict = if green { "autoPassed" } else { "needsReview" }.into();
    run.judgments.push(
        json!({"id":repository::id(),"at":repository::now(),"source":"automatic",
        "method":super::judgment::METHOD,"baselineId":baseline.id,
        "runId":run.id,"snapshotId":run.snapshot_id,"baselineSnapshotId":previous.snapshot_id,
        "evidenceDigest":repository::digest(&run.evidence)?,"baselineEvidenceDigest":repository::digest(&previous.evidence)?,
        "threshold":config.threshold,"verdict":run.verdict,"findings":findings}),
    );
    Ok(())
}

/// A v1 receipt remains historical evidence, not permission for a new package.
/// Recompare the exact frozen pair without creating or rewriting stored records.
pub(super) fn recheck_legacy_export(
    files: &Files,
    run: &Run,
    baseline: &(Baseline, Run),
) -> Result<()> {
    let mut checked = run.clone();
    compare_with(files, &mut checked, Some(baseline))?;
    ensure!(
        checked.verdict == "autoPassed"
            && checked
                .judgments
                .last()
                .is_some_and(|j| j["method"] == super::judgment::METHOD),
        "透明度复核未通过。请重新运行发布诊断，或到测试与视觉中复核该候选的画面。"
    );
    Ok(())
}

fn verify_current(capture: &Capture<'_>) -> Result<()> {
    for item in capture.items() {
        artifact(capture.verify(item), "当前画面证据", item)?;
    }
    Ok(())
}

fn artifact<T>(result: Result<T>, side: &str, item: &Evidence) -> Result<T> {
    result.map_err(|error| anyhow!("{side}「{}」：{error:#}", item.point))
}

fn compare_artifacts(
    current_capture: &Capture<'_>,
    previous_capture: &Capture<'_>,
    masks: &[[u32; 4]],
    threshold: f64,
) -> Result<(bool, Vec<Value>)> {
    let mut findings = vec![];
    let mut green = current_capture.items().len() == previous_capture.items().len();
    for current in current_capture.items() {
        let Some(old) = previous_capture.matching(current) else {
            artifact(current_capture.verify(current), "当前画面证据", current)?;
            green = false;
            findings.push(json!({"point":current.point,"reason":"No matching baseline point"}));
            continue;
        };
        let (score, worst_tile) = if current.kind == "image" {
            // Only keep the current pair. The second decoder must account for
            // the first frame's RGBA buffer in its allocation budget.
            let a = artifact(current_capture.rgba(current, 0), "当前画面证据", current)?;
            let b = artifact(
                previous_capture.rgba(old, a.as_raw().len() as u64),
                "基准画面证据",
                old,
            )?;
            // A recorded digest is only a fast-path hint. Both independently
            // verified PNGs above must still have exactly the same pixels.
            if current.sha256 == old.sha256
                && a.dimensions() == b.dimensions()
                && a.as_raw() == b.as_raw()
                && definitely_unmasked(a.dimensions(), masks)
            {
                (1.0, 1.0)
            } else {
                verified_similarity_pixels(&a, &b, masks)?
            }
        } else {
            artifact(current_capture.verify(current), "当前画面证据", current)?;
            artifact(previous_capture.verify(old), "基准画面证据", old)?;
            let current_events = event_steps(&current.state);
            let old_events = event_steps(&old.state);
            let valid = !current_events.is_empty()
                && current_events == old_events
                && (current.end - old.end).abs() <= old.end * 0.2 + 1.0;
            (if valid { 1.0 } else { 0.0 }, if valid { 1.0 } else { 0.0 })
        };
        let passed = score >= threshold
            && worst_tile >= threshold
            && (current.kind != "image" || current.state["scene"] == old.state["scene"]);
        green &= passed;
        findings.push(
            json!({"point":current.point,"start":current.start,"end":current.end,
            "score":score,"worstTile":worst_tile,"passed":passed}),
        );
    }
    for old in previous_capture.items() {
        if current_capture.matching(old).is_none() {
            artifact(previous_capture.verify(old), "基准画面证据", old)?;
        }
    }
    Ok((green, findings))
}

fn event_steps(value: &Value) -> Vec<&Value> {
    value["events"]
        .as_array()
        .map(|a| a.iter().map(|event| &event["step"]).collect())
        .unwrap_or_default()
}

pub fn similarity(a: &Path, b: &Path, masks: &[[u32; 4]]) -> Result<(f64, f64)> {
    let a = image::ImageReader::open(a)?.decode()?.into_rgba8();
    let b = image::ImageReader::open(b)?.decode()?.into_rgba8();
    similarity_pixels(&a, &b, masks)
}

fn similarity_pixels(a: &RgbaImage, b: &RgbaImage, masks: &[[u32; 4]]) -> Result<(f64, f64)> {
    score_tiles(a, b, |_, _, _, _| {
        move |px, py| {
            masks
                .iter()
                .any(|[mx, my, w, h]| px >= *mx && px < mx + w && py >= *my && py < my + h)
        }
    })
}

fn definitely_unmasked(dimensions: (u32, u32), masks: &[[u32; 4]]) -> bool {
    let (width, height) = dimensions;
    let Some(pixels) = u64::from(width).checked_mul(u64::from(height)) else {
        return false;
    };
    // Counting overlapping masks separately overestimates coverage. Only a
    // lower total proves a visible pixel; otherwise keep the original scorer.
    masks
        .iter()
        .try_fold(0_u64, |covered, &[x, y, w, h]| {
            if x.checked_add(w)? > width || y.checked_add(h)? > height {
                return None;
            }
            covered.checked_add(u64::from(w).checked_mul(u64::from(h))?)
        })
        .is_some_and(|covered| covered < pixels)
}

fn verified_similarity_pixels(
    a: &RgbaImage,
    b: &RgbaImage,
    masks: &[[u32; 4]],
) -> Result<(f64, f64)> {
    if masks.len() < MIN_TILE_MASKS {
        return similarity_pixels(a, b, masks);
    }
    // The capture already validated this flow's masks and exact dimensions.
    // A tile needs only 32 bytes of scratch data even for many rectangles.
    score_tiles(a, b, |x, y, right, bottom| {
        let rows = tile_rows(masks, x, y, right, bottom);
        move |px, py| rows[(py - y) as usize] & (1u16 << (px - x)) != 0
    })
}

fn tile_rows(
    masks: &[[u32; 4]],
    left: u32,
    top: u32,
    right: u32,
    bottom: u32,
) -> [u16; TILE_EDGE as usize] {
    let mut rows = [0u16; TILE_EDGE as usize];
    for &[mx, my, width, height] in masks {
        let x0 = left.max(mx);
        let x1 = right.min(mx.saturating_add(width));
        let y0 = top.max(my);
        let y1 = bottom.min(my.saturating_add(height));
        if x0 >= x1 || y0 >= y1 {
            continue;
        }
        // Use u32 for the exclusive right edge, which can be exactly 16.
        let bits = (((1u32 << (x1 - left)) - 1) ^ ((1u32 << (x0 - left)) - 1)) as u16;
        for row in &mut rows[(y0 - top) as usize..(y1 - top) as usize] {
            *row |= bits;
        }
    }
    rows
}

fn pixel_delta(a: [u8; 4], b: [u8; 4]) -> f64 {
    // Different captures usually still contain large identical regions.
    if a == b {
        return 0.0;
    }
    if a[3] == 255 && b[3] == 255 {
        // Same per-channel division and accumulation as the original RGB score.
        return a[..3]
            .iter()
            .zip(b[..3].iter())
            .map(|(a, b)| f64::from(a.abs_diff(*b)) / (255.0 * 3.0))
            .sum();
    }
    if a[3] == 0 && b[3] == 0 {
        return 0.0;
    }
    // PNG uses unassociated alpha. Compare coverage and the visible result
    // over black and white, rather than the RGB hidden behind zero alpha.
    let (a_alpha, b_alpha) = (i32::from(a[3]), i32::from(b[3]));
    let (mut dark, mut light) = (0, 0);
    for channel in 0..3 {
        let delta = i32::from(a[channel]) * a_alpha - i32::from(b[channel]) * b_alpha;
        dark += delta.abs();
        light += (delta - (a_alpha - b_alpha) * 255).abs();
    }
    (f64::from(a_alpha.abs_diff(b_alpha)) / 255.0)
        .max(f64::from(dark.max(light)) / (255.0 * 255.0 * 3.0))
}

fn score_tiles<Mask: Fn(u32, u32) -> bool>(
    a: &RgbaImage,
    b: &RgbaImage,
    mask_for_tile: impl Fn(u32, u32, u32, u32) -> Mask,
) -> Result<(f64, f64)> {
    if a.dimensions() != b.dimensions() {
        return Ok((0.0, 0.0));
    }
    let mut sum = 0.0;
    let mut count = 0usize;
    let mut worst: f64 = 1.0;
    for y in (0..a.height()).step_by(TILE_EDGE as usize) {
        for x in (0..a.width()).step_by(TILE_EDGE as usize) {
            let bottom = (y + TILE_EDGE).min(a.height());
            let right = (x + TILE_EDGE).min(a.width());
            let masked = mask_for_tile(x, y, right, bottom);
            let mut tile_sum = 0.0;
            let mut tile_count = 0;
            for py in y..bottom {
                for px in x..right {
                    if masked(px, py) {
                        continue;
                    }
                    let delta = pixel_delta(a.get_pixel(px, py).0, b.get_pixel(px, py).0);
                    tile_sum += delta;
                    tile_count += 1;
                }
            }
            if tile_count > 0 {
                worst = worst.min(1.0 - tile_sum / tile_count as f64);
            }
            sum += tile_sum;
            count += tile_count;
        }
    }
    if count == 0 {
        bail!("Comparison has no unmasked pixels");
    }
    Ok((1.0 - sum / count as f64, worst))
}

#[cfg(test)]
mod tests;
