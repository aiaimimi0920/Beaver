//! Restore a content-addressed blob with a single bounded streaming pass.
use super::linked;
use anyhow::{bail, ensure, Context, Result};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, Read, Write},
    path::Path,
};

const BUFFER_BYTES: usize = 64 * 1024;

fn copy_verified(source: &mut impl Read, target: &mut impl Write, expected: &str) -> Result<()> {
    let mut buffer = [0; BUFFER_BYTES];
    let mut digest = Sha256::new();
    loop {
        match source.read(&mut buffer) {
            Ok(0) => break,
            Ok(read) => {
                target.write_all(&buffer[..read])?;
                digest.update(&buffer[..read]);
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            Err(error) => return Err(error.into()),
        }
    }
    ensure!(
        format!("{:x}", digest.finalize()) == expected,
        "快照内容缺失或损坏"
    );
    Ok(())
}

fn staging_directory(parent: &Path) -> Result<&Path> {
    for path in parent.ancestors() {
        match fs::symlink_metadata(path) {
            Ok(metadata) => {
                ensure!(metadata.is_dir() && !linked(&metadata), "快照还原目录无效");
                return Ok(path);
            }
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error.into()),
        }
    }
    bail!("快照还原目录无效")
}

pub(super) fn restore(blob: &Path, destination: &Path, hash: &str) -> Result<()> {
    let mut source = match File::open(blob) {
        Ok(file) => file,
        Err(error) if error.kind() == io::ErrorKind::NotFound => bail!("快照内容缺失或损坏"),
        Err(error) => return Err(error.into()),
    };
    let parent = destination.parent().context("文件没有父目录")?;
    // Keep staging on the target filesystem, without creating any intended
    // destination directories or replacing an existing file for a corrupt blob.
    let mut temporary = tempfile::Builder::new()
        .prefix(".beaver-write-")
        .tempfile_in(staging_directory(parent)?)?;
    copy_verified(&mut source, &mut temporary, hash)?;
    drop(source);
    temporary.as_file().sync_all()?;
    fs::create_dir_all(parent)?;
    temporary
        .persist(destination)
        .map_err(|error| error.error)?;
    Ok(())
}

#[cfg(test)]
#[path = "files_blob_io_tests.rs"]
mod tests;
