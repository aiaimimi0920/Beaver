//! Stage only a standard model and its exact, frozen local resources.
use super::is_model_path;
use crate::{
    files::{copy_with_digest, linked, safe_path, Files, Snapshot},
    object_run_recovery::candidate::publication::{
        inspect_preview_glb, relative_model_resource, GltfModelDocument,
    },
    object_version_manifest::valid_asset_path,
};
use anyhow::{ensure, Context, Result};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    fs::{self, File},
    io::{self, Read},
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};

const MAX_MANIFEST: u64 = 16 * 1024 * 1024;
const MAX_STAGED: u64 = 128 * 1024 * 1024;
const MAX_SIDECARS: usize = 256;
const EXTENSIONS: &[&str] = &[
    "KHR_materials_clearcoat",
    "KHR_materials_emissive_strength",
    "KHR_materials_ior",
    "KHR_materials_sheen",
    "KHR_materials_specular",
    "KHR_materials_transmission",
    "KHR_materials_unlit",
    "KHR_materials_variants",
    "KHR_materials_volume",
    "KHR_lights_punctual",
    "KHR_texture_transform",
];

pub(super) struct Staged {
    pub path: String,
    pub sha256: String,
}

struct ReadStage<'a> {
    file: File,
    cancelled: &'a AtomicBool,
    deadline: Instant,
}

impl Read for ReadStage<'_> {
    fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
        if self.cancelled.load(Ordering::Relaxed) || Instant::now() >= self.deadline {
            return Err(io::Error::other(
                "PREVIEW_GLTF_STAGE_CANCELLED_OR_TIMED_OUT",
            ));
        }
        self.file.read(data)
    }
}

fn staged_file(
    files: &Files,
    snapshot: &Snapshot,
    input: &Path,
    path: &str,
    remaining: &mut u64,
    cancelled: &AtomicBool,
    deadline: Instant,
) -> Result<(PathBuf, u64)> {
    let hash = snapshot.get(path).with_context(|| {
        format!(
            "PREVIEW_GLTF_DEPENDENCY_NOT_FROZEN: {path} 不在所选快照中。请把模型和依赖一起冻结。"
        )
    })?;
    let blob = files.blob(hash)?;
    let metadata = fs::symlink_metadata(&blob)
        .with_context(|| format!("PREVIEW_GLTF_BLOB_UNREADABLE: {path}"))?;
    ensure!(
        metadata.is_file() && !linked(&metadata) && metadata.len() <= *remaining,
        "PREVIEW_GLTF_SOURCE_LIMIT: {path} 不是普通文件或超过 128 MiB 预览总上限"
    );
    let destination = safe_path(input, path)?;
    fs::create_dir_all(destination.parent().context("PREVIEW_GLTF_PATH")?)?;
    let mut source = ReadStage {
        file: File::open(blob)?,
        cancelled,
        deadline,
    };
    let (bytes, actual) = copy_with_digest(
        &mut source,
        &mut File::create(&destination)?,
        Some(*remaining),
    )?;
    ensure!(actual == *hash, "PREVIEW_GLTF_BLOB_CHANGED: {path}");
    *remaining -= bytes;
    Ok((destination, bytes))
}

