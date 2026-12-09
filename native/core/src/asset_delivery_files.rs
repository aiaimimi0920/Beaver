use crate::{
    asset_task,
    files::{copy_with_digest, file_hash_limited, safe_path, Files, Snapshot},
    store::Store,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{ErrorKind, Read},
    path::{Path, PathBuf},
};

pub const MAX_FILE_BYTES: u64 = 256 * 1024 * 1024;
pub const MAX_TOTAL_BYTES: u64 = 512 * 1024 * 1024;
const MAX_INLINE_BYTES: usize = 16 * 1024 * 1024;
const TEXT_PREVIEW_BYTES: usize = 512 * 1024;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Candidate {
    pub id: String,
    pub task_id: String,
    pub stage_id: String,
    pub template_id: String,
    pub template_version: u32,
    pub input_candidates: Vec<String>,
    #[serde(default)]
    pub attempt_ids: Vec<String>,
    pub files: Snapshot,
    pub summary: String,
    pub thread_id: String,
    pub turn_id: String,
    pub session_id: Option<String>,
    pub created_at: String,
}

pub fn kind(id: &str) -> String {
    format!("asset-delivery/{id}")
}

pub fn get(store: &Store, task: &str, candidate: &str) -> Result<Candidate> {
    asset_task::validate_id(candidate)?;
    store
        .get(&kind(task), candidate)?
        .context("Candidate does not belong to this task")
}

pub fn capture(files: &Files, workspace: &Path, paths: &[String]) -> Result<Snapshot> {
    ensure!(
        (1..=32).contains(&paths.len()),
        "Submit 1 to 32 actual files"
    );
    let mut seen = std::collections::HashSet::new();
    let mut total = 0_u64;
    for path in paths {
        ensure!(
            path.len() <= 2000 && seen.insert(path),
            "Invalid or duplicate file path"
        );
        ensure!(
            !path.split('/').any(|p| matches!(
                p.to_ascii_lowercase().as_str(),
                ".git"
                    | ".godot"
                    | ".beaver"
                    | ".beaver-context"
                    | "node_modules"
                    | "target"
                    | "release"
                    | "exports"
            ) || p.to_ascii_lowercase().starts_with(".beaver-write-")),
            "Internal workspace files cannot be submitted"
        );
        let metadata = fs::metadata(safe_path(workspace, path)?)?;
        ensure!(
            metadata.is_file() && metadata.len() > 0 && metadata.len() <= MAX_FILE_BYTES,
            "Candidate files must be nonempty regular files of at most 256 MiB"
        );
        total += metadata.len();
    }
    ensure!(total <= MAX_TOTAL_BYTES, "Candidate exceeds 512 MiB");
    let snapshot = files.capture_paths(workspace, paths.to_vec(), Some(MAX_FILE_BYTES))?;
    verify(files, &snapshot)?;
    Ok(snapshot)
}

pub fn verify(files: &Files, snapshot: &Snapshot) -> Result<()> {
    let mut total = 0;
    for hash in snapshot.values() {
        let path = files.blob(hash)?;
        let metadata = fs::symlink_metadata(&path)?;
        ensure!(
            !crate::files::linked(&metadata)
                && metadata.is_file()
                && metadata.len() > 0
                && metadata.len() <= MAX_FILE_BYTES,
            "Frozen candidate file is missing, linked or invalid"
        );
        ensure!(
            file_hash_limited(&path, Some(MAX_FILE_BYTES))?.as_ref() == Some(hash),
            "Frozen candidate hash mismatch"
        );
        total += metadata.len();
    }
    ensure!(
        !snapshot.is_empty() && total <= MAX_TOTAL_BYTES,
        "Invalid candidate size"
    );
    Ok(())
}

fn open_inline<'a>(
    files: &Files,
    candidate: &'a Candidate,
    path: &str,
) -> Result<(fs::File, &'a str, usize)> {
    let hash = candidate
        .files
        .get(path)
        .context("File is not in this candidate")?;
    let blob = files.blob(hash)?;
    let metadata = fs::symlink_metadata(&blob)?;
    ensure!(
        !crate::files::linked(&metadata)
            && metadata.is_file()
            && metadata.len() <= MAX_INLINE_BYTES as u64,
        "Inline viewing is limited to 16 MiB; use candidate export for larger files"
    );
    Ok((fs::File::open(blob)?, hash, metadata.len() as usize))
}

