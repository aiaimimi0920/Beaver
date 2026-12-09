use super::{export_snapshot, Files, Snapshot};
use crate::{files::file_hash, project_storage::ProjectStore};
use anyhow::Result;
use sha2::{Digest, Sha256};
use std::{fs, sync::Arc};

struct Fixture {
    files: Arc<Files>,
    _root: tempfile::TempDir,
}

impl Fixture {
    fn new() -> Result<Self> {
        let root = tempfile::tempdir()?;
        fs::write(root.path().join("project.godot"), "config_version=5\n")?;
        let runtime = ProjectStore::initialize(root.path(), "asset-export")?.into_runtime();
        Ok(Self {
            files: runtime.files(),
            _root: root,
        })
    }

    fn blob(&self, bytes: &[u8]) -> Result<String> {
        let hash = format!("{:x}", Sha256::digest(bytes));
        let path = self.files.blob(&hash)?;
        fs::create_dir_all(path.parent().expect("blob has parent"))?;
        fs::write(path, bytes)?;
        Ok(hash)
    }
}

#[test]
fn candidate_export_keeps_only_complete_outputs_with_exact_paths_and_hashes() -> Result<()> {
    let fixture = Fixture::new()?;
    let snapshot = Snapshot::from([
        (
            "model/mesh.bin".into(),
            fixture.blob(&vec![17; 3 * 1024 * 1024])?,
        ),
        (
            "textures/maps.bin".into(),
            fixture.blob(&vec![93; 2 * 1024 * 1024])?,
        ),
    ]);
    let output = export_snapshot(&fixture.files, &snapshot)?;
    assert_eq!(
        output.parent(),
        Some(fs::canonicalize(fixture.files.delivery_exports()?)?.as_path())
    );
    for (path, expected) in &snapshot {
        assert_eq!(file_hash(&output.join(path))?.as_ref(), Some(expected));
    }
    Ok(())
}

#[test]
fn candidate_export_late_same_size_corruption_preserves_earlier_exports_only() -> Result<()> {
    let fixture = Fixture::new()?;
    let intact = fixture.blob(b"retained")?;
    let retained = Snapshot::from([("retained.bin".into(), intact.clone())]);
    let prior = export_snapshot(&fixture.files, &retained)?;
    let damaged = fixture.blob(b"expected")?;
    // The lexically later member has the expected size, but its bytes are wrong.
    fs::write(fixture.files.blob(&damaged)?, b"damaged!")?;
    let batch = Snapshot::from([
        ("a-first.bin".into(), intact.clone()),
        ("z-last.bin".into(), damaged),
    ]);
    let error = export_snapshot(&fixture.files, &batch).unwrap_err();
    assert_eq!(error.to_string(), "Frozen candidate hash mismatch");

    let exports = fixture.files.delivery_exports()?;
    let targets = fs::read_dir(exports)?
        .map(|entry| entry.map(|entry| entry.file_name()))
        .collect::<std::io::Result<Vec<_>>>()?;
    assert_eq!(targets, [prior.file_name().unwrap()]);
    assert_eq!(file_hash(&prior.join("retained.bin"))?, Some(intact));
    Ok(())
}

#[test]
fn candidate_export_rejects_empty_or_unsafe_path_without_retaining_outputs() -> Result<()> {
    let fixture = Fixture::new()?;
    let empty = export_snapshot(&fixture.files, &Snapshot::new()).unwrap_err();
    assert_eq!(empty.to_string(), "Invalid candidate size");
    assert!(!fixture.files.delivery_exports()?.exists());

    let snapshot = Snapshot::from([("../wrong.bin".into(), fixture.blob(b"data")?)]);
    assert!(export_snapshot(&fixture.files, &snapshot).is_err());
    assert_eq!(fs::read_dir(fixture.files.delivery_exports()?)?.count(), 0);
    Ok(())
}
