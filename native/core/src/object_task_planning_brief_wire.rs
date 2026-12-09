//! Only the provider wire may share a closed historical task's exact owner-brief suffix.
use crate::{
    object_framework::VERSION as IDENTITY_VERSION, object_task_planning::brief::OWNER_BRIEF_HEADER,
    object_task_types::valid_id,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const FORMAT: &str = "historyTaskPromptEncoding";
const REFERENCE: &str = "sameOwnerBriefAsTask";
const MARKER: &str = "\n\n## Owner planning brief";
const MIN_SAVING_BYTES: usize = 1024;

fn format() -> Value {
    json!({"version": 1, "append": concat!(
        "If an accepted historical task has sameOwnerBriefAsTask, append the exact ",
        "Owner planning brief suffix, including its header, of that literal task ID ",
        "in project.tasks to this task's local prompt. Do not copy its local prompt. ",
        "The current owner goal, acceptance, draft and recorded decisions are separate and unchanged."
    )})
}

#[derive(Clone, Copy)]
struct Edit<'a> {
    index: usize,
    prefix_end: usize,
    suffix: &'a str,
    anchor: &'a str,
}

type Index<'a> = BTreeMap<&'a str, &'a Value>;

pub(super) fn compact(mut prompt: Value) -> Result<Value> {
    let Some(edits) = edits(&prompt) else {
        return Ok(prompt);
    };
    if edits.is_empty() {
        return Ok(prompt);
    }

    let metadata = format();
    // JSON strings escape per Unicode character. The suffix's encoded size,
    // excluding its two quotes, is exactly what the shortened string saves.
    // Each additional object member costs a comma, key, colon and value.
    let row_field = serde_json::to_vec(REFERENCE)?.len() + 2;
    let mut added = serde_json::to_vec(FORMAT)?.len() + serde_json::to_vec(&metadata)?.len() + 2;
    let mut removed = 0;
    for edit in &edits {
        added += row_field + serde_json::to_vec(edit.anchor)?.len();
        removed += serde_json::to_vec(edit.suffix)?.len() - 2;
    }
    if removed.saturating_sub(added) < MIN_SAVING_BYTES {
        return Ok(prompt);
    }
    let owned: Vec<_> = edits
        .into_iter()
        .map(|edit| (edit.index, edit.prefix_end, edit.anchor.to_owned()))
        .collect();
    for (index, prefix_end, anchor) in owned {
        let task = &mut prompt["project"]["tasks"][index];
        let prefix = task["prompt"].as_str().expect("validated prompt")[..prefix_end].to_owned();
        task["prompt"] = Value::String(prefix);
        task[REFERENCE] = Value::String(anchor);
    }
    prompt[FORMAT] = metadata;
    Ok(prompt)
}

fn item_id<'a>(row: &'a Value, key: &str) -> Option<&'a str> {
    row.get(key)?.as_str().filter(|id| valid_id(id))
}

fn index(rows: &[Value]) -> Option<Index<'_>> {
    let mut result = BTreeMap::new();
    for row in rows {
        if row.get(REFERENCE).is_some() || result.insert(item_id(row, "id")?, row).is_some() {
            return None;
        }
    }
    Some(result)
}

fn edits(prompt: &Value) -> Option<Vec<Edit<'_>>> {
    if prompt.get(FORMAT).is_some() {
        return None;
    }
    let rows = prompt.pointer("/project/tasks")?.as_array()?;
    let tasks = index(rows)?;
    let draft = index(prompt.pointer("/draft/tasks")?.as_array()?)?;
    let runs = index(prompt.pointer("/project/runs")?.as_array()?)?;
    if tasks
        .values()
        .chain(draft.values())
        .any(|task| edges(task).is_none())
    {
        return None;
    }
    let protected = protected_ids(&draft, &tasks, &runs)?;
    let mut anchors = BTreeMap::<&str, &str>::new();
    let mut edits = Vec::new();
    for (index, task) in rows.iter().enumerate() {
        let id = item_id(task, "id")?;
        if protected.contains(id) || task["granularity"] != "medium" || !closed(task, &tasks, &runs)
        {
            continue;
        }
        let Some((prefix, suffix)) = task["prompt"].as_str().and_then(split) else {
            continue;
        };
        // Only exact matches, including case, whitespace, punctuation and UTF-8.
        let anchor = *anchors.entry(suffix).or_insert(id);
        if anchor != id {
            edits.push(Edit {
                index,
                prefix_end: prefix.len(),
                suffix,
                anchor,
            });
        }
    }
    Some(edits)
}