pub fn read(files: &Files, candidate: &Candidate, path: &str) -> Result<Vec<u8>> {
    let (file, hash, _) = open_inline(files, candidate, path)?;
    let mut bytes = Vec::new();
    file.take(MAX_INLINE_BYTES as u64 + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() <= MAX_INLINE_BYTES,
        "Inline file grew beyond 16 MiB"
    );
    ensure!(
        format!("{:x}", Sha256::digest(&bytes)) == hash,
        "Frozen candidate hash mismatch"
    );
    Ok(bytes)
}

pub struct VerifiedTextPrefix {
    pub bytes: Vec<u8>,
    pub total_bytes: usize,
}

pub fn read_text_preview(
    files: &Files,
    candidate: &Candidate,
    path: &str,
) -> Result<VerifiedTextPrefix> {
    let extension = Path::new(path).extension().and_then(|v| v.to_str());
    ensure!(
        !path.contains('\\')
            && extension.is_some_and(|v| matches!(
                v.to_ascii_lowercase().as_str(),
                "txt" | "md" | "json" | "csv" | "log"
            )),
        "Only named text files support a delivery text prefix"
    );
    let (file, hash, size) = open_inline(files, candidate, path)?;
    verified_text_prefix(file, hash, size)
}

fn verified_text_prefix(
    reader: impl Read,
    expected: &str,
    size: usize,
) -> Result<VerifiedTextPrefix> {
    let mut reader = reader.take(MAX_INLINE_BYTES as u64 + 1);
    let mut chunk = [0u8; 64 * 1024];
    let mut digest = Sha256::new();
    let mut total_bytes = 0;
    let mut bytes = Vec::with_capacity(size.min(TEXT_PREVIEW_BYTES));
    loop {
        let count = match reader.read(&mut chunk) {
            Err(error) if error.kind() == ErrorKind::Interrupted => continue,
            other => other?,
        };
        if count == 0 {
            break;
        }
        total_bytes += count;
        ensure!(
            total_bytes <= size && total_bytes <= MAX_INLINE_BYTES,
            "Inline file changed size during text preview"
        );
        digest.update(&chunk[..count]);
        let keep = count.min(TEXT_PREVIEW_BYTES - bytes.len());
        bytes.extend_from_slice(&chunk[..keep]);
    }
    ensure!(
        total_bytes == size && format!("{:x}", digest.finalize()) == expected,
        "Frozen candidate hash or length mismatch"
    );
    // The stored prefix is not returned until the unseen suffix has passed SHA.
    Ok(VerifiedTextPrefix { bytes, total_bytes })
}

pub fn verify_final(
    store: &Store,
    files: &Files,
    task: &serde_json::Value,
    changes: &[crate::files::Change],
) -> Result<()> {
    let id = task["id"].as_str().context("Missing task ID")?;
    let Some(state) = store.get::<asset_task::State>("asset-task", id)? else {
        return Ok(());
    };
    let Some(flow) = &state.delivery else {
        return Ok(());
    };
    ensure!(
        crate::asset_delivery::complete(&state),
        "Delivery approvals are incomplete"
    );
    let expected = approved_files(store, id, &flow.approved)?;
    for change in changes {
        ensure!(change.after.is_some() && expected.get(&change.path) == change.after.as_ref(), "Unapproved output in final changes: {}; submit it before final delivery (deletions are not supported)", change.path);
    }
    let workspace = files.resolve_workspace(
        id,
        Path::new(task["workspace"].as_str().context("Missing workspace")?),
    )?;
    crate::framework_operations::idle(store, id)?;
    crate::framework_inputs::verify_closure(store, files, &workspace, &state)?;
    verify_workspace(files, &workspace, &expected)
}

pub fn approved_files(store: &Store, id: &str, approved: &[String]) -> Result<Snapshot> {
    let mut expected = Snapshot::new();
    for candidate in approved {
        expected.extend(get(store, id, candidate)?.files);
    }
    Ok(expected)
}

