use super::{tests::queue_version, CAMERA, RUNNER};
use crate::{
    object_catalog_test_fixture::Fixture,
    validation::{evidence, runner},
};
use anyhow::{Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use image::{RgbImage, Rgba, RgbaImage};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path, sync::atomic::AtomicBool};

const MODEL: &str = "materials.gltf";
const TEXTURE: &str = "helper.png";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Scene {
    Subject,
    WithTransparent,
    WithTranslucent,
    WithOpaque,
    MixedSurfaces,
    VisibleChild,
    TexturedHelper,
    OnlyTransparent,
    BeyondOriginalRange,
    ZeroAlphaCutout,
    AtCutoff,
    ZeroCutoff,
    OnlyCutout,
    CutoutBeyondOriginalRange,
    MixedCutout,
    TexturedCutout,
}

fn model(scene: Scene) -> Value {
    let positions = [
        [-1.0_f32, -0.65, 0.0],
        [1.0, -0.65, 0.0],
        [1.0, 0.65, 0.0],
        [-1.0, 0.65, 0.0],
    ];
    let mut bytes: Vec<u8> = positions
        .into_iter()
        .chain(positions.map(|[x, y, z]| [x + 25.0, y, z]))
        .flatten()
        .flat_map(f32::to_le_bytes)
        .chain(
            [0_u16, 1, 2, 0, 2, 3]
                .into_iter()
                .flat_map(u16::to_le_bytes),
        )
        .collect();
    let uv = [0.0_f32, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0];
    bytes.extend(uv.into_iter().flat_map(f32::to_le_bytes));
    let material = |color: [f32; 4], mode: &str| {
        json!({
            "doubleSided":true, "alphaMode":mode,
            "pbrMetallicRoughness":{"baseColorFactor":color},
            "extensions":{"KHR_materials_unlit":{}}
        })
    };
    let mode = match scene {
        Scene::WithOpaque => "OPAQUE",
        Scene::ZeroAlphaCutout
        | Scene::AtCutoff
        | Scene::ZeroCutoff
        | Scene::OnlyCutout
        | Scene::CutoutBeyondOriginalRange
        | Scene::MixedCutout
        | Scene::TexturedCutout => "MASK",
        _ => "BLEND",
    };
    let alpha = match scene {
        Scene::WithTranslucent | Scene::AtCutoff => 0.5,
        Scene::TexturedCutout => 1.0,
        _ => 0.0,
    };
    let mut model = json!({
        "asset":{"version":"2.0"}, "extensionsUsed":["KHR_materials_unlit"],
        "buffers":[{"byteLength":bytes.len(),
            "uri":format!("data:application/octet-stream;base64,{}", STANDARD.encode(bytes))}],
        "bufferViews":[
            {"buffer":0,"byteOffset":0,"byteLength":48,"target":34962},
            {"buffer":0,"byteOffset":48,"byteLength":48,"target":34962},
            {"buffer":0,"byteOffset":96,"byteLength":12,"target":34963},
            {"buffer":0,"byteOffset":108,"byteLength":32,"target":34962}
        ],
        "accessors":[
            {"bufferView":0,"componentType":5126,"count":4,"type":"VEC3","min":[-1,-0.65,0],"max":[1,0.65,0]},
            {"bufferView":1,"componentType":5126,"count":4,"type":"VEC3","min":[24,-0.65,0],"max":[26,0.65,0]},
            {"bufferView":2,"componentType":5123,"count":6,"type":"SCALAR"},
            {"bufferView":3,"componentType":5126,"count":4,"type":"VEC2"}
        ],
        "materials":[material([0.04,0.72,0.09,1.0],"OPAQUE"),material([0.75,0.05,0.16,alpha],mode)],
        "meshes":[
            {"primitives":[{"attributes":{"POSITION":0},"indices":2,"material":0}]},
            {"primitives":[{"attributes":{"POSITION":0},"indices":2,"material":1}]}
        ],
        "nodes":[{"mesh":0},{"mesh":1,"translation":[25,0,0]}],
        "scenes":[{"nodes":[0,1]}], "scene":0
    });
    match scene {
        Scene::Subject => model["scenes"][0]["nodes"] = json!([0]),
        Scene::OnlyTransparent | Scene::OnlyCutout => model["scenes"][0]["nodes"] = json!([1]),
        Scene::MixedSurfaces | Scene::MixedCutout => {
            model["scenes"][0]["nodes"] = json!([0]);
            model["meshes"][0]["primitives"]
                .as_array_mut()
                .expect("fixture primitives")
                .push(json!({"attributes":{"POSITION":1},"indices":2,"material":1}));
        }
        Scene::VisibleChild => {
            model["scenes"][0]["nodes"] = json!([1]);
            model["nodes"][1]["children"] = json!([0]);
            model["nodes"][0]["translation"] = json!([-25, 0, 0]);
        }
        Scene::TexturedHelper | Scene::TexturedCutout => {
            model["images"] = json!([{"uri":TEXTURE}]);
            model["textures"] = json!([{"source":0}]);
            model["materials"][1]["pbrMetallicRoughness"]["baseColorTexture"] = json!({"index":0});
            model["meshes"][1]["primitives"][0]["attributes"]["TEXCOORD_0"] = json!(3);
        }
        Scene::BeyondOriginalRange | Scene::CutoutBeyondOriginalRange => {
            model["nodes"][1]["translation"] = json!([2_000_000, 0, 0]);
        }
        Scene::ZeroCutoff => model["materials"][1]["alphaCutoff"] = json!(0.0),
        _ => (),
    }
    model
}

