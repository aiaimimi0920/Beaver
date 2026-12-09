//! Capture new content once and recheck the independently reopened live source.
use super::{blob_io::copy_with_digest, file_hash_limited, linked, safe_path, Files, Snapshot};
use anyhow::{ensure, Context, Result};
use std::{
    fs::{self, File, Metadata},
    io::{self, Read},
    path::Path,
    time::SystemTime,
};
use tempfile::NamedTempFile;

struct Staged {
    file: NamedTempFile,
    bytes: u64,
    hash: String,
    modified: Option<SystemTime>,
}

fn stage(source: &mut impl Read, blobs: &Path, limit: Option<u64>) -> Result<Staged> {
    let mut file = tempfile::Builder::new()
        .prefix(".tmp-")
        .tempfile_in(blobs)?;
    let (bytes, hash) = copy_with_digest(source, &mut file, limit)?;
    file.as_file().sync_all()?;
    let metadata = file.as_file().metadata()?;
    ensure!(metadata.len() == bytes, "快照文件读取失败");
    Ok(Staged {
        file,
        bytes,
        hash,
        modified: metadata.modified().ok(),
    })
}

fn verify_source(project: &Path, relative: &str, hash: &str, limit: Option<u64>) -> Result<()> {
    // A second digest of the live path also catches same-size/same-mtime edits.
    ensure!(
        file_hash_limited(&safe_path(project, relative)?, limit)?.as_deref() == Some(hash),
        "文件在快照时发生变化：{relative}"
    );
    Ok(())
}

fn verify_existing(path: &Path, metadata: &Metadata, hash: &str, limit: Option<u64>) -> Result<()> {
    ensure!(
        !linked(metadata)
            && metadata.is_file()
            && file_hash_limited(path, limit)?.as_deref() == Some(hash),
        "已有快照内容损坏"
    );
    Ok(())
}

fn commit(
    files: &Files,
    project: &Path,
    relative: &str,
    expected: Option<&str>,
    staged: Staged,
    limit: Option<u64>,
) -> Result<String> {
    ensure!(
        expected.is_none_or(|hash| hash == staged.hash),
        "文件在快照时发生变化：{relative}"
    );
    verify_source(project, relative, &staged.hash, limit)?;
    // The scratch bytes are already digested as written. Check the owned path's
    // shape again after hashing the live source, without reading its contents back.
    let metadata = fs::symlink_metadata(staged.file.path()).context("快照文件读取失败")?;
    ensure!(
        metadata.is_file()
            && !linked(&metadata)
            && metadata.len() == staged.bytes
            && staged
                .modified
                .zip(metadata.modified().ok())
                .is_none_or(|(before, after)| before == after),
        "快照临时文件在提交前发生变化：{relative}"
    );
    let destination = files.blob(&staged.hash)?;
    if let Err(error) = staged.file.persist_noclobber(&destination) {
        if error.error.kind() != io::ErrorKind::AlreadyExists {
            return Err(error.error.into());
        }
        verify_existing(
            &destination,
            &fs::symlink_metadata(&destination)?,
            &staged.hash,
            limit,
        )?;
    }
    Ok(staged.hash)
}

pub(super) fn paths(
    files: &Files,
    project: &Path,
    paths: Vec<String>,
    limit: Option<u64>,
) -> Result<Snapshot> {
    let blobs = files.blob_directory()?;
    fs::create_dir_all(&blobs)?;
    let reuse_existing = fs::read_dir(&blobs)?.next().transpose()?.is_some();
    let mut snapshot = Snapshot::new();
    for relative in paths {
        let source = safe_path(project, &relative)?;
        // An empty store needs no preliminary digest for a cache lookup.
        let expected = if reuse_existing {
            let hash = file_hash_limited(&source, limit)?.context("快照源文件读取失败")?;
            let destination = files.blob(&hash)?;
            match fs::symlink_metadata(&destination) {
                Ok(metadata) => {
                    verify_existing(&destination, &metadata, &hash, limit)?;
                    verify_source(project, &relative, &hash, limit)?;
                    // Existing content is checked without writing or syncing a temporary file.
                    snapshot.insert(relative, hash);
                    continue;
                }
                Err(error) if error.kind() == io::ErrorKind::NotFound => {}
                Err(error) => return Err(error.into()),
            }
            Some(hash)
        } else {
            None
        };
        let staged = stage(&mut File::open(&source)?, &blobs, limit)?;
        let hash = commit(
            files,
            project,
            &relative,
            expected.as_deref(),
            staged,
            limit,
        )?;
        snapshot.insert(relative, hash);
    }
    Ok(snapshot)
}

#[cfg(test)]
#[path = "files_capture_tests.rs"]
mod tests;
