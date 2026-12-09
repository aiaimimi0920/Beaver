//! Verify only content-addressed source blobs while the source reader owns its lease.
use crate::{files, object_version_manifest::VersionManifest};
use anyhow::{ensure, Context, Result};
use std::{collections::BTreeMap, fs, path::Path};

pub(crate) fn verify(root: &Path, versions: &[VersionManifest]) -> Result<()> {
    let mut verified = BTreeMap::new();
    for version in versions {
        for file in &version.files {
            let label = || {
                format!(
                    "{}/{}: {}",
                    version.object_id, version.version_id, file.path
                )
            };
            ensure!(
                file.bytes <= 512 * 1024 * 1024,
                "IMPORT_FILE_TOO_LARGE: {}",
                label()
            );
            if let Some(bytes) = verified.get(file.sha256.as_str()) {
                ensure!(
                    *bytes == file.bytes,
                    "IMPORT_CONTENT_SIZE_MISMATCH: {}",
                    label()
                );
                continue;
            }
            let path = files::safe_path(root, &format!(".beaver/content/blobs/{}", file.sha256))
                .with_context(|| format!("IMPORT_UNSAFE_CONTENT_PATH: {}", label()))?;
            let metadata = fs::symlink_metadata(&path)
                .with_context(|| format!("IMPORT_CONTENT_MISSING: {}", label()))?;
            ensure!(
                metadata.is_file() && !files::linked(&metadata),
                "IMPORT_UNSAFE_CONTENT_PATH: {}",
                label()
            );
            ensure!(
                metadata.len() == file.bytes,
                "IMPORT_CONTENT_SIZE_MISMATCH: {}",
                label()
            );
            ensure!(
                files::file_hash_limited(&path, Some(file.bytes))
                    .with_context(|| format!("IMPORT_CONTENT_READ_FAILED: {}", label()))?
                    .as_deref()
                    == Some(file.sha256.as_str()),
                "IMPORT_CONTENT_HASH_MISMATCH: {}",
                label()
            );
            verified.insert(file.sha256.as_str(), file.bytes);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        object_version_manifest::{VersionFile, VersionStatus},
        project_storage::ProjectStore,
    };

    #[test]
    fn import_verification_keeps_per_version_diagnostics_and_rechecks_live_blobs() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let authored = temp.path().join("authored");
        let project = temp.path().join("project");
        fs::create_dir(&authored)?;
        fs::create_dir(&project)?;
        fs::write(project.join("project.godot"), "config_version=5\n")?;
        let runtime = ProjectStore::initialize(&project, "source-p")?.into_runtime();
        let files = runtime.files();
        fs::write(authored.join("model.res"), b"trusted")?;
        let snapshot = files.capture(&authored)?;
        let hash = &snapshot["model.res"];
        let first = VersionManifest {
            schema_version: 1,
            project_id: "source-p".into(),
            object_id: "hero".into(),
            version_id: "fresh-v1".into(),
            status: VersionStatus::Accepted,
            name: "Hero".into(),
            category: "model".into(),
            tags: vec![],
            thumbnail_path: None,
            parent_object_id: None,
            components: vec![],
            files: vec![VersionFile {
                path: "素材/model.res".into(),
                role: "resource".into(),
                bytes: 7,
                sha256: hash.clone(),
            }],
            references: vec![],
        };
        let mut second = first.clone();
        second.version_id = "reused-v2".into();
        verify(runtime.project_root(), &[first.clone(), second.clone()])?;

        second.files[0].bytes = 8;
        assert_eq!(
            verify(runtime.project_root(), &[first.clone(), second.clone()])
                .unwrap_err()
                .to_string(),
            "IMPORT_CONTENT_SIZE_MISMATCH: hero/reused-v2: 素材/model.res"
        );
        second.files[0].bytes = 512 * 1024 * 1024 + 1;
        assert_eq!(
            verify(runtime.project_root(), &[first.clone(), second.clone()])
                .unwrap_err()
                .to_string(),
            "IMPORT_FILE_TOO_LARGE: hero/reused-v2: 素材/model.res"
        );

        let blob = files.blob(hash)?;
        let original_mtime = fs::metadata(&blob)?.modified()?;
        fs::write(&blob, b"tainted")?;
        fs::File::options()
            .write(true)
            .open(&blob)?
            .set_times(fs::FileTimes::new().set_modified(original_mtime))?;
        assert_eq!(
            verify(runtime.project_root(), &[first.clone(), second])
                .unwrap_err()
                .to_string(),
            "IMPORT_CONTENT_HASH_MISMATCH: hero/fresh-v1: 素材/model.res"
        );
        fs::remove_file(&blob)?;
        assert_eq!(
            verify(runtime.project_root(), std::slice::from_ref(&first))
                .unwrap_err()
                .to_string(),
            "IMPORT_CONTENT_MISSING: hero/fresh-v1: 素材/model.res"
        );
        fs::write(&blob, b"trusted")?;
        verify(runtime.project_root(), &[first])
    }
}
