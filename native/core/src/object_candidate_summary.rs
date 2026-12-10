use super::{Request, Rule, Source};
use crate::object_catalog::ObjectRecord;
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const DIRECT_OWNER_PATHS: usize = 8;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct FileChange {
    pub path: String,
    pub before: Option<String>,
    pub after: Option<String>,
    pub owners: Vec<String>,
    pub reference: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Stage {
    pub task_id: String,
    pub title: String,
    pub revision: u64,
    pub status: String,
    pub acceptance: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Reference {
    pub object_id: String,
    pub version_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Report {
    pub schema_version: u32,
    pub request: Request,
    pub time: String,
    pub source_digest: String,
    pub output_digest: String,
    pub baseline_version_id: Option<String>,
    pub accepted_version_id_at_claim: Option<String>,
    pub accepted_version_id_at_review: Option<String>,
    pub object_revision_at_claim: u64,
    pub object_revision_at_review: u64,
    pub stages: Vec<Stage>,
    pub references: Vec<Reference>,
    pub files: Vec<FileChange>,
    pub rules: Vec<Rule>,
    pub blockers: Vec<String>,
}

#[derive(Default)]
struct Owners<'a> {
    last_object: Option<usize>,
    ids: Vec<&'a str>,
}

fn owner_index<'a>(
    paths: &BTreeSet<&String>,
    objects: &'a [ObjectRecord],
) -> BTreeMap<String, Owners<'a>> {
    // Index only candidate paths, not every asset name in the project.
    let mut index: BTreeMap<_, Owners<'_>> = paths
        .iter()
        .map(|path| (path.to_lowercase(), Owners::default()))
        .collect();
    for (position, object) in objects.iter().enumerate() {
        let mut remaining = index.len();
        for file in &object.files {
            let Some(owners) = index.get_mut(&file.path.to_lowercase()) else {
                continue;
            };
            // Original scans used any() per row. Do not dedupe historical
            // rows by logical id or let aliases add one row more than once.
            if owners.last_object != Some(position) {
                owners.last_object = Some(position);
                owners.ids.push(&object.id);
                remaining -= 1;
                if remaining == 0 {
                    break;
                }
            }
        }
    }
    index
}

