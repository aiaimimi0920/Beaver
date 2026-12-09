//! Bounded local sidecar checks for published, authored textual glTF 2.0 models.
use super::{Preview, Source};
use crate::{
    files::{excluded_snapshot_name, linked, safe_path, Change, Snapshot},
    object_version_manifest::valid_asset_path,
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use percent_encoding::percent_decode_str;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    borrow::Cow,
    collections::BTreeMap,
    fs,
    io::{ErrorKind, Read},
    path::Path,
};

const JSON_LIMIT: u64 = 16 * 1024 * 1024;
const UNSAFE_PATH: &str = "OBJECT_PUBLICATION_GLTF_UNSAFE_DEPENDENCY";

#[derive(Deserialize)]
struct Document {
    asset: Option<Asset>,
    #[serde(default)]
    buffers: Vec<Resource>,
    #[serde(default)]
    images: Vec<Resource>,
}

#[derive(Deserialize)]
struct Asset {
    version: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Resource {
    uri: Option<String>,
    byte_length: Option<u64>,
}

fn local_path(model: &str, uri: &str) -> Result<Option<String>> {
    let local_absolute = uri.starts_with('\\')
        || (uri.starts_with('/') && !uri.starts_with("//"))
        || uri.split_once(':').is_some_and(|(prefix, _)| {
            prefix.eq_ignore_ascii_case("file")
                || (prefix.len() == 1 && prefix.as_bytes()[0].is_ascii_alphabetic())
        });
    ensure!(!local_absolute, "{UNSAFE_PATH}");
    let remote_or_inline = uri.split_once(':').is_some_and(|(scheme, _)| {
        let mut bytes = scheme.bytes();
        bytes.next().is_some_and(|b| b.is_ascii_alphabetic())
            && bytes.all(|b| b.is_ascii_alphanumeric() || b"+.-".contains(&b))
    });
    if remote_or_inline || uri.starts_with("//") {
        return Ok(None);
    }
    let uri = uri.split(['?', '#']).next().unwrap_or_default();
    ensure!(!uri.is_empty() && uri.len() <= 6_000, "{UNSAFE_PATH}");
    let mut parts: Vec<Cow<'_, str>> = model.split('/').map(Cow::Borrowed).collect();
    parts.pop();
    for segment in uri.split('/') {
        let part = percent_decode_str(segment)
            .decode_utf8()
            .context(UNSAFE_PATH)?;
        ensure!(!part.contains(['/', '\\']), "{UNSAFE_PATH}");
        match part.as_ref() {
            "." => {}
            ".." => ensure!(parts.pop().is_some(), "{UNSAFE_PATH}"),
            "" => anyhow::bail!("{UNSAFE_PATH}"),
            _ => parts.push(part),
        }
    }
    // These are not source assets owned by the portable candidate.
    if parts
        .iter()
        .any(|part| excluded_snapshot_name(&part.to_lowercase()))
    {
        return Ok(None);
    }
    let relative = parts.join("/");
    ensure!(valid_asset_path(&relative), "{UNSAFE_PATH}");
    Ok(Some(relative))
}

fn regular_file_len(path: &Path) -> Result<Option<u64>> {
    match fs::symlink_metadata(path) {
        Ok(metadata) => {
            ensure!(!linked(&metadata), "{UNSAFE_PATH}");
            Ok(metadata.is_file().then_some(metadata.len()))
        }
        Err(error) if matches!(error.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory) => {
            Ok(None)
        }
        Err(error) => Err(error.into()),
    }
}

fn read_model(runtime: &ProjectRuntime, hash: &str) -> Result<Option<Document>> {
    let path = runtime.files().blob(hash)?;
    let len = regular_file_len(&path)?.context("Frozen glTF source is missing")?;
    // Large/opaque files remain eligible for manual/engine validation, not this check.
    if len > JSON_LIMIT {
        return Ok(None);
    }
    let mut bytes = Vec::new();
    fs::File::open(&path)?
        .take(JSON_LIMIT + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() as u64 <= JSON_LIMIT && format!("{:x}", Sha256::digest(&bytes)) == hash,
        "Frozen glTF source has changed"
    );
    let json = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(&bytes);
    let document: Document = serde_json::from_slice(json)?;
    Ok(document
        .asset
        .as_ref()
        .is_some_and(|a| a.version == "2.0")
        .then_some(document))
}

fn available_len(
    runtime: &ProjectRuntime,
    output: &Snapshot,
    path: &str,
    revision: Option<&Change>,
) -> Result<Option<u64>> {
    // A replacement or removal overrides live project bytes, including case aliases
    // on case-insensitive volumes. Its frozen `after` hash is the planned state.
    let hash = if let Some(revision) = revision {
        let Some(hash) = &revision.after else {
            return Ok(None);
        };
        Some(hash)
    } else {
        output.get(path)
    };
    if let Some(hash) = hash {
        return regular_file_len(&runtime.files().blob(hash)?);
    }
    // No contents/user credentials are read from the project fallback, only regular-file size.
    regular_file_len(&safe_path(runtime.project_root(), path).context(UNSAFE_PATH)?)
}

pub(super) fn check(runtime: &ProjectRuntime, source: &Source, preview: &Preview) -> Result<()> {
    let output = source
        .records
        .attempt
        .as_ref()
        .and_then(|attempt| attempt.output.as_ref())
        .context("OBJECT_CHECK_OUTPUT_REQUIRED")?;
    let revisions: BTreeMap<_, _> = preview
        .paths
        .iter()
        .filter(|change| change.before != change.after)
        .map(|change| (change.path.to_lowercase(), change))
        .collect();
    let mut sizes = BTreeMap::new();
    for model in &preview.paths {
        let Some(hash) = &model.after else { continue };
        let changed = model.before != model.after;
        if !Path::new(&model.path)
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("gltf"))
            || (!changed && revisions.is_empty())
        {
            continue;
        }
        let document = match read_model(runtime, hash) {
            Ok(Some(document)) => document,
            Ok(None) => continue,
            // Don't block unrelated edits on an untouched legacy document.
            Err(_) if !changed => continue,
            Err(error) => {
                return Err(error)
                    .with_context(|| format!("OBJECT_PUBLICATION_GLTF_INVALID: {}", model.path))
            }
        };
        for (resource, required) in document
            .buffers
            .iter()
            .map(|r| (r, r.byte_length.unwrap_or(1).max(1)))
            .chain(document.images.iter().map(|r| (r, 1)))
        {
            let Some(uri) = resource.uri.as_deref() else {
                continue;
            };
            let dependency = match local_path(&model.path, uri) {
                Ok(Some(path)) => path,
                Ok(None) => continue,
                Err(_) if !changed => continue,
                Err(error) => {
                    return Err(error).with_context(|| format!("{UNSAFE_PATH}: {}", model.path))
                }
            };
            let revision = revisions.get(&dependency.to_lowercase()).copied();
            if !changed && revision.is_none() {
                continue;
            }
            let len = if let Some(size) = sizes.get(&dependency) {
                *size
            } else {
                let size =
                    available_len(runtime, output, &dependency, revision).with_context(|| {
                        format!(
                            "{UNSAFE_PATH}: 无法确认 {} 引用的 {dependency} 为项目内普通文件",
                            model.path
                        )
                    })?;
                sizes.insert(dependency.clone(), size);
                size
            };
            let actual = len.unwrap_or_default();
            ensure!(
                actual >= required,
                "OBJECT_PUBLICATION_GLTF_DEPENDENCY_MISSING_OR_SHORT: {} 需要 {dependency}（至少 {required} 字节，现有 {actual}）。请补齐资源后重新验收。",
                model.path
            );
        }
    }
    Ok(())
}
