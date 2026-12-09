//! Recover acceptance order from committed command evidence, not capture order.
use super::{digest, CommandResult, Receipt, KIND};
use crate::{
    object_catalog::{ObjectRecord, ObjectVersion},
    object_version_acceptance::AcceptanceRequest,
    object_version_manifest::{self, VersionStatus},
};
use anyhow::{ensure, Context, Result};
use rusqlite::{params, Connection};
use std::collections::{BTreeMap, BTreeSet};

pub(crate) fn latest_accepted(
    connection: &Connection,
    object: &ObjectRecord,
) -> Result<Option<String>> {
    latest_in(connection, object, false)
}

/// A frozen claim may precede later metadata or acceptance commands. Recover its
/// exact projection from committed history without treating the current pointer as historical.
pub(crate) fn accepted_at_revision(
    connection: &Connection,
    object: &ObjectRecord,
    revision: u64,
) -> Result<Option<String>> {
    ensure!(
        revision <= object.revision,
        "OBJECT_BASELINE_CLAIM_REVISION_INVALID"
    );
    if revision == object.revision {
        return latest_accepted(connection, object);
    }
    let mut statement = connection.prepare(
        "SELECT value FROM entities WHERE kind=? AND json_extract(value,'$.result.object.id')=? AND json_extract(value,'$.result.object.revision')=?",
    )?;
    let sql_revision = i64::try_from(revision).context("OBJECT_BASELINE_CLAIM_REVISION_INVALID")?;
    let projections = statement
        .query_map(params![KIND, object.id, sql_revision], |row| {
            row.get::<_, String>(0)
        })?
        .map(|row| Ok(serde_json::from_str::<Receipt>(&row?)?.result.object))
        .collect::<Result<Vec<_>>>()?;
    ensure!(
        projections.len() == 1,
        "OBJECT_BASELINE_CLAIM_HISTORY_MISSING"
    );
    let historical = &projections[0];
    ensure!(
        historical.id == object.id
            && historical.project_id == object.project_id
            && historical.revision == revision,
        "OBJECT_BASELINE_CLAIM_HISTORY_INVALID"
    );
    latest_in(connection, historical, true)
}

fn latest_in(
    connection: &Connection,
    object: &ObjectRecord,
    historical: bool,
) -> Result<Option<String>> {
    let accepted = accepted_versions(object)?;
    let mut statement = connection.prepare(
        "SELECT id,value FROM entities WHERE kind=? AND json_extract(value,'$.result.object.id')=?",
    )?;
    let rows = statement.query_map(params![KIND, object.id], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
    })?;
    // Every accepted revision must be unique, but only the newest projection
    // is needed after the whole scan. Each result carries its full version list.
    let mut revisions = BTreeSet::new();
    let mut latest: Option<CommandResult> = None;
    for row in rows {
        let (key, json) = row?;
        let receipt: Receipt = serde_json::from_str(&json)?;
        let result = receipt.result;
        ensure!(
            result.project_id == object.project_id
                && result.object.project_id == object.project_id
                && result.object.id == object.id
                && key == digest(&(&result.project_id, &result.request_id))?,
            "OBJECT_RECEIPT_IDENTITY_MISMATCH"
        );
        if historical && result.object.revision > object.revision {
            continue;
        }
        let Some(version_id) = &result.version_id else {
            continue;
        };
        let version = result
            .object
            .versions
            .iter()
            .find(|version| &version.version_id == version_id)
            .context("OBJECT_ACCEPTANCE_HISTORY_INVALID")?;
        if object_version_manifest::read_version(&result.object, version)?.status
            != VersionStatus::Accepted
        {
            continue;
        }
        let revision = result.object.revision;
        ensure!(
            revision > 0 && revision <= object.revision,
            "OBJECT_ACCEPTANCE_HISTORY_INVALID"
        );
        let request = AcceptanceRequest {
            project_id: result.project_id.clone(),
            request_id: result.request_id.clone(),
            object_id: object.id.clone(),
            version_id: version_id.clone(),
            expected_revision: revision - 1,
        };
        ensure!(
            receipt.input_digest == digest(&("accept", &request))?
                && accepted.get(version_id.as_str()).copied() == Some(version),
            "OBJECT_ACCEPTANCE_HISTORY_INVALID"
        );
        ensure!(
            revisions.insert(revision),
            "OBJECT_ACCEPTANCE_HISTORY_INVALID"
        );
        if latest
            .as_ref()
            .is_none_or(|entry| entry.object.revision < revision)
        {
            latest = Some(result);
        }
    }
    if let Some(latest) = latest {
        ensure!(
            accepted_versions(&latest.object)? == accepted,
            "OBJECT_ACCEPTANCE_ORDER_AMBIGUOUS"
        );
        return Ok(latest.version_id);
    }
    ensure!(accepted.len() <= 1, "OBJECT_ACCEPTANCE_ORDER_AMBIGUOUS");
    Ok(accepted.keys().next().map(|id| (*id).to_owned()))
}

fn accepted_versions(object: &ObjectRecord) -> Result<BTreeMap<&str, &ObjectVersion>> {
    let mut accepted = BTreeMap::new();
    let mut ids = std::collections::HashSet::new();
    for version in &object.versions {
        ensure!(
            ids.insert(&version.version_id),
            "OBJECT_ACCEPTANCE_HISTORY_INVALID"
        );
        if object_version_manifest::read_frozen_version(object, version)?.status
            == VersionStatus::Accepted
        {
            accepted.insert(version.version_id.as_str(), version);
        }
    }
    Ok(accepted)
}

#[cfg(test)]
#[path = "object_acceptance_history_tests.rs"]
mod tests;
