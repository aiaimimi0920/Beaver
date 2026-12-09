use super::*;
use crate::validation::{confirmation, model::Flow, test_support::Fixture};
use image::RgbImage;
use std::{fs, path::PathBuf};

fn approve(fixture: &mut Fixture, run: &Run) -> Result<(Baseline, Run)> {
    let ids = run
        .evidence
        .iter()
        .map(|e| e.id.clone())
        .collect::<Vec<_>>();
    let approved = confirmation::confirm(
        &fixture.files,
        &mut fixture.store,
        &run.id,
        &run.snapshot_id,
        &ids,
        "approve-baseline",
        "ui",
    )?;
    let baseline = repository::baseline(&fixture.store, approved.flow.as_ref().unwrap())?
        .context("Fixture baseline missing")?;
    Ok((baseline, approved))
}

fn evidence_file(fixture: &Fixture, run: &Run, item: &Evidence) -> Result<PathBuf> {
    Ok(repository::run_dir(&fixture.files, &run.id)?.join(&item.file))
}

#[test]
fn verified_pixels_match_the_same_score_for_masked_rgb_and_rgba16() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.config.masks = vec![[0, 0, 8, 16]];
    let initial = fixture.visual(&flow)?;
    let baseline = approve(&mut fixture, &initial)?;
    let mut run = fixture.visual(&flow)?;
    let path = evidence_file(&fixture, &run, &run.evidence[0])?;
    let mut image =
        image::ImageBuffer::from_pixel(64, 64, image::Rgba([8224u16, 16448, 24672, 40000]));
    for y in 0..16 {
        for x in 0..16 {
            image.put_pixel(x, y, image::Rgba([50000, 0, 16000, 100]));
        }
    }
    image.save(&path)?;
    run.evidence[0].sha256 = crate::files::file_hash(&path)?.unwrap();
    let previous_path = evidence_file(&fixture, &baseline.1, &baseline.1.evidence[0])?;
    let expected = similarity(&path, &previous_path, &flow.definition.config.masks)?;
    compare_with(&fixture.files, &mut run, Some(&baseline))?;
    let item = &run.judgments[0]["findings"][0];
    assert_eq!(
        item["score"].as_f64().unwrap().to_bits(),
        expected.0.to_bits()
    );
    assert_eq!(
        item["worstTile"].as_f64().unwrap().to_bits(),
        expected.1.to_bits()
    );
    assert_eq!(run.verdict, "needsReview");
    Ok(())
}

#[test]
fn tile_and_mask_metrics_keep_the_exact_legacy_formula() -> Result<()> {
    let baseline = RgbaImage::from_pixel(64, 64, image::Rgba([255; 4]));
    let mut current = baseline.clone();
    for y in 0..16 {
        for x in 0..16 {
            current.put_pixel(x, y, image::Rgba([0, 0, 0, 255]));
        }
    }
    let (whole, worst) = similarity_pixels(&baseline, &current, &[[0, 0, 8, 16]])?;
    assert_eq!(whole.to_bits(), (1.0f64 - 128.0 / 3968.0).to_bits());
    assert_eq!(worst.to_bits(), 0.0f64.to_bits());
    Ok(())
}

#[test]
fn alpha_coverage_detects_visible_loss_and_ignores_hidden_rgb_with_the_same_masks() -> Result<()> {
    let invisible = RgbaImage::from_pixel(64, 64, image::Rgba([0; 4]));
    let hidden = RgbaImage::from_pixel(64, 64, image::Rgba([255, 255, 255, 0]));
    let authored = RgbaImage::from_fn(64, 64, |x, y| {
        image::Rgba([0, 0, 0, if x < 16 && y < 16 { 255 } else { 0 }])
    });
    let lost = verified_similarity_pixels(&authored, &invisible, &[])?;
    assert_eq!(lost, (1.0 - 256.0 / 4096.0, 0.0));
    assert_eq!(
        lost,
        verified_similarity_pixels(&invisible, &authored, &[])?
    );
    assert_eq!(
        verified_similarity_pixels(&invisible, &hidden, &[])?,
        (1.0, 1.0)
    );
    let partial = [[0, 0, 8, 16], [8, 8, 8, 1], [48, 48, 2, 5], [20, 2, 4, 5]];
    let masked = verified_similarity_pixels(&authored, &invisible, &partial)?;
    assert_eq!(masked, similarity_pixels(&authored, &invisible, &partial)?);
    assert_eq!(masked.1, 0.0);
    assert!(masked.0 < 0.98);
    assert_eq!(
        verified_similarity_pixels(&authored, &invisible, &[[0, 0, 16, 16]])?,
        (1.0, 1.0)
    );
    assert_eq!(pixel_delta([0, 0, 0, 255], [0, 0, 0, 128]), 127.0 / 255.0);
    Ok(())
}

