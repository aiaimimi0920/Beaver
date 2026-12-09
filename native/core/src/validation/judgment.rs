use super::{
    model::{Baseline, Run},
    repository,
};
use crate::store::Store;
use anyhow::{ensure, Context, Result};
use std::collections::BTreeSet;

pub const METHOD: &str = "pixel-tiles-alpha-and-event-keyframes-v2";
pub(super) const LEGACY_METHOD: &str = "pixel-tiles-and-event-keyframes-v1";

pub(super) fn is_legacy_automatic(run: &Run) -> bool {
    run.judgments
        .last()
        .is_some_and(|j| j["method"] == LEGACY_METHOD)
}

pub fn human_complete(run: &Run) -> bool {
    let confirmed: BTreeSet<&str> = run
        .confirmations
        .iter()
        .filter(|v| {
            v["source"] == "user" && v["snapshotId"] == run.snapshot_id && v["runId"] == run.id
        })
        .filter_map(|v| v["evidenceIds"].as_array())
        .flatten()
        .filter_map(|v| v.as_str())
        .collect();
    !run.evidence.is_empty()
        && run
            .evidence
            .iter()
            .all(|e| confirmed.contains(e.id.as_str()))
}

pub fn baseline_valid(baseline: &Baseline, previous: &Run) -> Result<()> {
    let flow = previous.flow.as_ref().context("Baseline flow missing")?;
    let ids: BTreeSet<_> = previous.evidence.iter().map(|e| &e.id).collect();
    ensure!(
        baseline.source == "user"
            && baseline.run_id == previous.id
            && baseline.project_id == previous.project_id
            && baseline.flow_id == flow.id
            && baseline.signature == flow.definition.signature()?
            && baseline.snapshot_id == previous.snapshot_id
            && human_complete(previous)
            && baseline.evidence_ids.iter().collect::<BTreeSet<_>>() == ids,
        "Baseline is not a complete human-approved run"
    );
    Ok(())
}

#[cfg(test)]
pub fn green(store: &Store, run: &Run) -> Result<bool> {
    Ok(green_and_baseline(store, run)?.0)
}

/// Return the exact baseline record used for the stored judgment, not a second
/// lookup. Its files still require verification outside the database lock.
pub(super) fn green_and_baseline(store: &Store, run: &Run) -> Result<(bool, Option<Run>)> {
    if run.kind != "visual"
        || run.status != "completed"
        || run.error.is_some()
        || run.evidence.is_empty()
    {
        return Ok((false, None));
    }
    if run.verdict == "userPassed" {
        return Ok((human_complete(run), None));
    }
    if run.verdict != "autoPassed" {
        return Ok((false, None));
    }
    let Some(id) = run.baseline_id.as_deref() else {
        return Ok((false, None));
    };
    let baseline: Baseline = repository::get(store, "validationBaseline", id)?;
    let previous: Run = repository::get(store, "validationRun", &baseline.run_id)?;
    baseline_valid(&baseline, &previous)?;
    let flow = run.flow.as_ref().context("Missing visual flow")?;
    if baseline.project_id != run.project_id
        || baseline.flow_id != flow.id
        || baseline.signature != flow.definition.signature()?
        || previous.engine_version != run.engine_version
        || previous.runner_version != run.runner_version
    {
        return Ok((false, None));
    }
    let digest = repository::digest(&run.evidence)?;
    let previous_digest = repository::digest(&previous.evidence)?;
    let passed = run.judgments.last().is_some_and(|j| {
        j["source"] == "automatic"
            && (j["method"] == METHOD || j["method"] == LEGACY_METHOD)
            && j["verdict"] == "autoPassed"
            && j["runId"] == run.id
            && j["snapshotId"] == run.snapshot_id
            && j["baselineId"] == baseline.id
            && j["baselineSnapshotId"] == previous.snapshot_id
            && j["evidenceDigest"] == digest
            && j["baselineEvidenceDigest"] == previous_digest
            && j["threshold"].as_f64() == Some(flow.definition.config.threshold)
            && j["findings"].as_array().is_some_and(|items| {
                items.len() == run.evidence.len() && items.iter().all(|f| f["passed"] == true)
            })
    });
    Ok((passed, passed.then_some(previous)))
}
