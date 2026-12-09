//! Best-effort portability notes for verified, standard glTF geometry.
use crate::{
    files::{linked, safe_path},
    object_run_recovery::candidate::publication::relative_model_resource,
    object_version_manifest::{VersionFile, VersionManifest},
};
use serde::{de::IgnoredAny, Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    fs::{self, File},
    io::Read,
    path::Path,
};

const MAX_MODEL_BYTES: u64 = 4 * 1024 * 1024;
const MAX_SCAN_BYTES: u64 = 16 * 1024 * 1024;
const MAX_MODELS: usize = 16;
const MAX_NOTES: usize = 16;

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Note {
    model_path: String,
    buffer_path: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Model {
    asset: Asset,
    #[serde(default)]
    extensions_required: Vec<IgnoredAny>,
    #[serde(default)]
    meshes: Vec<Mesh>,
    #[serde(default)]
    accessors: Vec<Accessor>,
    #[serde(default)]
    buffer_views: Vec<BufferView>,
    #[serde(default)]
    buffers: Vec<Buffer>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Asset {
    version: String,
    min_version: Option<String>,
}

#[derive(Deserialize)]
struct Mesh {
    primitives: Vec<Primitive>,
}

#[derive(Deserialize)]
struct Primitive {
    attributes: Attributes,
    extensions: Option<IgnoredAny>,
}

#[derive(Deserialize)]
struct Attributes {
    #[serde(rename = "POSITION")]
    position: Option<usize>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Accessor {
    buffer_view: Option<usize>,
    sparse: Option<IgnoredAny>,
    component_type: u32,
    #[serde(rename = "type")]
    kind: String,
    count: u64,
}

#[derive(Deserialize)]
struct BufferView {
    buffer: usize,
    extensions: Option<IgnoredAny>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Buffer {
    uri: Option<String>,
    byte_length: u64,
}

impl Model {
    fn position_uri(&self, primitive: &Primitive) -> Option<&str> {
        if primitive.extensions.is_some() {
            return None;
        }
        let accessor = self.accessors.get(primitive.attributes.position?)?;
        if accessor.sparse.is_some()
            || accessor.component_type != 5126
            || accessor.kind != "VEC3"
            || accessor.count == 0
        {
            return None;
        }
        let view = self.buffer_views.get(accessor.buffer_view?)?;
        if view.extensions.is_some() {
            return None;
        }
        let buffer = self.buffers.get(view.buffer)?;
        if buffer.byte_length == 0 {
            return None;
        }
        buffer.uri.as_deref()
    }
}

fn position_paths(bytes: &[u8], model_path: &str) -> BTreeSet<String> {
    let json = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(bytes);
    let Ok(model) = serde_json::from_slice::<Model>(json) else {
        return BTreeSet::new();
    };
    if model.asset.version != "2.0"
        || !matches!(model.asset.min_version.as_deref(), None | Some("2.0"))
        || !model.extensions_required.is_empty()
    {
        return BTreeSet::new();
    }
    model
        .meshes
        .iter()
        .flat_map(|mesh| &mesh.primitives)
        .filter_map(|primitive| model.position_uri(primitive))
        .filter(|uri| !uri.contains(['?', '#']))
        .filter_map(|uri| relative_model_resource(model_path, uri).ok().flatten())
        .filter(|path| !path.contains('%'))
        .collect()
}

fn read_verified_model(root: &Path, file: &VersionFile) -> Option<Vec<u8>> {
    let blob = safe_path(root, &format!(".beaver/content/blobs/{}", file.sha256)).ok()?;
    let metadata = fs::symlink_metadata(&blob).ok()?;
    if linked(&metadata) || !metadata.is_file() || metadata.len() != file.bytes {
        return None;
    }
    let mut bytes = vec![];
    File::open(blob)
        .ok()?
        .take(file.bytes + 1)
        .read_to_end(&mut bytes)
        .ok()?;
    (bytes.len() as u64 == file.bytes && format!("{:x}", Sha256::digest(&bytes)) == file.sha256)
        .then_some(bytes)
}

/// Do not inspect the source workspace or target paths, only selected frozen blobs.
pub(super) fn collect(
    root: &Path,
    versions: &[VersionManifest],
    object_id: &str,
    version_id: &str,
) -> Vec<Note> {
    let Some(selected) = versions
        .iter()
        .find(|version| version.object_id == object_id && version.version_id == version_id)
    else {
        return Vec::new();
    };
    let mut models = selected
        .files
        .iter()
        .filter(|file| {
            (1..=MAX_MODEL_BYTES).contains(&file.bytes)
                && Path::new(&file.path)
                    .extension()
                    .is_some_and(|ext| ext.eq_ignore_ascii_case("gltf"))
        })
        .take(MAX_MODELS)
        .peekable();
    if models.peek().is_none() {
        return Vec::new();
    }
    // A case alias is inconclusive; the recipient might resolve it.
    let paths: BTreeSet<_> = versions
        .iter()
        .flat_map(|version| &version.files)
        .map(|file| file.path.to_lowercase())
        .collect();
    let mut remaining = MAX_SCAN_BYTES;
    let mut notes = Vec::new();
    for file in models {
        let Some(left) = remaining.checked_sub(file.bytes) else {
            break;
        };
        remaining = left;
        let Some(bytes) = read_verified_model(root, file) else {
            continue;
        };
        for buffer_path in position_paths(&bytes, &file.path) {
            if !paths.contains(&buffer_path.to_lowercase()) {
                notes.push(Note {
                    model_path: file.path.clone(),
                    buffer_path,
                });
                if notes.len() == MAX_NOTES {
                    return notes;
                }
            }
        }
    }
    notes
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn only_clear_local_standard_position_buffers_produce_paths() {
        let model = json!({
            "asset":{"version":"2.0"},
            "meshes":[{"primitives":[{"attributes":{"POSITION":0}}]}],
            "accessors":[{"bufferView":0,"componentType":5126,"type":"VEC3","count":3}],
            "bufferViews":[{"buffer":0}],
            "buffers":[{"uri":"../shared/coat%20geometry.bin","byteLength":36}]
        });
        let paths = |value: &serde_json::Value| {
            position_paths(&serde_json::to_vec(value).unwrap(), "models/hero.gltf")
        };
        assert_eq!(
            paths(&model),
            BTreeSet::from(["shared/coat geometry.bin".into()])
        );
        for (path, replacement) in [
            (
                "/buffers/0/uri",
                json!("data:application/octet-stream;base64,AAA="),
            ),
            ("/buffers/0/uri", json!("https://example.invalid/coat.bin")),
            (
                "/meshes/0/primitives/0/extensions",
                json!({"KHR_draco_mesh_compression":{}}),
            ),
            (
                "/bufferViews/0/extensions",
                json!({"EXT_meshopt_compression":{}}),
            ),
            ("/accessors/0/sparse", json!({})),
            ("/asset/version", json!("1.0")),
            ("/asset/minVersion", json!("2.1")),
        ] {
            let mut unfamiliar = model.clone();
            let (parent, key) = path.rsplit_once('/').unwrap();
            unfamiliar.pointer_mut(parent).unwrap()[key] = replacement;
            assert!(paths(&unfamiliar).is_empty(), "{path}");
        }
        let mut required = model;
        required["extensionsRequired"] = json!(["CUSTOM_required_extension"]);
        assert!(paths(&required).is_empty());
    }
}
