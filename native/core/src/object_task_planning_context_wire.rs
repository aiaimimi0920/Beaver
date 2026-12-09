//! Lower only the provider payload. Stored planning evidence stays fully expanded.
use anyhow::{Context, Result};
use serde::Serialize;
use serde_json::{Map, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    io,
};

const MIN_SAVING_BYTES: usize = 1024;
const FILES: &str = "/manifest/files";
const FORMAT: &str = "historyFileEncoding";
const REFERENCE: &str = "sameFileAsNewest";

const ENCODING: &str = concat!(
    "An older manifest file entry with sameFileAsNewest is the exact full file row ",
    "with that path in the same object's last listed version. Use literal rows as-is. ",
    "This does not change version IDs, order, or acceptance.",
);

#[derive(Default)]
struct ByteCount(usize);

impl io::Write for ByteCount {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.0 = self
            .0
            .checked_add(bytes.len())
            .ok_or_else(|| io::Error::other("OBJECT_PLANNING_CONTEXT_SIZE_OVERFLOW"))?;
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn encoded_size(value: &(impl Serialize + ?Sized)) -> Result<i128> {
    let mut count = ByteCount::default();
    serde_json::to_writer(&mut count, value)?;
    Ok(count.0 as i128)
}

#[derive(Default)]
struct Edits {
    rows: Vec<(usize, usize, usize)>,
    savings: i128,
}

impl Edits {
    fn add_savings(&mut self, delta: i128) -> Result<()> {
        self.savings = self
            .savings
            .checked_add(delta)
            .context("OBJECT_PLANNING_CONTEXT_SIZE_OVERFLOW")?;
        Ok(())
    }

    fn apply(self, prompt: &mut Value) {
        for (object, version, file) in self.rows {
            let row = &mut prompt["project"]["objects"][object]["versions"][version]["manifest"]
                ["files"][file];
            let mut replacement = Map::new();
            replacement.insert(REFERENCE.into(), row["path"].take());
            *row = Value::Object(replacement);
        }
        prompt[FORMAT] = Value::String(ENCODING.into());
    }
}

pub(super) fn compact(mut prompt: Value) -> Result<Value> {
    let originals = rows(&prompt["project"]["objects"]);
    if !originals
        .iter()
        .any(|object| rows(&object["versions"]).len() > 1)
    {
        return Ok(prompt);
    }
    let pinned = pinned_versions(&prompt);
    let mut edits = Edits::default();
    // A singleton alias contains only the encoded key and path, a colon
    // and two braces. Replacing an array element leaves separators unchanged.
    let alias_overhead = encoded_size(REFERENCE)? + 3;
    for (object_index, object) in originals.iter().enumerate() {
        find_matches(
            rows(&object["versions"]),
            &pinned,
            |version, file, row, path| {
                edits.add_savings(encoded_size(row)? - alias_overhead - encoded_size(path)?)?;
                edits.rows.push((object_index, version, file));
                Ok(())
            },
        )?;
    }
    if edits.rows.is_empty() {
        return Ok(prompt);
    }

    let metadata_size = encoded_size(ENCODING)?;
    edits.add_savings(if let Some(existing) = prompt.get(FORMAT) {
        encoded_size(existing)? - metadata_size
    } else {
        // The root already contains the project, so add a comma and colon.
        -(encoded_size(FORMAT)? + metadata_size + 2)
    })?;
    if edits.savings >= MIN_SAVING_BYTES as i128 {
        edits.apply(&mut prompt);
    }
    Ok(prompt)
}

fn rows(value: &Value) -> &[Value] {
    value.as_array().map(Vec::as_slice).unwrap_or_default()
}

fn pinned_versions(prompt: &Value) -> BTreeSet<&str> {
    rows(&prompt["draft"]["tasks"])
        .iter()
        .filter_map(|task| task["baseline"]["selectedVersionId"].as_str())
        .chain(
            rows(&prompt["project"]["tasks"])
                .iter()
                .filter_map(|task| task["identity"]["baseline"]["selectedVersionId"].as_str()),
        )
        .chain(
            rows(&prompt["project"]["runs"])
                .iter()
                .filter(|run| !matches!(run["status"].as_str(), Some("accepted" | "cancelled")))
                .filter_map(|run| run["baselineVersionId"].as_str()),
        )
        .collect()
}

fn files(version: &Value) -> Option<&[Value]> {
    if version["manifest"]["schemaVersion"] != 1 || !version["versionId"].is_string() {
        return None;
    }
    let rows = version.pointer(FILES)?.as_array()?;
    let mut paths = BTreeSet::new();
    rows.iter()
        .all(|row| {
            row.as_object().is_some_and(|object| object.len() == 4)
                && row["path"]
                    .as_str()
                    .is_some_and(|path| !path.is_empty() && paths.insert(path))
                && row["role"].is_string()
                && row["bytes"].as_u64().is_some()
                && row["sha256"].is_string()
        })
        .then_some(rows.as_slice())
}

fn find_matches(
    versions: &[Value],
    pinned: &BTreeSet<&str>,
    mut matched: impl FnMut(usize, usize, &Value, &str) -> Result<()>,
) -> Result<()> {
    if !versions.iter().all(|version| files(version).is_some()) {
        return Ok(());
    }
    // Capture appends versions; this is solely a file-reference anchor, never
    // a guess about acceptance order. Preserve a sole accepted baseline too.
    let mut accepted = versions
        .iter()
        .enumerate()
        .filter_map(|(idx, version)| (version["manifest"]["status"] == "accepted").then_some(idx));
    let only_accepted = accepted.next().filter(|_| accepted.next().is_none());
    let Some((newest, history)) = versions.split_last() else {
        return Ok(());
    };
    let base: BTreeMap<_, _> = files(newest)
        .expect("validated manifest")
        .iter()
        .map(|file| (file["path"].as_str().expect("validated path"), file))
        .collect();
    for (version_index, version) in history.iter().enumerate() {
        if only_accepted == Some(version_index)
            || pinned.contains(version["versionId"].as_str().expect("validated version"))
        {
            continue;
        }
        for (file_index, file) in rows(&version["manifest"]["files"]).iter().enumerate() {
            let path = file["path"].as_str().expect("validated path");
            if base.get(path).is_some_and(|original| *original == file) {
                matched(version_index, file_index, file, path)?;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
#[path = "object_task_planning_context_wire_tests.rs"]
mod tests;