pub(super) fn build(
    source: &Source,
    request: &Request,
    rules: Vec<Rule>,
    time: String,
    schema_version: u32,
) -> Result<Report> {
    ensure!(
        matches!(schema_version, 1 | 2),
        "OBJECT_CANDIDATE_SCHEMA_UNSUPPORTED"
    );
    let records = &source.records;
    let baseline = records
        .preparation
        .baseline
        .as_ref()
        .context("OBJECT_BASELINE_REQUIRED")?;
    let before = crate::object_run_baseline::snapshot(&baseline.versions)?;
    let attempt = records
        .attempt
        .as_ref()
        .context("OBJECT_ATTEMPT_NOT_FOUND")?;
    let after = attempt
        .output
        .as_ref()
        .context("OBJECT_CHECK_OUTPUT_REQUIRED")?;
    // Reconstruct v1 exactly when verifying immutable historical receipts.
    let mut blockers = if schema_version == 1 {
        vec![
            "FINAL_FINE_OWNER_ACCEPTANCE_REQUIRED".into(),
            "FEEDBACK_REVIEW_UNAVAILABLE".into(),
            "PUBLICATION_NOT_IMPLEMENTED".into(),
        ]
    } else {
        vec![
            "FINAL_FINE_OWNER_ACCEPTANCE_REQUIRED".into(),
            "PUBLICATION_CONFIRMATION_REQUIRED".into(),
        ]
    };
    if rules.iter().any(|rule| !rule.passed) {
        blockers.push("TECHNICAL_CHECK_FAILED".into());
    }
    if baseline.accepted_version_id_at_claim != records.accepted_version_id {
        blockers.push("ACCEPTED_VERSION_DRIFT".into());
    }
    if baseline.object_revision_at_claim != records.object.revision {
        blockers.push("OBJECT_REVISION_DRIFT".into());
    }
    let references: Vec<_> = baseline
        .reference_versions(&records.object.id)
        .map(|version| Reference {
            object_id: version.object_id.clone(),
            version_id: version.version_id.clone(),
        })
        .collect();
    if records.object.references.iter().any(|reference| {
        !references.iter().any(|frozen| {
            frozen.object_id == reference.object_id
                && Some(&frozen.version_id) == reference.version_id.as_ref()
        })
    }) {
        blockers.push("REFERENCE_CLOSURE_REVIEW_REQUIRED".into());
    }
    let fixed_paths: BTreeSet<_> = baseline
        .reference_versions(&records.object.id)
        .flat_map(|version| version.files.iter().map(|file| file.path.to_lowercase()))
        .collect();
    let paths: BTreeSet<_> = before.keys().chain(after.keys()).collect();
    let index = (paths.len() > DIRECT_OWNER_PATHS).then(|| owner_index(&paths, &source.objects));
    let mut files = Vec::new();
    for path in paths {
        let folded = path.to_lowercase();
        let owners: Vec<_> = match &index {
            Some(index) => index
                .get(&folded)
                .into_iter()
                .flat_map(|owners| &owners.ids)
                .map(|id| (*id).to_owned())
                .collect(),
            None => source
                .objects
                .iter()
                .filter(|object| {
                    object
                        .files
                        .iter()
                        .any(|file| file.path.to_lowercase() == folded)
                })
                .map(|object| object.id.clone())
                .collect(),
        };
        let reference = fixed_paths.contains(&folded);
        // Show unchanged files too: ownership and reference closure cover the whole candidate.
        if !reference && (owners.len() != 1 || owners[0] != records.object.id) {
            blockers.push(format!("FILE_OWNERSHIP_REVIEW_REQUIRED: {path}"));
        }
        if reference && before.get(path) != after.get(path) {
            blockers.push(format!("FIXED_REFERENCE_CHANGED: {path}"));
        }
        files.push(FileChange {
            path: path.clone(),
            before: before.get(path).cloned(),
            after: after.get(path).cloned(),
            owners,
            reference,
        });
    }
    drop(index);
    Ok(Report {
        schema_version,
        request: request.clone(),
        time,
        source_digest: digest_source(source)?,
        output_digest: crate::framework_checks::digest(after)?,
        baseline_version_id: baseline.resolved_version_id.clone(),
        accepted_version_id_at_claim: baseline.accepted_version_id_at_claim.clone(),
        accepted_version_id_at_review: records.accepted_version_id.clone(),
        object_revision_at_claim: baseline.object_revision_at_claim,
        object_revision_at_review: records.object.revision,
        stages: source
            .fines
            .iter()
            .map(|fine| Stage {
                task_id: fine.id.clone(),
                title: fine.title.clone(),
                revision: fine.revision,
                status: fine.status.clone(),
                acceptance: fine.acceptance.clone(),
            })
            .collect(),
        references,
        files,
        rules,
        blockers,
    })
}

fn digest_source(source: &impl serde::Serialize) -> Result<String> {
    use sha2::{Digest, Sha256};
    use std::io::{BufWriter, Write};

    // Keep the original compact JSON byte sequence without materializing a
    // second copy of the complete frozen catalog and attempt history.
    let mut hasher = Sha256::new();
    {
        let mut writer = BufWriter::with_capacity(4 * 1024, &mut hasher);
        serde_json::to_writer(&mut writer, source)?;
        writer.flush()?;
    }
    Ok(format!("{:x}", hasher.finalize()))
}

#[cfg(test)]
mod digest_tests {
    use super::*;
    use serde::ser::SerializeSeq;
    use serde_json::json;

    #[test]
    fn candidate_source_digest_preserves_compact_json_and_serialization_errors() -> Result<()> {
        let snapshot = json!({
            "z": "引号 \"，换行\r\n 和 \u{0}、🙂".repeat(400),
            "a": {"evidence": [-0.0, 0.0, i64::MIN, u64::MAX, f64::from_bits(1), null]},
        });
        assert_eq!(
            digest_source(&snapshot)?,
            crate::framework_checks::digest(&snapshot)?
        );

        struct InvalidEvidence;
        impl Serialize for InvalidEvidence {
            fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
                let mut sequence = serializer.serialize_seq(None)?;
                sequence.serialize_element(&"ordinary prefix".repeat(400))?;
                Err(serde::ser::Error::custom("invalid frozen evidence"))
            }
        }
        let old = crate::framework_checks::digest(&InvalidEvidence).unwrap_err();
        let new = digest_source(&InvalidEvidence).unwrap_err();
        assert!(new.is::<serde_json::Error>());
        assert_eq!(format!("{new:#}"), format!("{old:#}"));
        Ok(())
    }
}