pub fn verify_workspace(files: &Files, workspace: &Path, expected: &Snapshot) -> Result<()> {
    // The union may span many stages; per-file limits still apply.
    for (path, hash) in expected {
        verify(files, &Snapshot::from([(path.clone(), hash.clone())]))?;
        ensure!(
            file_hash_limited(&safe_path(workspace, path)?, Some(MAX_FILE_BYTES))?.as_ref()
                == Some(hash),
            "Approved output changed: {path}; restore frozen inputs or submit a new candidate"
        );
    }
    Ok(())
}

pub fn export(files: &Files, candidate: &Candidate) -> Result<std::path::PathBuf> {
    export_snapshot(files, &candidate.files)
}

fn export_blob(files: &Files, hash: &str) -> Result<(PathBuf, u64)> {
    let blob = files.blob(hash)?;
    let metadata = fs::symlink_metadata(&blob)?;
    ensure!(
        !crate::files::linked(&metadata)
            && metadata.is_file()
            && metadata.len() > 0
            && metadata.len() <= MAX_FILE_BYTES,
        "Frozen candidate file is missing, linked or invalid"
    );
    Ok((blob, metadata.len()))
}

fn create_export_file(target: &Path, relative: &str) -> Result<fs::File> {
    let output = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(target)
        .map_err(|error| {
            let message = if error.kind() == std::io::ErrorKind::AlreadyExists {
                format!("导出路径在目标文件系统上重名：{relative}")
            } else {
                format!("无法创建导出文件：{relative}")
            };
            anyhow::Error::new(error).context(message)
        })?;
    // A case-insensitive directory can also merge differently named ancestors
    // without either leaf being overwritten. Compare the actual stored path.
    let actual = fs::canonicalize(target)
        .with_context(|| format!("无法确认导出文件的实际路径：{relative}"))?;
    ensure!(
        actual == target,
        "目标文件系统无法保留导出文件的原始路径：{relative}"
    );
    Ok(output)
}

pub fn export_snapshot(files: &Files, snapshot: &Snapshot) -> Result<std::path::PathBuf> {
    // Check the union before staging. Digest the exact CAS bytes being copied
    // below, rather than doing another full input read before staging.
    let mut total = 0;
    for hash in snapshot.values() {
        total += export_blob(files, hash)?.1;
    }
    ensure!(
        !snapshot.is_empty() && total <= MAX_TOTAL_BYTES,
        "Invalid candidate size"
    );
    let root = files.delivery_exports()?;
    fs::create_dir_all(&root)?;
    let directory = tempfile::Builder::new()
        .prefix("candidate-")
        .tempdir_in(root)?;
    let mut copied_total = 0;
    for (path, hash) in snapshot {
        let target = safe_path(directory.path(), path)?;
        fs::create_dir_all(target.parent().context("Invalid export path")?)?;
        let (blob, expected_bytes) = export_blob(files, hash)?;
        let limit = MAX_FILE_BYTES.min(MAX_TOTAL_BYTES - copied_total);
        // At most one excess byte reaches the private stage to detect growth;
        // nothing is retained or returned until the entire batch verifies.
        let (copied, actual_hash) = copy_with_digest(
            &mut fs::File::open(blob)?.take(limit + 1),
            &mut create_export_file(&target, path)?,
            None,
        )?;
        ensure!(
            copied <= MAX_FILE_BYTES,
            "Export file grew beyond size limit"
        );
        copied_total += copied;
        ensure!(copied_total <= MAX_TOTAL_BYTES, "Invalid candidate size");
        ensure!(
            copied == expected_bytes && actual_hash == *hash,
            "Frozen candidate hash mismatch"
        );
        ensure!(
            file_hash_limited(&target, Some(MAX_FILE_BYTES))?.as_ref() == Some(hash),
            "Export hash mismatch"
        );
    }
    Ok(directory.keep())
}

#[cfg(test)]
#[path = "asset_delivery_export_tests.rs"]
mod export_tests;

#[cfg(test)]
#[path = "asset_delivery_text_preview_tests.rs"]
mod text_preview_tests;
