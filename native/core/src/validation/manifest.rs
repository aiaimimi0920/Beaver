use super::{flow::Definition, model::Flow, repository, requests};
use crate::{
    files::{Files, Snapshot},
    store::Store,
};
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::BTreeSet,
    fs::File,
    io::{self, Read},
    path::Path,
};

const MANIFEST_LIMIT: u64 = 2 * 1024 * 1024;

/// Read the existing manifest input through one handle, retaining one byte
/// beyond the accepted limit to distinguish exact-limit content from overflow.
pub(super) fn read_manifest_bytes(path: &Path) -> io::Result<Vec<u8>> {
    let file = File::open(path)?;
    let capacity = file
        .metadata()
        .map(|metadata| metadata.len().min(MANIFEST_LIMIT + 1) as usize)
        .unwrap_or_default();
    let mut bytes = Vec::with_capacity(capacity);
    file.take(MANIFEST_LIMIT + 1).read_to_end(&mut bytes)?;
    Ok(bytes)
}

pub(super) fn check_manifest_size(bytes: &[u8]) -> Result<()> {
    if bytes.len() as u64 > MANIFEST_LIMIT {
        bail!("Validation manifest exceeds 2 MiB");
    }
    Ok(())
}

/// Validate the entire manifest before writing any revisions. Unchanged manifests
/// must not undo a flow revision made through the user interface.
pub fn import_manifest(
    store: &mut Store,
    files: &Files,
    project_id: &str,
    snapshot: &Snapshot,
) -> Result<Vec<Flow>> {
    let Some(hash) = snapshot.get("beaver.validation.json") else {
        return Ok(vec![]);
    };
    if store
        .get::<Value>("validationManifest", project_id)?
        .is_some_and(|v| v["hash"] == *hash)
    {
        return repository::flows(store, project_id);
    }
    let bytes = read_manifest_bytes(&files.blob(hash)?)?;
    check_manifest_size(&bytes)?;
    let mut manifest: Value = serde_json::from_slice(&bytes)?;
    if manifest["schemaVersion"] != 1 {
        bail!("Unsupported beaver.validation.json schemaVersion");
    }
    let mut definitions: Vec<Definition> = serde_json::from_value(
        manifest
            .get_mut("flows")
            .map(std::mem::take)
            .unwrap_or_default(),
    )
    .context("Invalid validation flows")?;
    if definitions.len() > 200 {
        bail!("At most 200 flows are supported per manifest");
    }
    let mut keys = BTreeSet::new();
    for definition in &mut definitions {
        if definition.roaming.is_some() && definition.steps.is_empty() {
            super::roaming::generate(definition, definition.config.seed)?;
        }
        definition.validate()?;
        for task_id in &definition.task_ids {
            let task: Value = repository::get(store, "task", task_id)?;
            anyhow::ensure!(
                task["projectId"] == project_id,
                "Flow task belongs to another project"
            );
        }
        if !keys.insert(definition.key.clone()) {
            bail!("Duplicate flow key: {}", definition.key);
        }
    }
    let existing = repository::flows(store, project_id)?;
    let mut records = vec![];
    let mut result = vec![];
    for definition in definitions {
        let current = existing.iter().find(|f| f.definition.key == definition.key);
        if let Some(current) = current.filter(|f| f.definition == definition) {
            result.push(current.clone());
            continue;
        }
        let reason = manifest["revisionReason"]
            .as_str()
            .unwrap_or("Updated by delivered game manifest");
        let flow = repository::prepare_flow(
            store,
            project_id,
            definition,
            current.map_or(0, |f| f.revision),
            reason,
        )?;
        records.extend(repository::flow_records(&flow)?);
        result.push(flow);
    }
    records.push((
        "validationManifest",
        project_id.into(),
        json!({"hash":hash,"at":repository::now()}),
    ));
    requests::commit(store, records)?;
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use sha2::{Digest, Sha256};
    use std::fs;

    #[test]
    fn manifest_read_keeps_exact_limit_bytes_and_rejects_oversize() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let path = dir.path().join("beaver.validation.json");
        assert_eq!(
            read_manifest_bytes(&path).unwrap_err().kind(),
            io::ErrorKind::NotFound
        );
        for length in [38, MANIFEST_LIMIT as usize - 1, MANIFEST_LIMIT as usize] {
            let mut manifest = b"{\"schemaVersion\":1,\"flows\":[]}".to_vec();
            manifest.resize(length, b' ');
            fs::write(&path, &manifest)?;
            let data = read_manifest_bytes(&path)?;
            check_manifest_size(&data)?;
            assert_eq!(data, manifest);
            assert_eq!(Sha256::digest(&data), Sha256::digest(fs::read(&path)?));
            assert_eq!(serde_json::from_slice::<Value>(&data)?["schemaVersion"], 1);
        }
        let file = fs::OpenOptions::new().write(true).open(&path)?;
        file.set_len(MANIFEST_LIMIT + 1)?;
        assert_eq!(
            check_manifest_size(&read_manifest_bytes(&path)?)
                .unwrap_err()
                .to_string(),
            "Validation manifest exceeds 2 MiB"
        );
        file.set_len(MANIFEST_LIMIT * 8)?;
        let data = read_manifest_bytes(&path)?;
        assert_eq!(data.len() as u64, MANIFEST_LIMIT + 1);
        assert!(check_manifest_size(&data).is_err());
        assert_eq!(file.metadata()?.len(), MANIFEST_LIMIT * 8);
        assert!(read_manifest_bytes(dir.path()).is_err());
        Ok(())
    }
}

#[cfg(test)]
#[path = "manifest_import_tests.rs"]
mod import_tests;
