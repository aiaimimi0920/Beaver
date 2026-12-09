//! Reparse-safe project path resolution and snapshot traversal.
use anyhow::{bail, Result};
use std::{
    fs::{self, Metadata},
    io,
    path::{Path, PathBuf},
};

pub(crate) fn linked(metadata: &Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        metadata.file_attributes() & 0x400 != 0
    }
    #[cfg(not(windows))]
    {
        metadata.file_type().is_symlink()
    }
}

fn checked_metadata(
    path: &Path,
    query: &mut impl FnMut(&Path) -> io::Result<Metadata>,
) -> Result<io::Result<Metadata>> {
    match query(path) {
        Ok(metadata) if linked(&metadata) => bail!("不允许通过符号链接或目录联接访问项目文件"),
        Ok(metadata) => Ok(Ok(metadata)),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(Err(error)),
        Err(error) => Err(error.into()),
    }
}

fn checked_path(
    root: &Path,
    relative: &str,
    query: &mut impl FnMut(&Path) -> io::Result<Metadata>,
) -> Result<(PathBuf, io::Result<Metadata>)> {
    if relative.is_empty()
        || relative.contains(['\\', ':', '\0'])
        || relative
            .split('/')
            .any(|s| s.is_empty() || s == "." || s == "..")
    {
        bail!("非法项目相对路径");
    }
    let mut current = fs::canonicalize(root)?;
    let (ancestors, leaf) = relative.rsplit_once('/').unwrap_or(("", relative));
    for component in ancestors.split('/').filter(|s| !s.is_empty()) {
        current.push(component);
        // A missing component is allowed for paths that will be created.
        let _ = checked_metadata(&current, query)?;
    }
    current.push(leaf);
    let metadata = checked_metadata(&current, query)?;
    Ok((current, metadata))
}

pub fn safe_path(root: &Path, relative: &str) -> Result<PathBuf> {
    Ok(checked_path(root, relative, &mut |path| fs::symlink_metadata(path))?.0)
}

/// Metadata for displaying an existing asset, not a handle for later file I/O.
pub(crate) fn checked_asset_metadata(root: &Path, relative: &str) -> Result<Metadata> {
    let (_, metadata) = checked_path(root, relative, &mut |path| fs::symlink_metadata(path))?;
    Ok(metadata?)
}

pub(crate) fn excluded_snapshot_name(name: &str) -> bool {
    [
        ".git",
        ".godot",
        ".beaver",
        ".beaver-context",
        "node_modules",
        "target",
        "release",
        "exports",
    ]
    .contains(&name)
        || name.starts_with(".beaver-write-")
}

pub fn list_files(root: &Path) -> Result<Vec<String>> {
    walk_files(root, |path| fs::symlink_metadata(path))
}

fn walk_files(
    root: &Path,
    mut query: impl FnMut(&Path) -> io::Result<Metadata>,
) -> Result<Vec<String>> {
    fn visit(
        root: &Path,
        relative: &str,
        output: &mut Vec<String>,
        query: &mut impl FnMut(&Path) -> io::Result<Metadata>,
    ) -> Result<()> {
        let directory = if relative.is_empty() {
            fs::canonicalize(root)?
        } else {
            // Revalidate the directory and all ancestors immediately before entering.
            checked_path(root, relative, query)?.0
        };
        for entry in fs::read_dir(directory)? {
            let name = entry?
                .file_name()
                .into_string()
                .map_err(|_| anyhow::anyhow!("文件名不是有效 UTF-8"))?;
            if excluded_snapshot_name(&name) {
                continue;
            }
            let file = if relative.is_empty() {
                name
            } else {
                format!("{relative}/{name}")
            };
            // Classify using the fresh, reparse-checked leaf, not directory-entry metadata.
            let (_, leaf) = checked_path(root, &file, query)?;
            let metadata = leaf?;
            if metadata.is_dir() {
                visit(root, &file, output, query)?;
            } else if metadata.is_file() {
                output.push(file);
            }
        }
        Ok(())
    }
    let mut files = Vec::new();
    visit(root, "", &mut files, &mut query)?;
    files.sort();
    Ok(files)
}

#[cfg(test)]
#[path = "files_paths_tests.rs"]
mod tests;
