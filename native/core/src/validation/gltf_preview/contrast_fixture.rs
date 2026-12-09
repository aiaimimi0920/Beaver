//! Authored front-facing geometry and unlit materials with optional texture.
use anyhow::Result;
use image::{Rgb, RgbImage};
use serde_json::{json, Value};
use std::{fs, path::Path};

pub(super) const TEXTURE_MODEL: &str = "texture.gltf";
pub(super) const BUFFER: &str = "tiles/mesh.bin";
pub(super) const TEXTURE: &str = "tiles/checker.png";

fn quad() -> Vec<u8> {
    let positions = [
        -1.0_f32, -0.6, 0.0, 1.0, -0.6, 0.0, 1.0, 0.6, 0.0, -1.0, 0.6, 0.0,
    ];
    let uv = [0.0_f32, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0];
    positions
        .into_iter()
        .chain(uv)
        .flat_map(f32::to_le_bytes)
        .chain(
            [0_u16, 1, 2, 0, 2, 3]
                .into_iter()
                .flat_map(u16::to_le_bytes),
        )
        .collect()
}

fn document(pbr: Value, alpha_mode: &str) -> Value {
    json!({
        "asset":{"version":"2.0"},
        "extensionsUsed":["KHR_materials_unlit"],
        "buffers":[{"byteLength":92}],
        "bufferViews":[
            {"buffer":0,"byteOffset":0,"byteLength":48,"target":34962},
            {"buffer":0,"byteOffset":48,"byteLength":32,"target":34962},
            {"buffer":0,"byteOffset":80,"byteLength":12,"target":34963}
        ],
        "accessors":[
            {"bufferView":0,"componentType":5126,"count":4,"type":"VEC3",
                "min":[-1.0,-0.6,0.0],"max":[1.0,0.6,0.0]},
            {"bufferView":1,"componentType":5126,"count":4,"type":"VEC2"},
            {"bufferView":2,"componentType":5123,"count":6,"type":"SCALAR"}
        ],
        "materials":[{"doubleSided":true,"alphaMode":alpha_mode,
            "pbrMetallicRoughness":pbr,"extensions":{"KHR_materials_unlit":{}}}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0,"TEXCOORD_0":1},
            "indices":2,"material":0}]}],
        "nodes":[{"mesh":0,"translation":[-9,8,3]}],
        "scenes":[{"nodes":[0]}],"scene":0
    })
}

pub(super) fn low_contrast_glb(opacity: f64) -> Result<Vec<u8>> {
    let channel = |c: u8| ((f64::from(c) / 255.0 + 0.055) / 1.055).powf(2.4);
    let material = json!({"baseColorFactor":[channel(30),channel(35),channel(43),opacity]});
    let mut data = serde_json::to_vec(&document(
        material,
        if opacity == 1.0 { "OPAQUE" } else { "BLEND" },
    ))?;
    while data.len() % 4 != 0 {
        data.push(b' ');
    }
    let buffer = quad();
    let mut output = b"glTF".to_vec();
    output.extend(2_u32.to_le_bytes());
    output.extend(((28 + data.len() + buffer.len()) as u32).to_le_bytes());
    output.extend((data.len() as u32).to_le_bytes());
    output.extend(b"JSON");
    output.extend(data);
    output.extend((buffer.len() as u32).to_le_bytes());
    output.extend(b"BIN\0");
    output.extend(buffer);
    Ok(output)
}

pub(super) fn textured(root: &Path) -> Result<()> {
    let mut model = document(json!({"baseColorTexture":{"index":0}}), "OPAQUE");
    model["buffers"][0]["uri"] = json!(BUFFER);
    model["images"] = json!([{"uri":TEXTURE}]);
    model["samplers"] = json!([{"magFilter":9728,"minFilter":9728}]);
    model["textures"] = json!([{"sampler":0,"source":0}]);
    fs::create_dir(root.join("tiles"))?;
    fs::write(root.join(TEXTURE_MODEL), serde_json::to_vec(&model)?)?;
    fs::write(root.join(BUFFER), quad())?;
    let colors = [
        Rgb([21, 97, 221]),
        Rgb([239, 218, 45]),
        Rgb([129, 45, 173]),
        Rgb([222, 50, 90]),
    ];
    RgbImage::from_fn(2, 2, |x, y| colors[(y * 2 + x) as usize]).save(root.join(TEXTURE))?;
    Ok(())
}