fn audit_extensions(value: &Value) -> Result<()> {
    match value {
        Value::Array(values) => values.iter().try_for_each(audit_extensions),
        Value::Object(object) => {
            for (key, value) in object {
                match key.as_str() {
                    "extensions" => {
                        for (name, data) in value
                            .as_object()
                            .context("PREVIEW_GLTF_EXTENSION_INVALID")?
                        {
                            ensure!(
                                EXTENSIONS.contains(&name.as_str()),
                                "PREVIEW_GLTF_EXTENSION_UNSUPPORTED: {name}"
                            );
                            audit_extensions(data)?;
                        }
                    }
                    "extensionsUsed" | "extensionsRequired" => {
                        for name in value.as_array().context("PREVIEW_GLTF_EXTENSION_INVALID")? {
                            let name = name.as_str().context("PREVIEW_GLTF_EXTENSION_INVALID")?;
                            ensure!(
                                EXTENSIONS.contains(&name),
                                "PREVIEW_GLTF_EXTENSION_UNSUPPORTED: {name}"
                            );
                        }
                    }
                    "extras" => {} // The engine does not interpret app-specific extras as dependencies.
                    _ => audit_extensions(value)?,
                }
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

fn audit_manifest(json: &[u8]) -> Result<()> {
    let value: Value = serde_json::from_slice(json).context("PREVIEW_GLTF_MANIFEST_INVALID")?;
    ensure!(
        value["asset"]["version"] == "2.0"
            && value["asset"]["minVersion"]
                .as_str()
                .is_none_or(|v| matches!(v, "2.0" | "1.0")),
        "PREVIEW_GLTF_VERSION_UNSUPPORTED: 静态预览支持 glTF 2.0"
    );
    for (field, limit) in [
        ("nodes", 4096),
        ("meshes", 512),
        ("accessors", 8192),
        ("images", 256),
    ] {
        let total = value[field].as_array().map_or(0, Vec::len);
        ensure!(total <= limit, "PREVIEW_GLTF_MANIFEST_LIMIT: {field}");
    }
    for accessor in value["accessors"].as_array().into_iter().flatten() {
        let valid_count = accessor["count"]
            .as_u64()
            .is_some_and(|count| (1..=4_000_000).contains(&count));
        ensure!(
            valid_count,
            "PREVIEW_GLTF_ACCESSOR_LIMIT: 顶点或索引数量超过预览上限"
        );
    }
    for image in value["images"].as_array().into_iter().flatten() {
        ensure!(
            image["mimeType"].is_null()
                || matches!(
                    image["mimeType"].as_str(),
                    Some("image/png" | "image/jpeg" | "image/webp")
                ),
            "PREVIEW_GLTF_IMAGE_TYPE_UNSUPPORTED: 预览支持 PNG/JPEG/WebP 贴图"
        );
    }
    audit_extensions(&value)
}

fn document(path: &Path, binary: bool) -> Result<GltfModelDocument> {
    if binary {
        return inspect_preview_glb(path, audit_manifest)?
            .context("PREVIEW_GLTF_MANIFEST_LIMIT: JSON 超过 16 MiB");
    }
    let mut bytes = vec![];
    File::open(path)?
        .take(MAX_MANIFEST + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() as u64 <= MAX_MANIFEST,
        "PREVIEW_GLTF_MANIFEST_LIMIT: JSON 超过 16 MiB"
    );
    // Match publication's text parsing without changing the staged source.
    let json = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(&bytes);
    audit_manifest(json)?;
    Ok(serde_json::from_slice(json)?)
}

fn dependencies(model: &str, doc: &GltfModelDocument) -> Result<BTreeMap<String, u64>> {
    let mut paths = BTreeMap::<String, u64>::new();
    for (uri, bytes, image) in doc.external_uris() {
        if let Some((kind, _)) = uri
            .strip_prefix("data:")
            .and_then(|data| data.split_once(','))
        {
            let supported = if image {
                matches!(
                    kind,
                    "image/png;base64" | "image/jpeg;base64" | "image/webp;base64"
                )
            } else {
                matches!(
                    kind,
                    "application/octet-stream;base64" | "application/gltf-buffer;base64"
                )
            };
            ensure!(supported, "PREVIEW_GLTF_DATA_URI_UNSUPPORTED: {model}");
            continue;
        }
        ensure!(
            !uri.contains(['?', '#']),
            "PREVIEW_GLTF_DEPENDENCY_URI_UNSUPPORTED: {model}"
        );
        let path = relative_model_resource(model, uri)
            .context("PREVIEW_GLTF_DEPENDENCY_PATH: 依赖必须在冻结项目内")?
            .context("PREVIEW_GLTF_DEPENDENCY_URI_UNSUPPORTED: 不读取网络或缓存目录资源")?;
        // Do not hand undecoded escape syntax to a second parser inside the renderer.
        ensure!(
            !path.contains(['%', '#', '?']),
            "PREVIEW_GLTF_DEPENDENCY_URI_UNSUPPORTED: {model}"
        );
        let extension = Path::new(&path)
            .extension()
            .and_then(|ext| ext.to_str())
            .unwrap_or_default()
            .to_ascii_lowercase();
        let supported = if image {
            matches!(extension.as_str(), "png" | "jpg" | "jpeg" | "webp")
        } else {
            extension == "bin"
        };
        ensure!(
            supported,
            "PREVIEW_GLTF_DEPENDENCY_TYPE_UNSUPPORTED: {path}"
        );
        ensure!(bytes <= MAX_STAGED, "PREVIEW_GLTF_DEPENDENCY_LIMIT: {path}");
        paths
            .entry(path)
            .and_modify(|previous| *previous = (*previous).max(bytes))
            .or_insert(bytes);
        ensure!(
            paths.len() <= MAX_SIDECARS,
            "PREVIEW_GLTF_DEPENDENCY_COUNT_LIMIT"
        );
    }
    Ok(paths)
}

pub(super) fn stage(
    files: &Files,
    snapshot: &Snapshot,
    model: &str,
    input: &Path,
    cancelled: &AtomicBool,
) -> Result<Staged> {
    ensure!(
        is_model_path(model) && valid_asset_path(model),
        "PREVIEW_GLTF_PATH"
    );
    let deadline = Instant::now() + Duration::from_secs(30);
    let mut remaining = MAX_STAGED;
    let (file, _) = staged_file(
        files,
        snapshot,
        input,
        model,
        &mut remaining,
        cancelled,
        deadline,
    )?;
    let binary = Path::new(model)
        .extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("glb"));
    let doc = document(&file, binary)?;
    for (dependency, required) in dependencies(model, &doc)? {
        let (_, actual) = staged_file(
            files,
            snapshot,
            input,
            &dependency,
            &mut remaining,
            cancelled,
            deadline,
        )?;
        ensure!(actual >= required, "PREVIEW_GLTF_DEPENDENCY_TOO_SHORT: {dependency}（需要 {required} 字节，现有 {actual}）");
    }
    Ok(Staged {
        path: model.into(),
        sha256: snapshot[model].clone(),
    })
}
