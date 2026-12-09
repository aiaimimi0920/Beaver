//! Deterministic target layout; grouping changes ownership, never relative paths.
use crate::{
    object_catalog::{ObjectFile, ObjectRecord, ObjectVersion},
    object_file_import_preparation::{FileLayout, Preparation},
    object_import_file_source::FileSnapshot,
    object_version_manifest::{VersionFile, VersionManifest, VersionStatus},
};
use anyhow::{ensure, Context, Result};
use std::{
    borrow::Cow,
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

struct DestinationRoot<'a> {
    index: usize,
    directory: Option<&'a Path>,
}

impl DestinationRoot<'_> {
    fn relative<'a>(&self, file: &'a FileSnapshot) -> Result<Cow<'a, str>> {
        let Some(directory) = self.directory else {
            return Ok(Cow::Borrowed(&file.relative_path));
        };
        let relative = Path::new(&file.path)
            .strip_prefix(directory)?
            .to_str()
            .context("IMPORT_TARGET_PATH_INVALID")?;
        Ok(Cow::Owned(relative.replace('\\', "/")))
    }
}

// Only map paths in the frozen selection. Never enumerate a file's parent:
// siblings may contain private files the user did not choose to import.
fn destination_roots(preparation: &Preparation) -> Result<BTreeMap<&str, DestinationRoot<'_>>> {
    let paths = &preparation.source.source.paths;
    let mut roots: BTreeMap<_, _> = paths
        .iter()
        .enumerate()
        .map(|(index, path)| {
            (
                path.as_str(),
                DestinationRoot {
                    index,
                    directory: None,
                },
            )
        })
        .collect();
    if preparation.layout_version == FileLayout::PerSelectionV1 {
        return Ok(roots);
    }
    let individual: BTreeSet<_> = preparation
        .source
        .files
        .iter()
        .filter(|file| file.source_path == file.path)
        .map(|file| file.source_path.as_str())
        .collect();
    let directories: Vec<_> = paths
        .iter()
        .enumerate()
        .filter(|(_, path)| !individual.contains(path.as_str()))
        .map(|(index, path)| (index, Path::new(path)))
        .collect();
    let mut sibling_roots = BTreeMap::new();
    for (index, source) in paths.iter().enumerate() {
        if !individual.contains(source.as_str()) {
            continue;
        }
        let path = Path::new(source);
        // A file also chosen as part of a folder must stay in that folder's
        // relative layout, even if the snapshot's deduplication kept the file pick.
        let root = match directories
            .iter()
            .filter(|(_, dir)| path.starts_with(dir))
            .max_by_key(|(_, dir)| dir.components().count())
        {
            Some(&(index, directory)) => DestinationRoot {
                index,
                directory: Some(directory),
            },
            None => {
                let parent = path.parent().context("IMPORT_SOURCE_PARENT_MISSING")?;
                DestinationRoot {
                    index: *sibling_roots.entry(parent).or_insert(index),
                    directory: None,
                }
            }
        };
        roots.insert(source.as_str(), root);
    }
    Ok(roots)
}

pub(super) fn objects(preparation: &Preparation) -> Result<Vec<ObjectRecord>> {
    let roots = destination_roots(preparation)?;
    let mut objects = BTreeMap::<String, (ObjectRecord, Vec<VersionFile>)>::new();
    let mut total = 0u64;
    for file in &preparation.source.files {
        total = total.checked_add(file.bytes).context("IMPORT_TOO_LARGE")?;
        ensure!(total <= 512 * 1024 * 1024, "IMPORT_TOO_LARGE");
        let group = preparation
            .groups
            .iter()
            .find(|group| group.paths.contains(&file.path));
        let (id, name) = match group {
            Some(group) => (
                &preparation.identity_map.groups[&group.id],
                group.name.clone(),
            ),
            None => (
                &preparation.identity_map.files[&file.path],
                file.relative_path
                    .rsplit('/')
                    .next()
                    .unwrap_or("Imported file")
                    .to_owned(),
            ),
        };
        let root = roots
            .get(file.source_path.as_str())
            .context("IMPORT_SOURCE_ROOT_MISSING")?;
        let path = format!(
            "imports/{}/root-{}/{}",
            preparation.preparation_id,
            root.index,
            root.relative(file)?
        );
        ensure!(
            crate::object_version_manifest::valid_asset_path(&path),
            "IMPORT_TARGET_PATH_INVALID"
        );
        let (object, frozen) = objects.entry(id.clone()).or_insert_with(|| {
            (
                ObjectRecord {
                    id: id.clone(),
                    project_id: preparation.target_project_id.clone(),
                    name,
                    category: crate::object_catalog::default_category(),
                    tags: vec![],
                    thumbnail_path: None,
                    parent_object_id: None,
                    revision: 0,
                    components: vec![],
                    files: vec![],
                    references: vec![],
                    versions: vec![],
                },
                vec![],
            )
        });
        object.files.push(ObjectFile {
            path: path.clone(),
            role: "source".into(),
        });
        frozen.push(VersionFile {
            path,
            role: "source".into(),
            bytes: file.bytes,
            sha256: file.sha256.clone(),
        });
    }
    ensure!(objects.len() <= 1024, "IMPORT_TOO_MANY_OBJECTS");
    objects
        .into_values()
        .map(|(mut object, files)| {
            let version_id = format!(
                "import-version-{}",
                crate::object_import_snapshot::digest(&(&preparation.preparation_id, &object.id))?
            );
            let manifest = VersionManifest {
                schema_version: 1,
                project_id: object.project_id.clone(),
                object_id: object.id.clone(),
                version_id: version_id.clone(),
                status: VersionStatus::ImportedPendingValidation,
                name: object.name.clone(),
                category: object.category.clone(),
                tags: vec![],
                thumbnail_path: None,
                parent_object_id: None,
                components: vec![],
                files,
                references: vec![],
            };
            object.versions.push(ObjectVersion {
                version_id,
                manifest: serde_json::to_value(manifest)?,
            });
            object.revision = 1;
            Ok(object)
        })
        .collect()
}