#[test]
fn opaque_score_channels_preserve_exact_rgb_bits_and_alpha_delta_stays_bounded() {
    for value in (0u8..=255).step_by(17) {
        let a = [value, 241, value / 2];
        let b = [114, value, 221];
        let legacy: f64 = a
            .iter()
            .zip(b)
            .map(|(a, b)| f64::from(a.abs_diff(b)) / (255.0 * 3.0))
            .sum();
        assert_eq!(
            pixel_delta([a[0], a[1], a[2], 255], [b[0], b[1], b[2], 255]).to_bits(),
            legacy.to_bits()
        );
        let a = [a[0], a[1], a[2], value];
        let b = [b[0], b[1], b[2], 255 - value];
        let score = pixel_delta(a, b);
        assert!((0.0..=1.0).contains(&score));
        assert_eq!(score, pixel_delta(b, a));
    }
}

const MANY_MASKS: [[u32; 4]; 5] = [
    [0, 0, 16, 16],
    [8, 8, 16, 16],
    [16, 0, 8, 11],
    [63, 63, 1, 1],
    [24, 17, 8, 7],
];

#[test]
fn tiled_masks_match_the_legacy_pixels_at_half_open_and_partial_tile_edges() -> Result<()> {
    let a = RgbaImage::from_fn(35, 31, |x, y| image::Rgba([x as u8, y as u8, 210, 255]));
    let b = RgbaImage::from_fn(35, 31, |x, y| {
        image::Rgba([x as u8, 220, (x + y) as u8, 100])
    });
    let clipped = [
        [0, 0, 16, 16],
        [12, 5, 22, 14],
        [17, 14, 13, 13],
        [34, 30, 1, 1],
    ];
    for masks in [&[][..], &clipped[..1], &clipped[..3], &clipped] {
        let expected = similarity_pixels(&a, &b, masks)?;
        let actual = verified_similarity_pixels(&a, &b, masks)?;
        assert_eq!(actual.0.to_bits(), expected.0.to_bits());
        assert_eq!(actual.1.to_bits(), expected.1.to_bits());
    }
    let full = [
        [0, 0, 16, 31],
        [16, 0, 16, 31],
        [32, 0, 2, 31],
        [34, 0, 1, 31],
    ];
    assert_eq!(
        verified_similarity_pixels(&a, &b, &full)
            .unwrap_err()
            .to_string(),
        similarity_pixels(&a, &b, &full).unwrap_err().to_string()
    );
    assert_eq!(
        verified_similarity_pixels(&a, &RgbaImage::new(1, 1), &clipped)?,
        (0.0, 0.0)
    );
    Ok(())
}

#[test]
fn verified_many_mask_png_comparison_keeps_the_exact_score_and_gate() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.config.masks = MANY_MASKS.to_vec();
    let initial = fixture.visual(&flow)?;
    let baseline = approve(&mut fixture, &initial)?;
    let mut run = fixture.visual(&flow)?;
    let path = evidence_file(&fixture, &run, &run.evidence[0])?;
    let previous = evidence_file(&fixture, &baseline.1, &baseline.1.evidence[0])?;
    let good = image::ImageBuffer::from_fn(64, 64, |x, y| {
        if x < 16 && y < 16 {
            image::Rgba([65535u16, 0, 50000, 10000])
        } else {
            image::Rgba([8224u16, 16448, 24672, 65535])
        }
    });
    let mut changed = good.clone();
    for y in 32..48 {
        for x in 32..48 {
            changed.put_pixel(x, y, image::Rgba([65535u16, 0, 50000, 10000]));
        }
    }
    for (image, expected_verdict, expected_pass) in
        [(good, "autoPassed", true), (changed, "needsReview", false)]
    {
        image.save(&path)?;
        run.evidence[0].sha256 = crate::files::file_hash(&path)?.unwrap();
        let expected = similarity(&path, &previous, &MANY_MASKS)?;
        compare_with(&fixture.files, &mut run, Some(&baseline))?;
        let item = &run.judgments.last().unwrap()["findings"][0];
        assert_eq!(
            item["score"].as_f64().unwrap().to_bits(),
            expected.0.to_bits()
        );
        assert_eq!(
            item["worstTile"].as_f64().unwrap().to_bits(),
            expected.1.to_bits()
        );
        assert_eq!(item["passed"], expected_pass);
        assert_eq!(run.verdict, expected_verdict);
    }
    Ok(())
}

