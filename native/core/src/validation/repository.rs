use super::{
    flow::Definition,
    model::{Baseline, Flow, Run},
};
use crate::{
    files::{Files, Snapshot},
    store::Store,
};
use anyhow::{bail, Context, Result};
use serde::{de::DeserializeOwned, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::path::{Path, PathBuf};

pub fn now() -> String {
    chrono::Utc::now().to_rfc3339()
}
pub fn id() -> String {
    uuid::Uuid::new_v4().to_string()
}
pub fn digest(value: &impl Serialize) -> Result<String> {
    // Feed the original compact JSON directly to the hash, including large frames.
    let mut hasher = Sha256::new();
    serde_json::to_writer(&mut hasher, value)?;
    Ok(format!("{:x}", hasher.finalize()))
}
pub fn get<T: DeserializeOwned>(store: &Store, kind: &str, id: &str) -> Result<T> {
    store.get(kind, id)?.context("Validation record not found")
}
pub fn project(store: &Store, id: &str) -> Result<Value> {
    get(store, "project", id)
}
pub fn snapshot(store: &Store, files: &Files, project_id: &str) -> Result<Snapshot> {
    let project = project(store, project_id)?;
    files.capture(Path::new(
        project["path"].as_str().context("Project path missing")?,
    ))
}
pub fn run_dir(files: &Files, id: &str) -> Result<PathBuf> {
    files.validation_evidence(id)
}
pub fn prepare_flow(
    store: &Store,
    project_id: &str,
    definition: Definition,
    expected: u32,
    reason: &str,
) -> Result<Flow> {
    project(store, project_id)?;
    definition.validate()?;
    let id = digest(&json!([project_id, definition.key]))?;
    let current = store.get::<Flow>("validationFlow", &id)?;
    if current.as_ref().map_or(0, |f| f.revision) != expected {
        bail!("Flow changed; refresh before saving");
    }
    if expected > 0 && reason.trim().is_empty() {
        bail!("Explain why the flow is being revised or retired");
    }
    let flow = Flow {
        id: id.clone(),
        project_id: project_id.into(),
        revision: expected + 1,
        definition,
        updated_at: now(),
        reason: reason.into(),
    };
    Ok(flow)
}

pub fn flow_records(flow: &Flow) -> Result<Vec<super::requests::Record>> {
    let value = serde_json::to_value(flow)?;
    Ok(vec![
        (
            "validationFlowRevision",
            format!("{}:{}", flow.id, flow.revision),
            value.clone(),
        ),
        ("validationFlow", flow.id.clone(), value),
    ])
}

pub fn save_flow(
    store: &mut Store,
    project_id: &str,
    definition: Definition,
    expected: u32,
) -> Result<Flow> {
    let flow = prepare_flow(
        store,
        project_id,
        definition,
        expected,
        "Updated by validation manifest",
    )?;
    super::requests::commit(store, flow_records(&flow)?)?;
    Ok(flow)
}

pub fn flows(store: &Store, project_id: &str) -> Result<Vec<Flow>> {
    Ok(store
        .list::<Flow>("validationFlow")?
        .into_iter()
        .filter(|f| f.project_id == project_id)
        .collect())
}
pub fn baseline(store: &Store, flow: &Flow) -> Result<Option<Baseline>> {
    let signature = flow.definition.signature()?;
    let mut all = store.list::<Baseline>("validationBaseline")?;
    all.retain(|b| {
        b.project_id == flow.project_id && b.flow_id == flow.id && b.signature == signature
    });
    all.sort_by(|a, b| b.confirmed_at.cmp(&a.confirmed_at));
    Ok(all.into_iter().next())
}

pub fn build_run(
    store: &Store,
    project_id: &str,
    snapshot: Snapshot,
    flow: Option<Flow>,
    task_id: Option<String>,
    release_id: Option<String>,
) -> Result<Run> {
    build_run_with_digest(store, project_id, snapshot, flow, task_id, release_id, None)
}

fn build_run_with_digest(
    store: &Store,
    project_id: &str,
    snapshot: Snapshot,
    flow: Option<Flow>,
    task_id: Option<String>,
    release_id: Option<String>,
    digest_of_same_snapshot: Option<&str>,
) -> Result<Run> {
    project(store, project_id)?;
    let baseline_id = flow
        .as_ref()
        .map(|f| baseline(store, f))
        .transpose()?
        .flatten()
        .map(|b| b.id);
    let run = Run {
        id: id(),
        project_id: project_id.into(),
        task_id,
        release_id,
        kind: if flow.is_some() { "visual" } else { "code" }.into(),
        managed: false,
        created_at: now(),
        finished_at: None,
        snapshot_id: match digest_of_same_snapshot {
            Some(id) => id.to_owned(),
            None => digest(&snapshot)?,
        },
        snapshot,
        flow,
        baseline_id,
        runner_version: super::RUNNER_VERSION.into(),
        engine_version: String::new(),
        status: "queued".into(),
        phase: "queued".into(),
        completed_steps: 0,
        verdict: "unjudged".into(),
        error: None,
        log: String::new(),
        evidence: vec![],
        code: None,
        judgments: vec![],
        confirmations: vec![],
    };
    Ok(run)
}

pub(super) struct ManagedBatch {
    pub(super) ids: Vec<String>,
    pub(super) snapshot_id: String,
    pub(super) records: Vec<super::requests::Record>,
}

pub(super) fn build_managed_batch(
    store: &Store,
    project: &str,
    mut snapshot: Snapshot,
    flows: impl IntoIterator<Item = Option<Flow>>,
    task_id: Option<String>,
) -> Result<ManagedBatch> {
    let mut records = vec![];
    let mut ids = vec![];
    let mut snapshot_id = None;
    // Only the immutable snapshot stays the same; each run still reads and
    // validates its own project/baseline records in the original order.
    for flow in flows {
        let mut run = build_run_with_digest(
            store,
            project,
            std::mem::take(&mut snapshot),
            flow,
            task_id.clone(),
            None,
            snapshot_id.as_deref(),
        )?;
        if snapshot_id.is_none() {
            snapshot_id = Some(run.snapshot_id.clone());
        }
        run.managed = true;
        ids.push(run.id.clone());
        records.push(("validationRun", run.id.clone(), serde_json::to_value(&run)?));
        snapshot = run.snapshot;
    }
    let snapshot_id = match snapshot_id {
        Some(id) => id,
        None => digest(&snapshot)?,
    };
    Ok(ManagedBatch {
        ids,
        snapshot_id,
        records,
    })
}

pub fn new_run(
    store: &Store,
    project_id: &str,
    snapshot: Snapshot,
    flow: Option<Flow>,
    task_id: Option<String>,
    release_id: Option<String>,
) -> Result<Run> {
    let run = build_run(store, project_id, snapshot, flow, task_id, release_id)?;
    store.put("validationRun", &run.id, &run)?;
    Ok(run)
}

pub fn recover(store: &Store) -> Result<()> {
    for mut run in store.list::<Run>("validationRun")? {
        if ["queued", "running"].contains(&run.status.as_str()) {
            run.status = "interrupted".into();
            run.phase = run.status.clone();
            run.verdict = "needsReview".into();
            run.error = Some(
                "Application stopped before this run completed; rerun to collect new evidence"
                    .into(),
            );
            run.finished_at = Some(now());
            store.put("validationRun", &run.id, &run)?;
        }
    }
    Ok(())
}

pub use super::manifest::import_manifest;

#[cfg(test)]
#[path = "recovery_phase_tests.rs"]
mod recovery_phase_tests;

#[cfg(test)]
#[path = "repository_digest_tests.rs"]
mod digest_tests;
