//! Check the additional fine-stage edges against the worker's serial stage order.
use crate::{
    object_task_storage::{self as storage, TASK_KIND},
    object_task_types::{Granularity, PlanProposal, TaskProposal, TaskRecord},
};
use anyhow::{ensure, Result};
use rusqlite::Connection;
use std::collections::{hash_map::Entry, HashMap};

pub(super) fn validate(
    connection: &Connection,
    merged: &PlanProposal,
    additions: &PlanProposal,
) -> Result<()> {
    let mut stages = additions
        .tasks
        .iter()
        .filter(|task| task.granularity == Granularity::Fine && !task.depends_on.is_empty())
        .peekable();
    if stages.peek().is_none() {
        return Ok(());
    }

    let planned: HashMap<_, _> = merged
        .tasks
        .iter()
        .map(|task| (task.id.as_str(), task))
        .collect();
    let mut committed = HashMap::new();
    for task in stages {
        for id in task.depends_on.iter().map(String::as_str) {
            ensure!(
                Some(id) != task.parent_task_id.as_deref(),
                "OBJECT_PLANNING_FINE_PARENT_DEPENDENCY: Stage {} cannot depend on its owning medium {}; finishing its stages is required before that medium can be accepted. Remove the owning-medium dependency and correct the proposal in this same round.",
                task.id,
                id,
            );
            if let Some(dep) = planned.get(id) {
                if dep.granularity == Granularity::Fine {
                    require_preceding(task, id, dep.position, dep.parent_task_id.as_deref())?;
                }
                continue;
            }

            // The merged draft need not repeat existing committed tasks. Read
            // each referenced committed definition at most once in this check.
            let dep = match committed.entry(id) {
                Entry::Occupied(entry) => entry.into_mut(),
                Entry::Vacant(entry) => {
                    entry.insert(storage::read::<TaskRecord>(connection, TASK_KIND, id)?)
                }
            };
            if let Some(dep) = dep
                .as_ref()
                .filter(|dep| dep.granularity == Granularity::Fine && dep.status != "cancelled")
            {
                require_preceding(task, id, dep.position, dep.parent_task_id.as_deref())?;
            }
        }
    }
    Ok(())
}

fn require_preceding(
    task: &TaskProposal,
    dependency: &str,
    position: u64,
    parent: Option<&str>,
) -> Result<()> {
    // Initial attempt and stage advance both use (position, task ID).
    ensure!(
        parent != task.parent_task_id.as_deref()
            || (position, dependency) < (task.position, task.id.as_str()),
        "OBJECT_PLANNING_FINE_ORDER: Stage {} at position {} depends on {} at position {}, but workers run siblings in ascending (position, task ID). Move the prerequisite earlier or correct the dependency in this same round.",
        task.id,
        task.position,
        dependency,
        position,
    );
    Ok(())
}

#[cfg(test)]
#[path = "object_task_planning_stage_order_tests.rs"]
mod tests;
