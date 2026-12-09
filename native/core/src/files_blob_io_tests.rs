use super::{copy_verified, BUFFER_BYTES};
use crate::{files::file_hash, project_storage::ProjectStore};
use anyhow::Result;
use std::{
    fs,
    io::{self, Read},
};

struct Counted<R> {
    source: R,
    bytes: u64,
    largest_buffer: usize,
}

impl<R: Read> Read for Counted<R> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        self.largest_buffer = self.largest_buffer.max(buffer.len());
        let count = self.source.read(buffer)?;
        self.bytes += count as u64;
        Ok(count)
    }
}

#[test]
fn verified_copy_reads_a_large_blob_once_in_fixed_chunks() -> Result<()> {
    const SIZE: u64 = 32 * 1024 * 1024;
    let mut source = Counted {
        source: io::repeat(0xa5).take(SIZE),
        bytes: 0,
        largest_buffer: 0,
    };
    copy_verified(
        &mut source,
        &mut io::sink(),
        "edeadec8f638055689d5be63b4bcf2654fb64bf91fb6651e9a924f052a9c7db0",
    )?;
    // Before: hashing File::open and then copying another File::open read 2 * SIZE.
    assert_eq!(source.bytes, SIZE);
    assert_eq!(source.largest_buffer, BUFFER_BYTES);
    Ok(())
}

#[test]
fn verified_restore_preserves_targets_and_directories_on_corrupt_input() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    fs::write(root.join("project.godot"), "config_version=5\n")?;
    let runtime = ProjectStore::initialize(root, "restore-regression")?.into_runtime();
    let files = runtime.files();
    let contents = vec![0xa5; BUFFER_BYTES * 2 + 17];
    fs::write(root.join("mesh.bin"), &contents)?;
    let snapshot = files.capture_paths(root, vec!["mesh.bin".into()], None)?;
    let hash = &snapshot["mesh.bin"];
    let blob = files.blob(hash)?;
    let workspace = files.workspace("verified-copy")?;
    files.restore_copy(&snapshot, &workspace)?;
    let destination = workspace.join("mesh.bin");
    assert_eq!(fs::read(&destination)?, contents);
    fs::write(&destination, "workspace edit")?;
    assert_eq!(file_hash(&blob)?.as_ref(), Some(hash));

    let mut corrupt = contents.clone();
    corrupt[BUFFER_BYTES] ^= 0xff;
    fs::write(&blob, corrupt)?;
    for relative in ["mesh.bin", "not-created/deep/mesh.bin"] {
        let error = files.write(&workspace, relative, Some(hash)).unwrap_err();
        assert!(error.to_string().contains("快照内容缺失或损坏"), "{error}");
    }
    assert_eq!(fs::read_to_string(&destination)?, "workspace edit");
    assert!(!workspace.join("not-created").exists());
    assert_eq!(fs::read_dir(&workspace)?.count(), 1);

    fs::write(&blob, &contents)?;
    files.write(&workspace, "nested/deep/mesh.bin", Some(hash))?;
    assert_eq!(fs::read(workspace.join("nested/deep/mesh.bin"))?, contents);
    Ok(())
}
