//! Lower only the provider payload. Stored planning evidence stays fully expanded.
use anyhow::Result;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const MIN_SAVING_BYTES: usize = 1024;
const FILES: &str = "/manifest/files";
const FORMAT: &str = "historyFileEncoding";
const REFERENCE: &str = "sameFileAsNewest";

pub(super) fn compact(prompt: Value) -> Result<Value> {
    let originals = rows(&prompt["project"]["objects"]);
    if !originals
        .iter()
        .any(|object| rows(&object["versions"]).len() > 1)
    {
        return Ok(prompt);
    }

    let pinned = pinned_versions(&prompt);
    let mut compact = prompt.clone();
    let mut changed = false;
    for object in compact["project"]["objects"]
        .as_array_mut()
        .into_iter()
        .flatten()
    {
        if let Some(versions) = object.get_mut("versions").and_then(Value::as_array_mut) {
            changed |= compact_versions(versions, &pinned);
        }
    }
    if !changed {
        return Ok(prompt);
    }
    compact[FORMAT] = json!(concat!(
        "An older manifest file entry with sameFileAsNewest is the exact full file row ",
        "with that path in the same object's last listed version. Use literal rows as-is. ",
        "This does not change version IDs, order, or acceptance.",
    ));
    let original_bytes = serde_json::to_vec(&prompt)?.len();
    let compact_bytes = serde_json::to_vec(&compact)?.len();
    Ok(
        if original_bytes.saturating_sub(compact_bytes) >= MIN_SAVING_BYTES {
            compact
        } else {
            prompt
        },
    )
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

fn compact_versions(versions: &mut [Value], pinned: &BTreeSet<&str>) -> bool {
    if !versions.iter().all(|version| files(version).is_some()) {
        return false;
    }
    // Capture appends versions; this is solely a file-reference anchor, never
    // a guess about acceptance order. Preserve a sole accepted baseline too.
    let mut accepted = versions
        .iter()
        .enumerate()
        .filter_map(|(idx, version)| (version["manifest"]["status"] == "accepted").then_some(idx));
    let only_accepted = accepted.next().filter(|_| accepted.next().is_none());
    let Some((newest, history)) = versions.split_last_mut() else {
        return false;
    };
    let base: BTreeMap<_, _> = files(newest)
        .expect("validated manifest")
        .iter()
        .map(|file| (file["path"].as_str().expect("validated path"), file))
        .collect();
    let mut changed = false;
    for (index, version) in history.iter_mut().enumerate() {
        if only_accepted == Some(index)
            || pinned.contains(version["versionId"].as_str().expect("validated version"))
        {
            continue;
        }
        for file in version
            .pointer_mut(FILES)
            .and_then(Value::as_array_mut)
            .expect("validated manifest")
        {
            let path = file["path"].as_str().expect("validated path");
            if base.get(path).is_some_and(|original| *original == &*file) {
                *file = json!({(REFERENCE):path});
                changed = true;
            }
        }
    }
    changed
}

#[cfg(test)]
#[path = "object_task_planning_context_wire_tests.rs"]
mod tests;