fn split(text: &str) -> Option<(&str, &str)> {
    let (offset, _) = text.match_indices(MARKER).next()?;
    if offset == 0 || text.matches(MARKER).count() != 1 {
        return None;
    }
    let (local, suffix) = text.split_at(offset);
    let goal = suffix.strip_prefix(OWNER_BRIEF_HEADER)?;
    (!goal.trim().is_empty()).then_some((local, suffix))
}

fn protected_ids<'a>(
    draft: &Index<'a>,
    tasks: &Index<'a>,
    runs: &Index<'a>,
) -> Option<BTreeSet<&'a str>> {
    let mut protected = BTreeSet::new();
    let mut queue: Vec<_> = draft
        .values()
        .chain(tasks.values().filter(|task| !closed(task, tasks, runs)))
        .copied()
        .collect();
    for id in draft.keys() {
        if let Some(stored) = tasks.get(id) {
            protected.insert(*id);
            queue.push(*stored);
        }
    }
    // Draft scopes and all live definitions retain even transitive predecessors.
    while let Some(task) = queue.pop() {
        for id in edges(task)? {
            if let Some(stored) = tasks.get(id) {
                if protected.insert(id) {
                    queue.push(*stored);
                }
            } else if !draft.contains_key(id) {
                return None;
            }
        }
    }
    Some(protected)
}

fn edges(task: &Value) -> Option<impl Iterator<Item = &str>> {
    let dependencies = task.get("dependsOn")?.as_array()?;
    if !dependencies
        .iter()
        .all(|v| v.as_str().is_some_and(valid_id))
    {
        return None;
    }
    let parent = match task.get("parentTaskId")? {
        Value::Null => None,
        value => Some(value.as_str().filter(|id| valid_id(id))?),
    };
    Some(dependencies.iter().filter_map(Value::as_str).chain(parent))
}

fn closed(task: &Value, tasks: &Index<'_>, runs: &Index<'_>) -> bool {
    fn check(task: &Value, tasks: &Index<'_>, runs: &Index<'_>) -> Option<()> {
        let run_id = item_id(task, "runId")?;
        let run = *runs.get(run_id)?;
        let medium_id = item_id(run, "mediumTaskId")?;
        let medium = *tasks.get(medium_id)?;
        let object = item_id(task, "objectId")?;
        let project = item_id(task, "projectId")?;
        let identity = &task["identity"];
        let layer = task["granularity"].as_str()?;
        (task["status"] == "accepted"
            && run["status"] == "accepted"
            && run["projectId"] == project
            && run["objectId"] == object
            && medium["status"] == "accepted"
            && medium["granularity"] == "medium"
            && medium["runId"] == run_id
            && medium["projectId"] == project
            && medium["objectId"] == object
            && medium["identity"]["schemaVersion"] == IDENTITY_VERSION
            && medium["identity"]["layer"] == "medium"
            && medium["identity"]["objectId"] == object
            && identity["schemaVersion"] == IDENTITY_VERSION
            && identity["layer"] == layer
            && identity["objectId"] == object
            && match layer {
                "medium" => task["id"] == medium_id,
                "fine" => {
                    task["parentTaskId"] == medium_id
                        && identity["mediumTaskId"] == medium_id
                        && identity["runId"] == run_id
                        && identity["stageId"] == task["stageId"]
                }
                _ => false,
            })
        .then_some(())
    }
    check(task, tasks, runs).is_some()
}

#[cfg(test)]
#[path = "object_task_planning_brief_wire_tests.rs"]
mod tests;