#[test]
fn invalid_many_mask_flows_still_fail_before_a_comparison_judgment() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let flow = fixture.flow()?;
    let mut run = fixture.visual(&flow)?;
    for (invalid, hint) in [
        ([u32::MAX, 0, 1, 1], "Invalid comparison mask"),
        ([63, 0, 2, 1], "Invalid comparison mask"),
        ([0, 0, 64, 32], "Comparison masks must leave"),
    ] {
        let masks = &mut run.flow.as_mut().unwrap().definition.config.masks;
        *masks = MANY_MASKS.to_vec();
        masks[0] = invalid;
        let error = compare_with(&fixture.files, &mut run, None).unwrap_err();
        assert!(error.to_string().contains(hint), "{error:#}");
        assert!(run.judgments.is_empty());
    }
    Ok(())
}

#[test]
fn replaced_current_or_baseline_pixels_never_produce_a_judgment() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.config.masks = MANY_MASKS.to_vec();
    let initial = fixture.visual(&flow)?;
    let baseline = approve(&mut fixture, &initial)?;
    let mut run = fixture.visual(&flow)?;
    for (side, path) in [
        (
            "当前画面证据",
            evidence_file(&fixture, &run, &run.evidence[0])?,
        ),
        (
            "基准画面证据",
            evidence_file(&fixture, &baseline.1, &baseline.1.evidence[0])?,
        ),
    ] {
        let original = fs::read(&path)?;
        RgbImage::from_pixel(64, 64, image::Rgb([222, 11, 40])).save(&path)?;
        let error = compare_with(&fixture.files, &mut run, Some(&baseline)).unwrap_err();
        assert!(error
            .to_string()
            .contains(&format!("{side}「before:capture」")));
        assert!(error
            .to_string()
            .contains("Evidence is missing or has changed"));
        assert!(run.judgments.is_empty());
        fs::write(&path, original)?;
    }
    Ok(())
}

#[test]
fn unmatched_baseline_evidence_is_still_authenticated() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let flow = fixture.flow()?;
    let mut initial = fixture.visual(&flow)?;
    let extra = Evidence {
        id: "extra-only-in-baseline".into(),
        file: "extra.png".into(),
        point: "extra".into(),
        ..initial.evidence[0].clone()
    };
    let extra_path = evidence_file(&fixture, &initial, &extra)?;
    fs::copy(
        evidence_file(&fixture, &initial, &initial.evidence[0])?,
        &extra_path,
    )?;
    initial.evidence.push(extra);
    fixture.save(&initial)?;
    let baseline = approve(&mut fixture, &initial)?;
    let mut run = fixture.visual(&flow)?;
    RgbImage::from_pixel(64, 64, image::Rgb([222, 11, 40])).save(extra_path)?;
    let error = compare_with(&fixture.files, &mut run, Some(&baseline)).unwrap_err();
    assert!(error.to_string().contains("基准画面证据「extra」"));
    assert!(run.judgments.is_empty());
    Ok(())
}

