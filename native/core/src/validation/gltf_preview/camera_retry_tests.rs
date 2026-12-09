use super::{tests::queue_version, CAMERA, OPPOSITE_CAMERA, RUNNER};
use crate::{
    object_catalog_test_fixture::Fixture,
    validation::{evidence, runner},
};
use anyhow::{Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder, RgbImage, Rgba, RgbaImage};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path, sync::atomic::AtomicBool};

const MODEL: &str = "one-sided-card.gltf";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Card {
    Front,
    Rear,
    TiltedRear,
    ReverseWinding,
    DoubleSidedRear,
    TransparentTexture,
    InvalidBounds,
}

fn model(card: Card) -> Result<Value> {
    let positions = [
        [-1.0_f32, -0.65, 0.0],
        [1.0, -0.65, 0.0],
        [1.0, 0.65, 0.0],
        [-1.0, 0.65, 0.0],
    ];
    let uv = [[0.0_f32, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]];
    let (indices, normal_z) = if card == Card::ReverseWinding {
        ([0_u16, 2, 1, 0, 3, 2], -1.0)
    } else {
        ([0_u16, 1, 2, 0, 2, 3], 1.0)
    };
    let normals = [[0.0_f32, 0.0, normal_z]; 4];
    let bytes: Vec<u8> = positions
        .into_iter()
        .chain(normals)
        .flatten()
        .chain(uv.into_iter().flatten())
        .flat_map(f32::to_le_bytes)
        .chain(indices.into_iter().flat_map(u16::to_le_bytes))
        .collect();
    let transparent = card == Card::TransparentTexture;
    let alpha = if transparent { 0 } else { 255 };
    let texture = RgbaImage::from_fn(16, 16, |x, _| {
        if x < 8 {
            Rgba([225, 40, 35, alpha])
        } else {
            Rgba([32, 199, 77, alpha])
        }
    });
    let mut png = vec![];
    PngEncoder::new(&mut png).write_image(&texture, 16, 16, ExtendedColorType::Rgba8)?;
    let mut node = json!({"mesh":0});
    match card {
        Card::Rear | Card::DoubleSidedRear | Card::TransparentTexture => {
            node["rotation"] = json!([0, 1, 0, 0]);
        }
        Card::TiltedRear => {
            node["rotation"] = json!([0, 0.9659258262890683, 0, 0.25881904510252074]);
        }
        Card::InvalidBounds => node["translation"] = json!([2_000_000, 0, 0]),
        _ => {}
    }
    Ok(json!({
        "asset":{"version":"2.0"}, "extensionsUsed":["KHR_materials_unlit"],
        "buffers":[{"byteLength":bytes.len(),
            "uri":format!("data:application/octet-stream;base64,{}", STANDARD.encode(bytes))}],
        "bufferViews":[
            {"buffer":0,"byteOffset":0,"byteLength":48,"target":34962},
            {"buffer":0,"byteOffset":48,"byteLength":48,"target":34962},
            {"buffer":0,"byteOffset":96,"byteLength":32,"target":34962},
            {"buffer":0,"byteOffset":128,"byteLength":12,"target":34963}
        ],
        "accessors":[
            {"bufferView":0,"componentType":5126,"count":4,"type":"VEC3","min":[-1,-0.65,0],"max":[1,0.65,0]},
            {"bufferView":1,"componentType":5126,"count":4,"type":"VEC3"},
            {"bufferView":2,"componentType":5126,"count":4,"type":"VEC2"},
            {"bufferView":3,"componentType":5123,"count":6,"type":"SCALAR"}
        ],
        "images":[{"uri":format!("data:image/png;base64,{}", STANDARD.encode(png))}],
        "textures":[{"source":0}],
        "materials":[{
            "doubleSided":card == Card::DoubleSidedRear,
            "alphaMode":if transparent {"BLEND"} else {"OPAQUE"},
            "pbrMetallicRoughness":{"baseColorTexture":{"index":0},"metallicFactor":0,"roughnessFactor":1},
            "extensions":{"KHR_materials_unlit":{}}
        }],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0,"NORMAL":1,"TEXCOORD_0":2},"indices":3,"material":0}]}],
        "nodes":[node],"scenes":[{"nodes":[0]}],"scene":0
    }))
}

