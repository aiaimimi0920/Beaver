use super::{tests::queue_version, CAMERA, PROJECT_CONFIG, RUNNER};
use crate::{
    files::file_hash,
    object_catalog_test_fixture::Fixture,
    object_scene_preview,
    validation::{confirmation, evidence, model::Evidence, repository, runner},
};
use anyhow::{Context, Result};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{fs, path::Path, sync::atomic::AtomicBool};

#[path = "framing_fixture.rs"]
mod fixture;

const MODEL: &str = "framing.GLB";

#[derive(Debug)]
struct Visible {
    min: [u32; 2],
    max: [u32; 2],
    count: u32,
    red: u32,
    yellow: u32,
}

fn foreground(frame: &image::RgbImage) -> Visible {
    let background = frame.get_pixel(0, 0).0;
    let mut measured = Visible {
        min: [frame.width(), frame.height()],
        max: [0, 0],
        count: 0,
        red: 0,
        yellow: 0,
    };
    for (x, y, pixel) in frame.enumerate_pixels() {
        if pixel
            .0
            .into_iter()
            .zip(background)
            .map(|(a, b)| u16::from(a.abs_diff(b)))
            .sum::<u16>()
            <= 12
        {
            continue;
        }
        for (axis, value) in [x, y].into_iter().enumerate() {
            measured.min[axis] = measured.min[axis].min(value);
            measured.max[axis] = measured.max[axis].max(value);
        }
        let [r, g, b] = pixel.0.map(u16::from);
        measured.count += 1;
        if r > g + 35 && r > b + 60 {
            measured.red += 1;
        }
        if r > 170 && g > 150 && g > b + 70 {
            measured.yellow += 1;
        }
    }
    measured
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_projected_framing_keeps_authored_extremes() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    for (name, parts, axis, span, pixels) in [
        ("wide", &fixture::WIDE, 0, 740, 18_000),
        ("tall", &fixture::TALL, 1, 420, 8_000),
        ("compact", &fixture::COMPACT, 1, 400, 145_000),
    ] {
        let f = Fixture::new()?;
        let model = fixture::glb(parts)?;
        let hash = format!("{:x}", Sha256::digest(&model));
        fs::write(f.temp.path().join(MODEL), model)?;
        let (mut run, target) = queue_version(&f, MODEL, &[MODEL])?;
        assert_eq!(target.sha256, hash);
        assert_eq!(run.snapshot[MODEL], hash);
        let snapshot_id = run.snapshot_id.clone();
        fs::remove_file(f.temp.path().join(MODEL))?;
        runner::execute(
            &f.runtime.files(),
            Path::new(&engine),
            None,
            &mut run,
            &AtomicBool::new(false),
            |_| {},
        );
        assert_eq!(run.status, "completed", "{name}: {:?}", run.error);
        assert_eq!(run.runner_version, RUNNER);
        assert_eq!(run.snapshot_id, snapshot_id);
        assert!(run.confirmations.is_empty());
        assert_eq!(run.evidence.len(), 1);
        let frame = &run.evidence[0];
        assert_eq!(frame.state["sourceSha256"], hash);
        assert_eq!(frame.state["cameraSource"], CAMERA);
        assert_eq!(frame.state["renderer"], PROJECT_CONFIG);
        assert_eq!(frame.state["meshCount"], parts.len() as u64);
        let path = evidence::media_path(&f.runtime.files(), &run, &frame.id)?;
        let image = image::open(path)?.to_rgb8();
        assert_eq!(image.dimensions(), (960, 540));
        let observed = foreground(&image);
        assert!(observed.count >= pixels, "{name}: {observed:?}");
        assert!(
            observed.max[axis] - observed.min[axis] + 1 >= span,
            "{name}: {observed:?}"
        );
        assert!(
            observed.min[0] >= 25
                && observed.min[1] >= 25
                && image.width() - observed.max[0] > 25
                && image.height() - observed.max[1] > 25,
            "{name}: {observed:?}"
        );
        assert!(
            observed.red > 30 && observed.yellow > 30,
            "{name}: {observed:?}"
        );
        println!(
            "{name}: {observed:?}, frozen source {hash}, PNG {}",
            frame.sha256
        );
    }
    Ok(())
}

