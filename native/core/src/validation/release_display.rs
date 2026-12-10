use super::{
    model::{Release, Run},
    release,
};
use crate::{files::Files, store::Store};
use anyhow::Result;
use serde_json::{json, Value};

/// Move the checked records out of the store lock. Every finish still reads
/// the actual artifact files, including baselines shared by several releases.
pub struct Prepared {
    value: Value,
    checks: Vec<(String, Run, Option<Run>)>,
}

pub fn prepare(store: &Store, release: &Release) -> Result<Prepared> {
    let mut checks = vec![];
    let inspected = release::inspect_receipts(store, release, |id, run, baseline| {
        checks.push((id.into(), run, baseline));
    });
    if inspected.is_err() {
        // A later mismatched record invalidates the whole release, not just
        // the failing item. Do not retain earlier partially checked records.
        checks.clear();
    }
    let value = release::display_result(release, inspected)?;
    Ok(Prepared { value, checks })
}

pub fn list(store: &Store, project: &str) -> Result<Vec<Prepared>> {
    const LIMIT: usize = 30;
    let newest = |a: &Release, b: &Release| b.created_at.cmp(&a.created_at);
    let mut releases = Vec::<Release>::new();
    store.visit_entities("validationRelease", |_, release: Release| {
        if release.project_id != project {
            return;
        }
        if releases.len() < LIMIT {
            releases.push(release);
            if releases.len() == LIMIT {
                releases.sort_by(newest);
            }
            return;
        }
        // Match the stable sort: equal times stay in SQLite scan order.
        let position =
            releases.partition_point(|previous| previous.created_at >= release.created_at);
        if position < LIMIT {
            releases.pop();
            releases.insert(position, release);
        }
    })?;
    if releases.len() < LIMIT {
        releases.sort_by(newest);
    }
    releases
        .iter()
        .map(|release| prepare(store, release))
        .collect()
}

impl Prepared {
    pub fn finish(mut self, files: &Files) -> Value {
        for (id, run, baseline) in self.checks {
            let current = if run.kind == "code" {
                super::code::validate(files, &run)
            } else {
                super::evidence::validate(files, &run)
            };
            let integrity = current.and_then(|()| match &baseline {
                Some(previous) => super::evidence::validate(files, previous),
                None => Ok(()),
            });
            if let Err(error) = integrity {
                self.value["ready"] = json!(false);
                self.value["integrityError"] = json!(error.to_string());
                for item in self.value["items"].as_array_mut().into_iter().flatten() {
                    if item["runId"] == id {
                        item["passed"] = json!(false);
                        item["integrityError"] = json!(error.to_string());
                    }
                }
            }
        }
        self.value
    }
}

#[cfg(test)]
#[path = "release_display_tests.rs"]
mod tests;
