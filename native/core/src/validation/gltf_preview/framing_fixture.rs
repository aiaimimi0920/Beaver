//! Three authored shape families with small, contrasting end details.
use anyhow::Result;
use serde_json::{json, Value};

type Part = ([f32; 3], [f32; 3], usize);

pub(super) const WIDE: [Part; 4] = [
    ([-10.0, 0.0, 0.0], [10.0, 0.5, 0.7], 0),
    ([-9.9, 0.5, 0.0], [-8.2, 1.4, 0.7], 1),
    ([8.6, 0.5, 0.0], [9.9, 1.3, 0.9], 2),
    ([-1.1, 0.5, 0.0], [1.2, 1.0, 1.2], 3),
];
pub(super) const TALL: [Part; 4] = [
    ([-0.35, -10.0, 0.0], [0.35, 10.0, 0.7], 0),
    ([-0.9, 8.4, 0.0], [0.9, 9.8, 0.7], 1),
    ([-0.7, -9.8, 0.0], [0.7, -8.2, 0.8], 2),
    ([-0.6, -1.0, 0.0], [0.6, 1.0, 1.2], 3),
];
pub(super) const COMPACT: [Part; 4] = [
    ([-1.4, -1.1, 0.0], [1.4, 1.1, 1.1], 0),
    ([-1.7, 0.4, 0.5], [-0.7, 1.2, 1.5], 1),
    ([0.7, -1.3, 0.0], [1.4, -0.1, 1.3], 2),
    ([-0.6, -0.4, 1.1], [0.6, 0.4, 1.7], 3),
];

const COLORS: [[f32; 4]; 4] = [
    [0.05, 0.24, 0.49, 1.0],
    [0.92, 0.23, 0.08, 1.0],
    [0.93, 0.70, 0.04, 1.0],
    [0.08, 0.68, 0.44, 1.0],
];
const INDICES: [u16; 36] = [
    4, 5, 6, 4, 6, 7, 3, 2, 1, 3, 1, 0, 0, 1, 5, 0, 5, 4, 7, 6, 2, 7, 2, 3, 4, 7, 3, 4, 3, 0, 1, 2,
    6, 1, 6, 5,
];

pub(super) fn glb(parts: &[Part]) -> Result<Vec<u8>> {
    let mut payload = Vec::new();
    let mut views = Vec::new();
    let mut accessors = Vec::new();
    let mut meshes = Vec::new();
    let mut nodes = Vec::new();
    for (i, &([x0, y0, z0], [x1, y1, z1], material)) in parts.iter().enumerate() {
        let offset = payload.len();
        let vertices = [
            [x0, y0, z0],
            [x1, y0, z0],
            [x1, y1, z0],
            [x0, y1, z0],
            [x0, y0, z1],
            [x1, y0, z1],
            [x1, y1, z1],
            [x0, y1, z1],
        ];
        payload.extend(vertices.into_iter().flatten().flat_map(f32::to_le_bytes));
        views.push(json!({"buffer":0,"byteOffset":offset,"byteLength":payload.len()-offset,"target":34962}));
        let offset = payload.len();
        payload.extend(INDICES.into_iter().flat_map(u16::to_le_bytes));
        views.push(json!({"buffer":0,"byteOffset":offset,"byteLength":payload.len()-offset,"target":34963}));
        accessors.push(
            json!({"bufferView":2*i,"componentType":5126,"count":8,"type":"VEC3",
            "min":[x0,y0,z0],"max":[x1,y1,z1]}),
        );
        accessors.push(
            json!({"bufferView":2*i+1,"componentType":5123,"count":INDICES.len(),"type":"SCALAR"}),
        );
        meshes.push(json!({"primitives":[{"attributes":{"POSITION":2*i},"indices":2*i+1,"material":material,"mode":4}]}));
        nodes.push(json!({"mesh":i,"translation":[32,-10,-5]}));
    }
    let materials: Vec<Value> = COLORS
        .iter()
        .map(|color| {
            json!({
                "doubleSided":true,"pbrMetallicRoughness":{"baseColorFactor":color},
                "extensions":{"KHR_materials_unlit":{}}
            })
        })
        .collect();
    let mut document = serde_json::to_vec(&json!({
        "asset":{"version":"2.0"},"extensionsUsed":["KHR_materials_unlit"],
        "buffers":[{"byteLength":payload.len()}],"bufferViews":views,"accessors":accessors,
        "materials":materials,"meshes":meshes,"nodes":nodes,
        "scenes":[{"nodes":(0..parts.len()).collect::<Vec<_>>() }],"scene":0
    }))?;
    document.resize((document.len() + 3) & !3, b' ');
    let mut glb = b"glTF".to_vec();
    glb.extend(2u32.to_le_bytes());
    glb.extend(((28 + document.len() + payload.len()) as u32).to_le_bytes());
    glb.extend((document.len() as u32).to_le_bytes());
    glb.extend(b"JSON");
    glb.extend(document);
    glb.extend((payload.len() as u32).to_le_bytes());
    glb.extend(b"BIN\0");
    glb.extend(payload);
    Ok(glb)
}

