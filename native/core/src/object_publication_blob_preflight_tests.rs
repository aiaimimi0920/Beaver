use super::{blob_bytes, verify_apply_inputs, Change, VersionFile};
use crate::object_catalog_test_fixture::Fixture;
use anyhow::{Context, Result};
use std::{collections::BTreeMap, fs};

fn archive(f: &Fixture, name: &str, bytes: &[u8]) -> Result<String> {
    let path = f.temp.path().join(name);
    fs::write(&path, bytes)?;
    let snapshot = f
        .runtime
        .files()
        .capture_paths(f.temp.path(), vec![name.into()], None)?;
    fs::remove_file(path)?;
    Ok(snapshot.get(name).context("fixture blob missing")?.clone())
}

fn file(path: &str, sha: &str, bytes: u64) -> VersionFile {
    VersionFile {
        path: path.into(),
        role: "resource".into(),
        bytes,
        sha256: sha.into(),
    }
}

#[test]
fn publication_apply_preflight_hashes_each_archive_once_keeps_live_paths_and_limits() -> Result<()>
{
    let f = Fixture::new()?;
    let payload = vec![0xA5; 4 * 1024 * 1024];
    let payload_size = payload.len() as u64;
    let shared = archive(&f, "large-fixture.bin", &payload)?;
    let old_data = b"old content";
    let old = archive(&f, "old-fixture.bin", old_data)?;
    fs::write(f.temp.path().join("kept.bin"), &payload)?;
    fs::write(f.temp.path().join("replaced.bin"), old_data)?;
    let files =
        ["kept.bin", "replaced.bin", "new.bin"].map(|path| file(path, &shared, payload_size));
    let paths = [
        Change {
            path: "kept.bin".into(),
            before: Some(shared.clone()),
            after: Some(shared.clone()),
        },
        Change {
            path: "replaced.bin".into(),
            before: Some(old.clone()),
            after: Some(shared.clone()),
        },
        Change {
            path: "new.bin".into(),
            before: None,
            after: Some(shared.clone()),
        },
    ];
    let mut full_reads = BTreeMap::new();
    verify_apply_inputs(&f.runtime, &files, &paths, &[], |hash, limit| {
        let bytes = blob_bytes(&f.runtime, hash, limit)?;
        *full_reads.entry(hash.to_owned()).or_insert(0_u64) += bytes;
        Ok(bytes)
    })?;
    // The true archive verifier read 4 MiB once, not once for every manifest,
    // before, and after reference. Live paths are independently hashed below.
    assert_eq!(
        full_reads,
        BTreeMap::from([(shared, payload_size), (old, old_data.len() as u64)])
    );

    for wrong_size in [payload_size - 1, payload_size + 1] {
        let mut wrong = files.clone();
        wrong[1].bytes = wrong_size;
        let mut reads = 0;
        let error = verify_apply_inputs(&f.runtime, &wrong, &paths, &[], |hash, limit| {
            reads += 1;
            blob_bytes(&f.runtime, hash, limit)
        })
        .unwrap_err();
        assert_eq!(reads, 1);
        assert!(error
            .to_string()
            .contains("OBJECT_PUBLICATION_INVALID_BLOB"));
    }

    let read = |hash: &str, limit| blob_bytes(&f.runtime, hash, limit);
    fs::write(f.temp.path().join("replaced.bin"), &payload)?;
    let drift = verify_apply_inputs(&f.runtime, &files, &paths, &[], read).unwrap_err();
    assert!(drift
        .to_string()
        .contains("OBJECT_PUBLICATION_FILE_DRIFT: replaced.bin"));
    // The same endpoint is legal on an actual interrupted write of this path only.
    verify_apply_inputs(&f.runtime, &files, &paths, &["replaced.bin".into()], read)?;
    assert!(!f.temp.path().join("new.bin").exists());
    Ok(())
}