fn render(engine: &Path, scene: Scene) -> Result<Option<(RgbImage, u64)>> {
    let fixture = Fixture::new()?;
    let root = fixture.temp.path();
    let bytes = serde_json::to_vec(&model(scene))?;
    let hash = format!("{:x}", Sha256::digest(&bytes));
    fs::write(root.join(MODEL), &bytes)?;
    let mut paths = vec![MODEL];
    let textured = matches!(scene, Scene::TexturedHelper | Scene::TexturedCutout);
    if textured {
        let pixel = if scene == Scene::TexturedCutout {
            [240, 15, 20, 255]
        } else {
            [170, 10, 200, 255]
        };
        RgbaImage::from_pixel(1, 1, Rgba(pixel)).save(root.join(TEXTURE))?;
        paths.push(TEXTURE);
    }
    let (mut run, target) = queue_version(&fixture, MODEL, &paths)?;
    assert_eq!(target.sha256, hash);
    fs::remove_file(root.join(MODEL))?;
    if textured {
        fs::remove_file(root.join(TEXTURE))?;
    }
    let files = fixture.runtime.files();
    runner::execute(
        &files,
        engine,
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    assert_eq!(fs::read(files.blob(&hash)?)?, bytes);
    assert!(run.confirmations.is_empty());
    if matches!(
        scene,
        Scene::OnlyTransparent
            | Scene::OnlyCutout
            | Scene::BeyondOriginalRange
            | Scene::CutoutBeyondOriginalRange
    ) {
        let reason = if matches!(scene, Scene::OnlyTransparent | Scene::OnlyCutout) {
            "EMPTY_FRAME"
        } else {
            "INVALID_BOUNDS"
        };
        assert_eq!(run.status, "failed");
        assert!(
            run.error
                .as_deref()
                .is_some_and(|error| error.contains(reason)),
            "{:?}",
            run.error
        );
        assert!(run.evidence.is_empty());
        return Ok(None);
    }
    assert_eq!(run.status, "completed", "{scene:?}: {:?}", run.error);
    assert_eq!(run.runner_version, RUNNER);
    assert_eq!(run.evidence.len(), 1);
    let frame = &run.evidence[0];
    assert_eq!(frame.state["cameraSource"], CAMERA);
    assert_eq!(frame.state["sourceSha256"], hash);
    evidence::validate_capture(&files, &run)?;
    let image = image::open(evidence::media_path(&files, &run, &frame.id)?)?.to_rgb8();
    Ok(Some((
        image,
        frame.state["meshCount"].as_u64().context("mesh count")?,
    )))
}

fn colors(image: &RgbImage) -> (u32, usize) {
    let (mut min, mut max, mut red) = (image.width(), 0, 0);
    for (x, _, pixel) in image.enumerate_pixels() {
        let [r, g, b] = pixel.0.map(u16::from);
        if g > r + 25 && g > b + 25 {
            min = min.min(x);
            max = max.max(x + 1);
        } else if r > g + 25 && r > b + 25 {
            red += 1;
        }
    }
    (max.saturating_sub(min), red)
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_frames_subject_without_invisible_helpers() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    let engine = Path::new(&engine);
    let (reference, _) = render(engine, Scene::Subject)?.context("subject frame")?;
    assert!(colors(&reference).0 > reference.width() / 2);
    for scene in [Scene::WithTransparent, Scene::VisibleChild] {
        let (image, count) = render(engine, scene)?.context("visible subject")?;
        assert_eq!(count, 1);
        assert!(image.as_raw() == reference.as_raw(), "{scene:?}");
    }
    for scene in [
        Scene::WithTranslucent,
        Scene::WithOpaque,
        Scene::MixedSurfaces,
        Scene::TexturedHelper,
    ] {
        let (image, count) = render(engine, scene)?.context("retained framing")?;
        let (green_span, red) = colors(&image);
        assert!(
            green_span > 0 && green_span < image.width() / 4,
            "{scene:?}"
        );
        assert_eq!(count, if scene == Scene::MixedSurfaces { 1 } else { 2 });
        assert_eq!(
            red > 0,
            matches!(scene, Scene::WithTranslucent | Scene::WithOpaque)
        );
    }
    assert!(render(engine, Scene::OnlyTransparent)?.is_none());
    assert!(render(engine, Scene::BeyondOriginalRange)?.is_none());
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_frames_subject_without_zero_alpha_cutout() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    let engine = Path::new(&engine);
    let (reference, _) = render(engine, Scene::Subject)?.context("subject frame")?;
    let (cutout, count) = render(engine, Scene::ZeroAlphaCutout)?.context("cutout frame")?;
    assert_eq!(count, 1);
    assert_eq!(cutout.as_raw(), reference.as_raw());

    for scene in [Scene::AtCutoff, Scene::ZeroCutoff, Scene::TexturedCutout] {
        let (image, count) = render(engine, scene)?.context("visible part of cutout")?;
        let (span, red_pixels) = colors(&image);
        assert_eq!(count, 2, "{scene:?}");
        assert!(span > 0 && span < image.width() / 4, "{scene:?}");
        assert!(red_pixels > 0, "{scene:?}");
    }
    let (mixed, count) = render(engine, Scene::MixedCutout)?.context("mixed cutout surfaces")?;
    let (span, red_pixels) = colors(&mixed);
    assert_eq!(count, 1);
    assert!(span > 0 && span < mixed.width() / 4);
    assert_eq!(red_pixels, 0);
    assert!(render(engine, Scene::OnlyCutout)?.is_none());
    assert!(render(engine, Scene::CutoutBeyondOriginalRange)?.is_none());
    Ok(())
}