#[derive(Clone, Copy, Debug)]
pub(super) enum MorphPose {
    Baked,
    MeshDefault,
    NodeOverride,
    Rest,
    ExplicitRest,
    Paired,
    PairedBaked,
    OutOfEnvelope,
}

pub(super) fn morph_glb(pose: MorphPose) -> Result<Vec<u8>> {
    use MorphPose::*;
    let baked = matches!(pose, Baked | PairedBaked);
    let paired = matches!(pose, Paired | PairedBaked);
    let mesh_default = match pose {
        MeshDefault | ExplicitRest | Paired => 1.0,
        OutOfEnvelope => 2.0,
        _ => 0.0,
    };
    let mut bytes = Vec::new();
    let mut views = Vec::new();
    let mut accessors = Vec::new();
    let mut coordinates = |positions: [[f32; 3]; 3]| {
        let offset = bytes.len();
        bytes.extend(
            positions
                .iter()
                .flatten()
                .flat_map(|value| value.to_le_bytes()),
        );
        views.push(json!({"buffer":0,"byteOffset":offset,"byteLength":36,"target":34962}));
        let min: Vec<_> = (0..3)
            .map(|axis| positions.iter().map(|p| p[axis]).reduce(f32::min).unwrap())
            .collect();
        let max: Vec<_> = (0..3)
            .map(|axis| positions.iter().map(|p| p[axis]).reduce(f32::max).unwrap())
            .collect();
        accessors.push(json!({
            "bufferView":views.len()-1,"componentType":5126,"count":3,"type":"VEC3",
            "min":min,"max":max
        }));
        accessors.len() - 1
    };
    let anchor = coordinates([[-1.6, -0.32, 0.0], [-0.7, -0.32, 0.0], [-1.15, 0.29, 0.0]]);
    let rest = [[0.1, -0.45, 0.0], [1.1, -0.45, 0.0], [0.58, 0.55, 0.0]];
    let red = coordinates(if baked {
        rest.map(|[x, y, z]| [x + 3.0, y, z])
    } else {
        rest
    });
    let mut meshes = vec![json!({"primitives":[{"attributes":{"POSITION":anchor},"material":0}]})];
    let mut target = json!({"primitives":[{"attributes":{"POSITION":red},"material":1}]});
    if !baked {
        let deltas = coordinates([[3.0, 0.0, 0.0]; 3]);
        target["primitives"][0]["targets"] = json!([{"POSITION":deltas}]);
        target["weights"] = json!([mesh_default]);
    }
    meshes.push(target);
    let mut target_node = json!({"name":"Deformation","mesh":1});
    if matches!(pose, NodeOverride | ExplicitRest) {
        target_node["weights"] = json!([if matches!(pose, NodeOverride) {
            1.0
        } else {
            0.0
        }]);
    }
    let mut nodes = vec![json!({"name":"Anchor","mesh":0}), target_node];
    if paired {
        let mut rest_node = json!({"name":"Deformation","mesh":1,"translation":[-2.3,0.54,0.1]});
        if baked {
            let ordinary = coordinates(rest);
            rest_node["mesh"] = json!(2);
            meshes.push(json!({"primitives":[{"attributes":{"POSITION":ordinary},"material":1}]}));
        } else {
            rest_node["weights"] = json!([0.0]);
        }
        nodes.push(rest_node);
    }
    let materials: Vec<_> = [[0.02,1.0,0.05,1.0], [1.0,0.02,0.03,1.0]]
        .into_iter().map(|color| json!({
            "doubleSided":true,"pbrMetallicRoughness":{"baseColorFactor":color,"metallicFactor":0}
        })).collect();
    let mut document = serde_json::to_vec(&json!({
        "asset":{"version":"2.0"}, "scene":0, "scenes":[{"nodes":(0..nodes.len()).collect::<Vec<_>>() }],
        "buffers":[{"byteLength":bytes.len()}],"bufferViews":views,"accessors":accessors,
        "nodes":nodes,"meshes":meshes,"materials":materials
    }))?;
    document.resize((document.len() + 3) & !3, b' ');
    let mut glb = b"glTF".to_vec();
    glb.extend(2u32.to_le_bytes());
    glb.extend(((28 + document.len() + bytes.len()) as u32).to_le_bytes());
    glb.extend((document.len() as u32).to_le_bytes());
    glb.extend(b"JSON");
    glb.extend(document);
    glb.extend((bytes.len() as u32).to_le_bytes());
    glb.extend(b"BIN\0");
    glb.extend(bytes);
    Ok(glb)
}
