use super::super::model::{CodeReport, Flow};
use serde::{
    de::{IgnoredAny, MapAccess, SeqAccess, Visitor},
    Deserialize, Deserializer, Serialize,
};
use serde_json::Value;
use std::fmt;

const MAX_LISTED_RUNS: usize = 200;

/// Read history directly from stored JSON without materializing discarded
/// logs, snapshots or media state. The detailed operation still reads a Run.
#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct RunSummary {
    id: String,
    project_id: String,
    task_id: Option<String>,
    release_id: Option<String>,
    kind: String,
    #[serde(default)]
    managed: bool,
    created_at: String,
    finished_at: Option<String>,
    #[serde(
        rename(serialize = "snapshotFiles", deserialize = "snapshot"),
        deserialize_with = "map_len"
    )]
    snapshot_files: usize,
    snapshot_id: String,
    flow: Option<Flow>,
    baseline_id: Option<String>,
    runner_version: String,
    engine_version: String,
    status: String,
    phase: String,
    completed_steps: usize,
    verdict: String,
    error: Option<String>,
    #[serde(skip_deserializing)]
    log: String,
    #[serde(skip_deserializing)]
    evidence: [(); 0],
    #[serde(
        rename(serialize = "evidenceCount", deserialize = "evidence"),
        deserialize_with = "seq_len"
    )]
    evidence_count: usize,
    code: Option<CodeReport>,
    judgments: Vec<Value>,
    confirmations: Vec<Value>,
}

pub(super) fn for_project(mut runs: Vec<RunSummary>, project: &str) -> Vec<RunSummary> {
    runs.retain(|run| run.project_id == project && run.kind != "objectPreview");
    runs.sort_by(|a, b| b.created_at.cmp(&a.created_at));
    runs.truncate(MAX_LISTED_RUNS);
    runs
}

struct ContainerLength;

impl<'de> Visitor<'de> for ContainerLength {
    type Value = usize;

    fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("a stored history array or object")
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut values: A) -> Result<usize, A::Error> {
        let mut count = 0;
        while values.next_element::<IgnoredAny>()?.is_some() {
            count += 1;
        }
        Ok(count)
    }

    fn visit_map<A: MapAccess<'de>>(self, mut values: A) -> Result<usize, A::Error> {
        let mut count = 0;
        while values.next_entry::<IgnoredAny, IgnoredAny>()?.is_some() {
            count += 1;
        }
        Ok(count)
    }
}

fn map_len<'de, D: Deserializer<'de>>(value: D) -> Result<usize, D::Error> {
    value.deserialize_map(ContainerLength)
}

fn seq_len<'de, D: Deserializer<'de>>(value: D) -> Result<usize, D::Error> {
    value.deserialize_seq(ContainerLength)
}

#[cfg(test)]
mod tests;
