//! Worker wire only: the literal Fine keeps the identical owner feedback and acceptance.
use crate::{
    object_attempt::Attempt,
    object_framework::{Baseline, Identity, VERSION},
};
use anyhow::Result;
use serde::Serialize;
use serde_json::{json, Value};

const KEY: &str = "mediumInstructionCopies";
const MIN_SAVING_BYTES: usize = 1024;

fn eligible(record: &Attempt) -> bool {
    let prepared = &record.preparation;
    let medium = &prepared.medium;
    let fine = &record.fine;
    let Identity::Medium {
        schema_version,
        object_id,
        baseline: Baseline::PinnedVersion {
            selected_version_id,
        },
    } = &medium.identity
    else {
        return false;
    };
    let Identity::Fine {
        schema_version: fine_schema,
        object_id: fine_object,
        medium_task_id,
        run_id,
        stage_id,
    } = &fine.identity
    else {
        return false;
    };
    *schema_version == VERSION
        && *fine_schema == VERSION
        && medium.id.starts_with("feedback-")
        && fine.id.starts_with("feedback-")
        && medium.id != fine.id
        && medium_task_id == &medium.id
        && fine.parent_task_id.as_ref() == Some(&medium.id)
        && object_id == fine_object
        && object_id == &prepared.run.object_id
        && run_id == &prepared.run.id
        && medium.run_id.as_ref() == Some(run_id)
        && fine.run_id.as_ref() == Some(run_id)
        && medium.project_id == prepared.project_id
        && fine.project_id == prepared.project_id
        && stage_id == "feedback"
        && fine.stage_id.as_deref() == Some(stage_id.as_str())
        && prepared
            .baseline
            .as_ref()
            .and_then(|baseline| baseline.resolved_version_id.as_ref())
            == Some(selected_version_id)
        && medium.prompt.starts_with("Follow-up to publication ")
        && !medium.acceptance.trim().is_empty()
        && medium.prompt == fine.prompt
        && medium.acceptance == fine.acceptance
}

#[derive(Serialize)]
struct Repeated<'a> {
    prompt: &'a str,
    acceptance: &'a str,
}

pub(super) fn compact(record: &Attempt, context: &mut Value) -> Result<()> {
    if context.get(KEY).is_some() || !eligible(record) {
        return Ok(());
    }
    let repeated = Repeated {
        prompt: &record.fine.prompt,
        acceptance: &record.fine.acceptance,
    };
    // Never change any unrecognized provider shape or process an existing marker.
    for layer in ["medium", "fine"] {
        let task = &context[layer];
        if task.get(KEY).is_some()
            || task["prompt"].as_str() != Some(repeated.prompt)
            || task["acceptance"].as_str() != Some(repeated.acceptance)
        {
            return Ok(());
        }
    }
    let encoding = json!({
        "schemaVersion": 1, "prompt": "fine.prompt", "acceptance": "fine.acceptance",
        "interpretation": "The omitted medium prompt and acceptance are exactly the literal fine.prompt and fine.acceptance. Use them unchanged for both; this does not change the task scope."
    });
    let aliases = json!({(KEY): &encoding});
    // Both objects retain other fields. Removing two entries and adding one
    // removes one net comma, just like replacing each standalone fragment.
    // Measure escaped text without re-serializing the baseline or input manifest.
    let savings = serde_json::to_vec(&repeated)?
        .len()
        .saturating_sub(serde_json::to_vec(&aliases)?.len());
    if savings >= MIN_SAVING_BYTES {
        let medium = context["medium"].as_object_mut().unwrap();
        medium.remove("prompt");
        medium.remove("acceptance");
        context[KEY] = encoding;
    }
    Ok(())
}