#[test]
fn missing_and_stale_baselines_preserve_existing_verification_states() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let flow = fixture.flow()?;
    let initial = fixture.visual(&flow)?;
    let mut baseline = approve(&mut fixture, &initial)?;
    let mut run = fixture.visual(&flow)?;
    compare_with(&fixture.files, &mut run, None)?;
    assert_eq!(run.verdict, "missingBaseline");
    baseline.1.engine_version = "4.5.other".into();
    let old = evidence_file(&fixture, &baseline.1, &baseline.1.evidence[0])?;
    fs::remove_file(old)?;
    compare_with(&fixture.files, &mut run, Some(&baseline))?;
    assert_eq!(run.verdict, "stale");
    assert!(run.judgments.is_empty());
    let current = evidence_file(&fixture, &run, &run.evidence[0])?;
    fs::remove_file(current)?;
    assert!(compare_with(&fixture.files, &mut run, None).is_err());
    assert!(compare_with(&fixture.files, &mut run, Some(&baseline)).is_err());
    Ok(())
}

fn video_fixture(fixture: &Fixture, flow: &Flow) -> Result<Run> {
    let mut run = fixture.visual(flow)?;
    let mut bytes = vec![0; 1100];
    bytes[..4].copy_from_slice(&[0x1a, 0x45, 0xdf, 0xa3]);
    let path = repository::run_dir(&fixture.files, &run.id)?.join("capture.webm");
    fs::write(&path, bytes)?;
    let events = flow
        .definition
        .steps
        .iter()
        .map(|step| json!({"step":step.id}))
        .collect::<Vec<_>>();
    run.evidence.push(Evidence {
        id: "video".into(),
        file: "capture.webm".into(),
        sha256: crate::files::file_hash(&path)?.unwrap(),
        kind: "video".into(),
        point: "recording".into(),
        start: 0.0,
        end: 1.0,
        references: vec![],
        state: json!({"events":events}),
    });
    fixture.save(&run)?;
    Ok(run)
}

#[test]
fn video_event_order_is_still_checked_before_recording_a_comparison() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.video = true;
    let initial = video_fixture(&fixture, &flow)?;
    let baseline = approve(&mut fixture, &initial)?;
    let mut run = video_fixture(&fixture, &flow)?;
    compare_with(&fixture.files, &mut run, Some(&baseline))?;
    assert_eq!(run.verdict, "autoPassed");
    assert_eq!(run.judgments[0]["findings"][2]["score"], 1.0);
    run.evidence.last_mut().unwrap().state["events"][0]["step"] = json!("reordered");
    let error = compare_with(&fixture.files, &mut run, Some(&baseline)).unwrap_err();
    assert!(error
        .to_string()
        .contains("Video events do not match the recorded flow"));
    assert_eq!(run.judgments.len(), 1);
    Ok(())
}

#[test]
fn identical_verified_pngs_preserve_threshold_scene_and_differently_encoded_results() -> Result<()>
{
    use image::codecs::png::{CompressionType, FilterType, PngEncoder};
    use image::{ExtendedColorType, ImageEncoder};

    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.config.threshold = 1.0;
    flow.definition.config.masks = MANY_MASKS.to_vec();
    let initial = fixture.visual(&flow)?;
    let baseline = approve(&mut fixture, &initial)?;
    let mut run = fixture.visual(&flow)?;
    assert_eq!(run.evidence[0].sha256, baseline.1.evidence[0].sha256);

    compare_with(&fixture.files, &mut run, Some(&baseline))?;
    let exact = &run.judgments.last().unwrap()["findings"][0];
    assert_eq!(run.verdict, "autoPassed");
    assert_eq!(exact["score"].as_f64().unwrap().to_bits(), 1.0f64.to_bits());
    assert_eq!(
        exact["worstTile"].as_f64().unwrap().to_bits(),
        1.0f64.to_bits()
    );
    assert_eq!(exact["passed"], true);
    assert_eq!(run.judgments.last().unwrap()["threshold"], 1.0);

    // The same authenticated pixels cannot make a different scene pass.
    run.evidence[0].state["scene"] = json!("res://different-scene.tscn");
    compare_with(&fixture.files, &mut run, Some(&baseline))?;
    let scene_changed = &run.judgments.last().unwrap()["findings"][0];
    assert_eq!(scene_changed["score"], 1.0);
    assert_eq!(scene_changed["passed"], false);
    assert_eq!(run.verdict, "needsReview");

    // Different encodings of the same RGBA values still use the scorer and
    // arrive at the same finding; the digest hint is not an equality gate.
    run.evidence[0].state["scene"] = baseline.1.evidence[0].state["scene"].clone();
    let same_rgba = RgbaImage::from_pixel(64, 64, image::Rgba([32, 64, 96, 255]));
    let file = evidence_file(&fixture, &run, &run.evidence[0])?;
    PngEncoder::new_with_quality(
        fs::File::create(&file)?,
        CompressionType::Best,
        FilterType::NoFilter,
    )
    .write_image(same_rgba.as_raw(), 64, 64, ExtendedColorType::Rgba8)?;
    run.evidence[0].sha256 = crate::files::file_hash(&file)?.unwrap();
    assert_ne!(run.evidence[0].sha256, baseline.1.evidence[0].sha256);
    compare_with(&fixture.files, &mut run, Some(&baseline))?;
    let encoded = &run.judgments.last().unwrap()["findings"][0];
    assert_eq!(encoded["score"], 1.0);
    assert_eq!(encoded["worstTile"], 1.0);
    assert_eq!(encoded["passed"], true);
    assert_eq!(run.verdict, "autoPassed");
    Ok(())
}