fn render(engine: &Path, card: Card, expected: Result<&str, &str>) -> Result<Option<RgbImage>> {
    let fixture = Fixture::new()?;
    let path = fixture.temp.path().join(MODEL);
    let bytes = serde_json::to_vec(&model(card)?)?;
    let hash = format!("{:x}", Sha256::digest(&bytes));
    fs::write(&path, &bytes)?;
    let (mut run, target) = queue_version(&fixture, MODEL, &[MODEL])?;
    assert_eq!(target.sha256, hash);
    assert_eq!(run.snapshot[MODEL], hash);
    let snapshot_id = run.snapshot_id.clone();
    fs::remove_file(&path)?;
    let files = fixture.runtime.files();
    runner::execute(
        &files,
        engine,
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    assert_eq!(run.snapshot_id, snapshot_id);
    assert_eq!(fs::read(files.blob(&hash)?)?, bytes);
    assert!(run.confirmations.is_empty());
    let camera = match expected {
        Ok(camera) => camera,
        Err(error) => {
            assert_eq!(run.status, "failed", "{card:?}");
            assert!(
                run.error
                    .as_deref()
                    .is_some_and(|value| value.contains(error)),
                "{card:?}: {:?}",
                run.error
            );
            assert!(run.evidence.is_empty());
            return Ok(None);
        }
    };
    assert_eq!(run.status, "completed", "{card:?}: {:?}", run.error);
    assert_eq!(run.runner_version, RUNNER);
    assert_eq!(run.evidence.len(), 1);
    let frame = &run.evidence[0];
    assert_eq!(frame.state["cameraSource"], camera);
    assert_eq!(frame.state["sourceSha256"], hash);
    assert_eq!(frame.state["meshCount"], 1);
    evidence::validate_capture(&files, &run)?;
    let image = image::open(evidence::media_path(&files, &run, &frame.id)?)?.to_rgb8();
    assert_eq!(image.dimensions(), (960, 540));
    Ok(Some(image))
}

fn assert_texture_orientation(image: &RgbImage, red_on_left: bool) {
    let mut quadrants = [0; 4];
    for (x, _, pixel) in image.enumerate_pixels() {
        let [red, green, _] = pixel.0.map(u16::from);
        let side = usize::from(x >= image.width() / 2);
        if red > green + 40 {
            quadrants[side] += 1;
        } else if green > red + 40 {
            quadrants[side + 2] += 1;
        }
    }
    let red = usize::from(!red_on_left);
    let green = 1 - red;
    let pixels = image.width() * image.height();
    assert!(
        quadrants[red] > pixels / 7 && quadrants[2 + green] > pixels / 7,
        "{quadrants:?}"
    );
    assert!(
        quadrants[green] < pixels / 50 && quadrants[2 + red] < pixels / 50,
        "{quadrants:?}"
    );
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and an available graphical renderer"]
fn gltf_static_preview_real_recovers_one_sided_models_from_their_authored_front() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT")?;
    let engine = Path::new(&engine);
    for (card, camera, red_on_left) in [
        (Card::Front, CAMERA, true),
        (Card::Rear, OPPOSITE_CAMERA, true),
        (Card::TiltedRear, OPPOSITE_CAMERA, true),
        (Card::ReverseWinding, OPPOSITE_CAMERA, false),
        (Card::DoubleSidedRear, CAMERA, false),
    ] {
        let image = render(engine, card, Ok(camera))?.context("visible card")?;
        assert_texture_orientation(&image, red_on_left);
    }
    assert!(render(
        engine,
        Card::TransparentTexture,
        Err("PREVIEW_GLTF_EMPTY_FRAME")
    )?
    .is_none());
    assert!(render(
        engine,
        Card::InvalidBounds,
        Err("PREVIEW_GLTF_INVALID_BOUNDS")
    )?
    .is_none());
    Ok(())
}