#[test]
fn gltf_static_preview_legacy_receipts_remain_viewable_without_acceptance() -> Result<()> {
    check_legacy_receipt("beaver-gltf-static-v1", "automatic-bounds-v1")?;
    for runner in ["beaver-gltf-static-v2", "beaver-gltf-static-v3"] {
        check_legacy_receipt(runner, "projected-bounds-v2")?;
    }
    check_legacy_receipt("beaver-gltf-static-v4", "projected-visible-bounds-v3")?;
    Ok(())
}

fn check_legacy_receipt(runner_version: &str, camera: &str) -> Result<()> {
    let f = Fixture::new()?;
    fs::write(f.temp.path().join(MODEL), fixture::glb(&fixture::COMPACT)?)?;
    let (mut run, target) = queue_version(&f, MODEL, &[MODEL])?;
    let directory = repository::run_dir(&f.runtime.files(), &run.id)?;
    fs::create_dir_all(&directory)?;
    let path = directory.join("model-render.png");
    image::RgbImage::from_pixel(960, 540, image::Rgb([32, 128, 48])).save(&path)?;
    let hash = file_hash(&path)?.context("fixture image missing")?;
    run.runner_version = runner_version.into();
    run.engine_version = "4.6.stable".into();
    run.status = "completed".into();
    run.phase = "completed".into();
    run.finished_at = Some(repository::now());
    run.completed_steps = 1;
    run.evidence.push(Evidence {
        id: "old-frame".into(), file: "model-render.png".into(), sha256: hash, kind: "image".into(),
        point: "preview:capture".into(), start: 0.0, end: 0.0, references: vec![],
        state: json!({"renderer":PROJECT_CONFIG,"sourceSha256":target.sha256,"cameraSource":camera,"meshCount":4}),
    });
    let handle = f.runtime.store();
    handle.lock().unwrap().put("validationRun", &run.id, &run)?;

    let latest = object_scene_preview::latest(&f.runtime, &target)?;
    assert!(latest["integrityError"].is_null());
    assert_eq!(latest["projectConfig"], PROJECT_CONFIG);
    assert_eq!(latest["run"]["runnerVersion"], runner_version);
    assert_eq!(
        latest["run"]["evidence"][0]["state"]["cameraSource"],
        camera
    );
    let viewed = evidence::media_path(&f.runtime.files(), &run, "old-frame")?;
    assert_eq!(fs::read(viewed)?, fs::read(path)?);
    let decision = confirmation::confirm(
        &f.runtime.files(),
        &mut handle.lock().unwrap(),
        &run.id,
        &run.snapshot_id,
        &["old-frame".into()],
        "must-not-accept",
        "ui",
    );
    assert!(decision
        .unwrap_err()
        .to_string()
        .contains("not acceptance evidence"));
    assert_eq!(f.count("validationBaseline")?, 0);
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_axis_aligned_lines_need_real_visible_pixels() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    const SOURCE: &str = "line-topology.gltf";
    let cases: &[(&str, u8, &[[f32; 3]], Option<&str>)] = &[
        ("x line", 1, &[[-1.0, 0.0, 0.0], [1.0, 0.0, 0.0]], None),
        ("y line", 1, &[[0.0, -1.0, 0.0], [0.0, 1.0, 0.0]], None),
        ("z line", 1, &[[0.0, 0.0, -1.0], [0.0, 0.0, 1.0]], None),
        (
            "x line strip",
            3,
            &[[-1.0, 0.0, 0.0], [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
            None,
        ),
        (
            "separate collapsed line segments",
            1,
            &[
                [-1.0, 0.0, 0.0],
                [-1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
            ],
            Some("PREVIEW_GLTF_EMPTY_FRAME"),
        ),
        (
            "collinear triangle",
            4,
            &[[-1.0, 0.0, 0.0], [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
            Some("PREVIEW_GLTF_NO_VISIBLE_GEOMETRY"),
        ),
    ];
    for &(label, mode, positions, error) in cases {
        let f = Fixture::new()?;
        let model = single_primitive_gltf(mode, positions)?;
        let hash = format!("{:x}", Sha256::digest(&model));
        fs::write(f.temp.path().join(SOURCE), model)?;
        let (mut run, target) = queue_version(&f, SOURCE, &[SOURCE])?;
        assert_eq!(target.sha256, hash);
        runner::execute(
            &f.runtime.files(),
            Path::new(&engine),
            None,
            &mut run,
            &AtomicBool::new(false),
            |_| {},
        );
        if let Some(expected) = error {
            assert_eq!(run.status, "failed", "{label}: {:?}", run.error);
            assert!(run
                .error
                .as_deref()
                .is_some_and(|message| message.contains(expected)));
            assert!(run.evidence.is_empty());
            continue;
        }
        assert_eq!(run.status, "completed", "{label}: {:?}", run.error);
        assert_eq!(run.evidence.len(), 1, "{label}");
        let frame = &run.evidence[0];
        assert_eq!(frame.state["sourceSha256"], hash);
        assert_eq!(frame.state["cameraSource"], CAMERA);
        assert_eq!(frame.state["meshCount"], 1);
        let path = evidence::media_path(&f.runtime.files(), &run, &frame.id)?;
        let image = image::open(path)?.to_rgb8();
        assert_eq!(image.dimensions(), (960, 540));
        assert!(
            foreground(&image).count >= 100,
            "{label} was not actually drawn"
        );
    }
    Ok(())
}

fn single_primitive_gltf(mode: u8, positions: &[[f32; 3]]) -> Result<Vec<u8>> {
    use base64::{engine::general_purpose::STANDARD, Engine};
    let mut low = positions[0];
    let mut high = positions[0];
    for position in positions {
        for axis in 0..3 {
            low[axis] = low[axis].min(position[axis]);
            high[axis] = high[axis].max(position[axis]);
        }
    }
    let bytes: Vec<_> = positions
        .iter()
        .flatten()
        .flat_map(|value| value.to_le_bytes())
        .collect();
    let uri = format!(
        "data:application/octet-stream;base64,{}",
        STANDARD.encode(&bytes)
    );
    Ok(serde_json::to_vec(&json!({
        "asset":{"version":"2.0"},
        "extensionsUsed":["KHR_materials_unlit"],
        "buffers":[{"byteLength":bytes.len(),"uri":uri}],
        "bufferViews":[{"buffer":0,"byteLength":bytes.len(),"target":34962}],
        "accessors":[{"bufferView":0,"componentType":5126,"count":positions.len(),
            "type":"VEC3","min":low,"max":high}],
        "materials":[{"doubleSided":true,"pbrMetallicRoughness":{"baseColorFactor":[0.09,0.58,0.87,1.0]},
            "extensions":{"KHR_materials_unlit":{}}}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0},"material":0,"mode":mode}]}],
        "nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0
    }))?)
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_preserves_authored_static_morph_weights() -> Result<()> {
    use fixture::MorphPose::*;
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    let capture = |pose| -> Result<image::RgbImage> {
        let f = Fixture::new()?;
        let asset = fixture::morph_glb(pose)?;
        let hash = format!("{:x}", Sha256::digest(&asset));
        let live = f.temp.path().join(MODEL);
        fs::write(&live, asset)?;
        let (mut run, target) = queue_version(&f, MODEL, &[MODEL])?;
        fs::remove_file(live)?;
        assert_eq!(target.sha256, hash);
        assert_eq!(run.snapshot[MODEL], hash);
        let snapshot_id = run.snapshot_id.clone();
        runner::execute(
            &f.runtime.files(),
            Path::new(&engine),
            None,
            &mut run,
            &AtomicBool::new(false),
            |_| {},
        );
        assert_eq!(run.status, "completed", "{pose:?}: {:?}", run.error);
        assert_eq!(run.runner_version, RUNNER);
        assert_eq!(run.snapshot_id, snapshot_id);
        let frame = run
            .evidence
            .first()
            .context("Missing rendered model evidence")?;
        assert_eq!(run.evidence.len(), 1);
        assert_eq!(frame.state["sourceSha256"], hash);
        assert_eq!(frame.state["cameraSource"], CAMERA);
        let path = evidence::media_path(&f.runtime.files(), &run, &frame.id)?;
        let image = image::open(path)?.to_rgb8();
        let visible = foreground(&image);
        assert!(visible.red > 100 && visible.min[0] > 8 && visible.max[0] + 8 < image.width());
        Ok(image)
    };
    let baked = capture(Baked)?;
    let rest = capture(Rest)?;
    assert_ne!(baked.as_raw(), rest.as_raw());
    for pose in [MeshDefault, NodeOverride] {
        assert_eq!(capture(pose)?.as_raw(), baked.as_raw(), "{pose:?}");
    }
    for pose in [ExplicitRest, OutOfEnvelope] {
        assert_eq!(capture(pose)?.as_raw(), rest.as_raw(), "{pose:?}");
    }
    assert_eq!(capture(Paired)?.as_raw(), capture(PairedBaked)?.as_raw());
    println!("gltf_static_morph_pose_frozen_pixel_parity_ok");
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_axis_aligned_point_clouds_require_visible_pixels() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    const SOURCE: &str = "authored-point-markers.gltf";
    let axis = |dimension: usize| -> Vec<[f32; 3]> {
        (0..21)
            .map(|index| {
                let mut position = [0.0; 3];
                position[dimension] = index as f32 / 10.0 - 1.0;
                position
            })
            .collect()
    };
    for (label, vertices, transparent, visible) in [
        ("x markers", axis(0), false, true),
        ("y markers", axis(1), false, true),
        ("z markers", axis(2), false, true),
        ("collapsed markers", vec![[0.0; 3]; 3], false, false),
        ("transparent markers", axis(0), true, false),
    ] {
        let f = Fixture::new()?;
        let mut asset = single_primitive_gltf(0, &vertices)?;
        if transparent {
            let mut document: serde_json::Value = serde_json::from_slice(&asset)?;
            let material = &mut document["materials"][0];
            material["alphaMode"] = json!("BLEND");
            material["pbrMetallicRoughness"]["baseColorFactor"][3] = json!(0.0);
            asset = serde_json::to_vec(&document)?;
        }
        let hash = format!("{:x}", Sha256::digest(&asset));
        let live = f.temp.path().join(SOURCE);
        fs::write(&live, asset)?;
        let (mut run, target) = queue_version(&f, SOURCE, &[SOURCE])?;
        assert_eq!(target.sha256, hash);
        fs::remove_file(live)?;
        runner::execute(
            &f.runtime.files(),
            Path::new(&engine),
            None,
            &mut run,
            &AtomicBool::new(false),
            |_| {},
        );
        if !visible {
            assert_eq!(run.status, "failed", "{label}: {:?}", run.error);
            assert!(run
                .error
                .as_deref()
                .is_some_and(|reason| reason.contains("PREVIEW_GLTF_NO_VISIBLE_GEOMETRY")));
            assert!(run.evidence.is_empty());
            continue;
        }
        assert_eq!(run.status, "completed", "{label}: {:?}", run.error);
        let frame = run
            .evidence
            .first()
            .context("Missing marker-frame evidence")?;
        assert_eq!(run.evidence.len(), 1);
        assert_eq!(frame.state["sourceSha256"], hash);
        assert_eq!(frame.state["cameraSource"], CAMERA);
        assert_eq!(frame.state["meshCount"], 1);
        let path = evidence::media_path(&f.runtime.files(), &run, &frame.id)?;
        let image = image::open(path)?.to_rgb8();
        let observed = foreground(&image);
        assert!(observed.count >= 8, "{label}: {observed:?}");
    }
    println!("gltf_static_axis_point_markers_visible_without_weakening_preflight");
    Ok(())
}
