use super::{tests::queue_version_at, CAMERA, PROJECT_CONFIG, RUNNER};
use crate::{
    object_catalog_test_fixture::Fixture,
    validation::{evidence, model::Run, repository, runner},
};
use anyhow::Result;
use image::{Rgb, RgbImage};
use std::{fs, path::Path, sync::atomic::AtomicBool};

#[path = "contrast_fixture.rs"]
mod fixture;

fn execute(f: &Fixture, engine: &str, run: &mut Run) {
    runner::execute(
        &f.runtime.files(),
        Path::new(engine),
        None,
        run,
        &AtomicBool::new(false),
        |_| {},
    );
}

fn frame(f: &Fixture, run: &Run, source: &str, backdrop: &str) -> Result<RgbImage> {
    assert_eq!(run.status, "completed", "{:?}", run.error);
    assert_eq!(run.snapshot_id, repository::digest(&run.snapshot)?);
    assert_eq!(run.runner_version, RUNNER);
    assert!(run.confirmations.is_empty());
    assert_eq!(run.evidence.len(), 1);
    let item = &run.evidence[0];
    assert_eq!(item.state["sourceSha256"], source);
    assert_eq!(item.state["cameraSource"], CAMERA);
    assert_eq!(item.state["renderer"], PROJECT_CONFIG);
    assert_eq!(item.state["backdropSource"], backdrop);
    evidence::validate_capture(&f.runtime.files(), run)?;
    let path = evidence::media_path(&f.runtime.files(), run, &item.id)?;
    let remaining = fs::read_dir(path.parent().unwrap())?.collect::<std::io::Result<Vec<_>>>()?;
    assert_eq!(
        remaining
            .iter()
            .filter(|entry| entry.file_name() == "model-render.png")
            .count(),
        1
    );
    assert!(!remaining.iter().any(|entry| entry
        .file_name()
        .to_string_lossy()
        .starts_with("model-preview-")));
    Ok(image::open(path)?.to_rgb8())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_dark_and_translucent_models_show_without_recoloring() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    const MODEL: &str = "dark.glb";
    for (resolution, dimensions, opacity) in [
        ("540p", (960, 540), 1.0),
        ("1080p", (1920, 1080), 1.0),
        ("540p", (960, 540), 0.5),
        ("540p", (960, 540), 0.0),
    ] {
        let f = Fixture::new()?;
        fs::write(
            f.temp.path().join(MODEL),
            fixture::low_contrast_glb(opacity)?,
        )?;
        let (mut run, target) = queue_version_at(&f, MODEL, &[MODEL], resolution)?;
        fs::remove_file(f.temp.path().join(MODEL))?;
        execute(&f, &engine, &mut run);
        if opacity == 0.0 {
            assert_eq!(run.status, "failed");
            assert!(run
                .error
                .as_deref()
                .is_some_and(|e| e.contains("EMPTY_FRAME")));
            assert!(run.evidence.is_empty());
            assert!(!repository::run_dir(&f.runtime.files(), &run.id)?
                .join("model-render.png")
                .exists());
            continue;
        }
        let rendered = frame(&f, &run, &target.sha256, "light-neutral-v1")?;
        assert_eq!(rendered.dimensions(), dimensions);
        assert_eq!(rendered.get_pixel(0, 0), &Rgb([217, 223, 232]));
        let center = rendered.get_pixel(dimensions.0 / 2, dimensions.1 / 2).0;
        if opacity == 1.0 {
            assert!((20..45).contains(&center[0]), "{center:?}");
            assert!((25..50).contains(&center[1]), "{center:?}");
            assert!((30..60).contains(&center[2]), "{center:?}");
        } else {
            // A half-opacity dark material mixes with the stage; it is neither
            // opaque black nor trashed by premultiplying its color twice.
            assert!(
                center.into_iter().all(|c| (105..155).contains(&c)),
                "{center:?}"
            );
        }
    }
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_frozen_texture_keeps_four_authored_colors() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    let f = Fixture::new()?;
    fixture::textured(f.temp.path())?;
    let (mut run, target) = queue_version_at(
        &f,
        fixture::TEXTURE_MODEL,
        &[fixture::TEXTURE_MODEL, fixture::BUFFER, fixture::TEXTURE],
        "540p",
    )?;
    fs::remove_file(f.temp.path().join(fixture::TEXTURE_MODEL))?;
    fs::remove_file(f.temp.path().join(fixture::BUFFER))?;
    // Change live PNG after freeze: all four regions must still use its old colors.
    RgbImage::from_pixel(2, 2, Rgb([255, 255, 255])).save(f.temp.path().join(fixture::TEXTURE))?;
    execute(&f, &engine, &mut run);
    let rendered = frame(&f, &run, &target.sha256, "dark-neutral-v1")?;
    assert_eq!(rendered.get_pixel(0, 0), &Rgb([30, 35, 43]));
    for expected in [[21, 97, 221], [239, 218, 45], [129, 45, 173], [222, 50, 90]] {
        let matching = rendered
            .pixels()
            .filter(|pixel| {
                pixel
                    .0
                    .into_iter()
                    .zip(expected)
                    .all(|(a, b)| a.abs_diff(b) <= 6)
            })
            .count();
        assert!(matching > 1_000, "{expected:?}: observed {matching} pixels");
    }
    Ok(())
}
