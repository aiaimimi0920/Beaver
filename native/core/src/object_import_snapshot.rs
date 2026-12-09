//! Pure selection of accepted version closures shared by inspection and preparation.
use crate::{
    object_catalog::{ObjectComponent, ObjectRecord, ObjectReference, ObjectVersion},
    object_version_manifest::{self, VersionFile, VersionManifest},
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{borrow::Borrow, collections::BTreeMap, mem::size_of, rc::Rc};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct ImportVersion {
    pub object_id: String,
    pub version_id: String,
    pub source_digest: Option<String>,
    pub blocker: Option<String>,
}

pub(crate) struct Selection {
    pub versions: Vec<VersionManifest>,
    pub digest: String,
}

type CatalogIndex<'a> = BTreeMap<&'a String, &'a ObjectRecord>;

pub(crate) fn digest(value: &impl Serialize) -> Result<String> {
    Ok(format!("{:x}", Sha256::digest(serde_json::to_vec(value)?)))
}

pub(crate) fn select(
    objects: &[ObjectRecord],
    project_id: &str,
    object_id: &str,
    version_id: &str,
) -> Result<Selection> {
    select_with(objects, project_id, object_id, version_id, false)
}

pub(crate) fn select_frozen(
    objects: &[ObjectRecord],
    project_id: &str,
    object_id: &str,
    version_id: &str,
) -> Result<Selection> {
    select_with(objects, project_id, object_id, version_id, true)
}

fn select_with(
    objects: &[ObjectRecord],
    project_id: &str,
    object_id: &str,
    version_id: &str,
    historical: bool,
) -> Result<Selection> {
    select_indexed(
        &catalog_index(objects, project_id)?,
        object_id,
        version_id,
        historical,
    )
}

fn catalog_index<'a>(objects: &'a [ObjectRecord], project_id: &str) -> Result<CatalogIndex<'a>> {
    let mut catalog = BTreeMap::new();
    for object in objects {
        ensure!(
            object.project_id == project_id && catalog.insert(&object.id, object).is_none(),
            "IMPORT_INVALID_OBJECT_CATALOG: {}",
            object.id
        );
    }
    Ok(catalog)
}

fn select_indexed(
    catalog: &CatalogIndex<'_>,
    object_id: &str,
    version_id: &str,
    historical: bool,
) -> Result<Selection> {
    let versions = collect_indexed(catalog, object_id, version_id, |object, version, _| {
        if historical {
            object_version_manifest::read_frozen_version(object, version)
        } else {
            object_version_manifest::read(object, version)
        }
    })?;
    Ok(Selection {
        digest: digest(&versions)?,
        versions,
    })
}

fn collect_indexed<'a, T: Borrow<VersionManifest>>(
    catalog: &CatalogIndex<'a>,
    object_id: &str,
    version_id: &str,
    mut read: impl FnMut(&'a ObjectRecord, &'a ObjectVersion, bool) -> Result<T>,
) -> Result<Vec<T>> {
    let mut pending = vec![(object_id.to_owned(), version_id.to_owned())];
    let mut versions = BTreeMap::new();
    let mut component_owners = BTreeMap::new();
    let mut file_owners = BTreeMap::new();
    let mut version_owners = BTreeMap::new();
    while let Some((object_id, version_id)) = pending.pop() {
        let key = (object_id.clone(), version_id.clone());
        if versions.contains_key(&key) {
            continue;
        }
        let object = catalog
            .get(&object_id)
            .with_context(|| format!("IMPORT_REFERENCE_MISSING: {object_id}/{version_id}"))?;
        let matching: Vec<_> = object
            .versions
            .iter()
            .filter(|version| version.version_id == version_id)
            .collect();
        ensure!(
            matching.len() == 1,
            "IMPORT_VERSION_MISSING_OR_DUPLICATE: {object_id}/{version_id}"
        );
        let checked = read(object, matching[0], !versions.is_empty())?;
        let manifest = checked.borrow();
        owner(&mut version_owners, &version_id, &object_id, "VERSION")?;
        for component in &manifest.components {
            owner(
                &mut component_owners,
                &component.id,
                &object_id,
                "COMPONENT",
            )?;
        }
        for file in &manifest.files {
            owner(
                &mut file_owners,
                &file.path.to_lowercase(),
                &object_id,
                "FILE",
            )?;
        }
        for reference in &manifest.references {
            pending.push((
                reference.object_id.clone(),
                reference
                    .version_id
                    .clone()
                    .context("IMPORT_REFERENCE_NOT_PINNED")?,
            ));
        }
        versions.insert(key, checked);
    }
    Ok(versions.into_values().collect())
}

fn owner(
    owners: &mut BTreeMap<String, String>,
    id: &str,
    object_id: &str,
    kind: &str,
) -> Result<()> {
    if let Some(existing) = owners.insert(id.to_owned(), object_id.to_owned()) {
        ensure!(
            existing == object_id,
            "IMPORT_{kind}_OWNER_CONFLICT: {id}: {existing}/{object_id}"
        );
    }
    Ok(())
}

const BROWSE_MEMO_BYTES: usize = 128 * 1024;
type ManifestKey<'a> = (&'a ObjectRecord, &'a ObjectVersion);

