use super::super::{
    evidence::png_receipt,
    model::{Evidence, Run},
    repository,
};
use crate::files::safe_path;
use anyhow::{anyhow, ensure, Context, Result};
use serde::Deserialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::File,
    io::{self, Read},
    path::Path,
};

// Each replay can publish up to hundreds of frames with node and source
// references; cap the entire renderer-owned record, not just individual frames.
const MAX_RECORD_BYTES: u64 = 128 * 1024 * 1024;

fn record_file(output: &Path) -> Result<Option<File>> {
    let path = safe_path(output, "record.json")?;
    let file = match File::open(path) {
        Ok(file) => file,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    let metadata = file.metadata()?;
    ensure!(
        metadata.is_file(),
        "Visual capture record is not a regular file"
    );
    ensure!(
        metadata.len() <= MAX_RECORD_BYTES,
        "Visual capture record exceeds size limit"
    );
    Ok(Some(file))
}

fn read_record(output: &Path) -> Result<Option<Value>> {
    record_file(output)?
        .map(|file| parse(file, MAX_RECORD_BYTES))
        .transpose()
}

fn parse(input: impl Read, byte_limit: u64) -> Result<Value> {
    deserialize_record(&read_payload(input, byte_limit)?)
}

fn read_payload(input: impl Read, byte_limit: u64) -> Result<Vec<u8>> {
    let mut bytes = vec![];
    input
        .take(byte_limit.saturating_add(1))
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() as u64 <= byte_limit,
        "Visual capture record exceeds size limit"
    );
    Ok(bytes)
}

fn deserialize_record(bytes: &[u8]) -> Result<Value> {
    serde_json::from_slice(bytes).context("Invalid visual capture record")
}

pub(super) fn collect(output: &Path, run: &mut Run) -> Result<()> {
    if let Some(record) = read_record(output)? {
        apply(output, run, &record, false)?;
    }
    Ok(())
}

#[derive(Default)]
pub(super) struct ProgressReader {
    applied: Option<[u8; 32]>,
}

impl ProgressReader {
    /// Returns whether this poll actually parsed and applied a snapshot.
    pub(super) fn collect(&mut self, output: &Path, run: &mut Run) -> Result<bool> {
        // Invalidate on missing data or any read, parse, or application error.
        // The next request or retry then parses even if the old bytes return.
        let previous = self.applied.take();
        let Some(file) = record_file(output)? else {
            return Ok(false);
        };
        let bytes = read_payload(file, MAX_RECORD_BYTES)?;
        let digest: [u8; 32] = Sha256::digest(&bytes).into();
        let changed = previous != Some(digest);
        if changed {
            let record = deserialize_record(&bytes)?;
            apply(output, run, &record, false)?;
        }
        self.applied = Some(digest);
        Ok(changed)
    }
}

/// Read exactly one final record. The caller uses this same value for the
/// completion gate and video timeline, not a separately opened renderer file.
pub(super) fn finish(output: &Path, run: &mut Run) -> Result<Option<Value>> {
    let record = read_record(output)?;
    if let Some(record) = &record {
        apply(output, run, record, true)?;
    }
    Ok(record)
}

fn apply(output: &Path, run: &mut Run, record: &Value, final_record: bool) -> Result<()> {
    let items = record["evidence"]
        .as_array()
        .context("Missing capture records")?;
    let config = &run.flow.as_ref().context("Missing flow")?.definition.config;
    let size = (config.width, config.height);
    let existing: BTreeMap<_, _> = run
        .evidence
        .iter()
        .map(|item| (item.file.as_str(), item))
        .collect();
    let mut listed = BTreeSet::new();
    let mut added = vec![];
    for item in items {
        let file = item["file"].as_str().context("Missing capture filename")?;
        ensure!(listed.insert(file), "Duplicate capture file: {file}");
        let previous = existing.get(file).copied();
        if previous.is_some() && !final_record {
            continue;
        }
        let point = item["point"].as_str().context("Missing capture point")?;
        let start = item["start"].as_f64().context("Missing capture time")?;
        let end = item["end"].as_f64().context("Missing capture time")?;
        let references = Vec::deserialize(&item["references"])?;
        let state = &item["state"];
        if let Some(previous) = previous {
            ensure!(
                previous.kind == "image"
                    && previous.point == point
                    && previous.start == start
                    && previous.end == end
                    && previous.references == references
                    && &previous.state == state,
                "Final visual record changed a published frame: {file}"
            );
            continue;
        }
        let path = safe_path(output, file)?;
        let sha256 = png_receipt::certify(&path, size)
            .map_err(|error| anyhow!("Could not verify captured PNG {file}: {error:#}"))?;
        added.push(Evidence {
            id: repository::id(),
            file: file.into(),
            sha256,
            kind: "image".into(),
            point: point.into(),
            start,
            end,
            references,
            state: state.clone(),
        });
    }
    if final_record {
        for item in run.evidence.iter().filter(|item| item.kind == "image") {
            ensure!(
                listed.contains(item.file.as_str()),
                "Final visual record removed a published frame: {}",
                item.file
            );
        }
    }
    run.completed_steps = record["completedSteps"].as_u64().unwrap_or(0) as usize;
    run.evidence.extend(added);
    Ok(())
}

#[cfg(test)]
mod tests;