#[test]
fn identical_pixel_shortcut_requires_a_provably_unmasked_pixel() {
    assert!(definitely_unmasked((64, 64), &MANY_MASKS));
    assert!(!definitely_unmasked((0, 64), &[]));
    assert!(!definitely_unmasked((64, 64), &[[0, 0, 64, 64]]));
    assert!(!definitely_unmasked((64, 64), &[[0, 0, 32, 64]; 2]));
    assert!(!definitely_unmasked((64, 64), &[[u32::MAX, 0, 1, 1]]));
    assert!(!definitely_unmasked((64, 64), &[[63, 0, 2, 1]]));
}

#[test]
fn sparse_rgba_changes_keep_exact_authenticated_scores_and_mask_counts() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.config.masks = vec![
        [0, 0, 16, 16],
        [8, 8, 16, 16],
        [16, 0, 8, 11],
        [24, 17, 8, 7],
    ];
    flow.definition.config.threshold = 1.0;
    let mut initial = fixture.visual(&flow)?;
    let old_path = evidence_file(&fixture, &initial, &initial.evidence[0])?;
    let mut region = RgbaImage::from_pixel(64, 64, image::Rgba([32, 64, 96, 255]));
    region.put_pixel(31, 32, image::Rgba([1, 77, 23, 147]));
    region.put_pixel(62, 63, image::Rgba([1, 77, 23, 0]));
    region.put_pixel(63, 63, image::Rgba([0, 0, 0, 255]));
    region.save(&old_path)?;
    initial.evidence[0].sha256 = crate::files::file_hash(&old_path)?.unwrap();
    fixture.save(&initial)?;
    let baseline = approve(&mut fixture, &initial)?;

    let mut current = fixture.visual(&flow)?;
    let new_path = evidence_file(&fixture, &current, &current.evidence[0])?;
    region.put_pixel(0, 0, image::Rgba([255, 255, 255, 255])); // masked
    region.put_pixel(62, 63, image::Rgba([255, 255, 255, 0])); // hidden RGB
    region.put_pixel(63, 63, image::Rgba([0, 0, 0, 128])); // visible difference
    region.save(&new_path)?;
    current.evidence[0].sha256 = crate::files::file_hash(&new_path)?.unwrap();
    assert_ne!(current.evidence[0].sha256, baseline.1.evidence[0].sha256);
    compare_with(&fixture.files, &mut current, Some(&baseline))?;
    let finding = &current.judgments[0]["findings"][0];
    let alpha_delta = 127.0f64 / 255.0;
    // 568 unique masked pixels, including the overlap of the first three
    // masks. The one changed visible pixel is in a fully unmasked bottom tile.
    let score = 1.0 - alpha_delta / 3528.0;
    let worst_tile = 1.0 - alpha_delta / 256.0;
    assert_eq!(
        finding["score"].as_f64().unwrap().to_bits(),
        score.to_bits()
    );
    assert_eq!(
        finding["worstTile"].as_f64().unwrap().to_bits(),
        worst_tile.to_bits()
    );
    assert_eq!(finding["passed"], false);
    assert_eq!(current.verdict, "needsReview");
    Ok(())
}