fn same_key(left: ManifestKey<'_>, right: ManifestKey<'_>) -> bool {
    std::ptr::eq(left.0, right.0) && std::ptr::eq(left.1, right.1)
}

// Keeping fresh rows inline avoids boxing every noncached version.
#[allow(clippy::large_enum_variant)]
enum BrowseManifest {
    Fresh(VersionManifest),
    Shared(Rc<VersionManifest>),
}

impl Borrow<VersionManifest> for BrowseManifest {
    fn borrow(&self) -> &VersionManifest {
        match self {
            Self::Fresh(manifest) => manifest,
            Self::Shared(manifest) => manifest,
        }
    }
}

impl Serialize for BrowseManifest {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let manifest: &VersionManifest = self.borrow();
        manifest.serialize(serializer)
    }
}

/// One successfully checked dependency from this immutable catalog only.
/// Choosing the first eligible repeat avoids evicting or growing the cache.
#[derive(Default)]
struct BrowseMemo<'a> {
    previous: Option<ManifestKey<'a>>,
    disabled: bool,
    saved: Option<(ManifestKey<'a>, Rc<VersionManifest>)>,
}

impl<'a> BrowseMemo<'a> {
    fn read(
        &mut self,
        object: &'a ObjectRecord,
        version: &'a ObjectVersion,
        dependency: bool,
    ) -> Result<BrowseManifest> {
        let key = (object, version);
        if dependency {
            if let Some((saved, manifest)) = &self.saved {
                if same_key(*saved, key) {
                    return Ok(BrowseManifest::Shared(Rc::clone(manifest)));
                }
            }
        }
        let manifest = object_version_manifest::read(object, version)?;
        if dependency && self.saved.is_none() && !self.disabled {
            if self
                .previous
                .is_some_and(|previous| same_key(previous, key))
            {
                if fits_browse_memo(&manifest) {
                    let manifest = Rc::new(manifest);
                    self.saved = Some((key, Rc::clone(&manifest)));
                    return Ok(BrowseManifest::Shared(manifest));
                }
                // Fall back to the original owned selector for the rest of
                // this browse rather than sizing large histories again.
                self.disabled = true;
            }
            self.previous = Some(key);
        }
        Ok(BrowseManifest::Fresh(manifest))
    }
}

fn fits_browse_memo(manifest: &VersionManifest) -> bool {
    // Estimate from owned capacities, not serialized bytes; an oversized
    // manifest is still completely checked, only not retained between roots.
    let base = [
        size_of::<VersionManifest>() + 2 * size_of::<usize>(),
        manifest.tags.capacity().saturating_mul(size_of::<String>()),
        manifest
            .files
            .capacity()
            .saturating_mul(size_of::<VersionFile>()),
        manifest
            .components
            .capacity()
            .saturating_mul(size_of::<ObjectComponent>()),
        manifest
            .references
            .capacity()
            .saturating_mul(size_of::<ObjectReference>()),
        manifest.project_id.capacity(),
        manifest.object_id.capacity(),
        manifest.version_id.capacity(),
        manifest.name.capacity(),
        manifest.category.capacity(),
    ];
    let strings = manifest
        .tags
        .iter()
        .chain(manifest.thumbnail_path.iter())
        .chain(manifest.parent_object_id.iter())
        .chain(
            manifest
                .files
                .iter()
                .flat_map(|file| [&file.path, &file.role, &file.sha256]),
        )
        .chain(
            manifest
                .components
                .iter()
                .flat_map(|item| [&item.id, &item.kind, &item.name]),
        )
        .chain(manifest.references.iter().flat_map(|item| {
            [&item.project_id, &item.object_id]
                .into_iter()
                .chain(item.version_id.iter())
        }));
    base.into_iter()
        .chain(strings.map(String::capacity))
        .fold(0, usize::saturating_add)
        <= BROWSE_MEMO_BYTES
}

pub(crate) fn inspect(objects: &[ObjectRecord], project_id: &str) -> Vec<ImportVersion> {
    let catalog = catalog_index(objects, project_id).map_err(|error| error.to_string());
    let mut memo = BrowseMemo::default();
    let mut result = Vec::new();
    for object in objects {
        for version in &object.versions {
            let (source_digest, blocker) = match &catalog {
                Ok(index) if !memo.disabled => match collect_indexed(
                    index,
                    &object.id,
                    &version.version_id,
                    |object, version, dependency| memo.read(object, version, dependency),
                )
                .and_then(|versions| digest(&versions))
                {
                    Ok(digest) => (Some(digest), None),
                    Err(error) => (None, Some(error.to_string())),
                },
                Ok(index) => match select_indexed(index, &object.id, &version.version_id, false) {
                    Ok(selection) => (Some(selection.digest), None),
                    Err(error) => (None, Some(error.to_string())),
                },
                Err(blocker) => (None, Some(blocker.clone())),
            };
            result.push(ImportVersion {
                object_id: object.id.clone(),
                version_id: version.version_id.clone(),
                source_digest,
                blocker,
            });
        }
    }
    result
}

#[cfg(test)]
#[path = "object_import_snapshot_tests.rs"]
mod tests;
