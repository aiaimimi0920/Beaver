//! Freeze owner-authored requirements with the task definitions that reach execution.
use crate::{
    object_task_planning_types::{Decision, StartRequest},
    object_task_types::{AssumptionSource, Granularity, PlanProposal},
};
use anyhow::{ensure, Context, Result};
use std::collections::BTreeSet;

// Keep in sync with the task definition's persisted prompt limit.
const MAX_PROMPT_BYTES: usize = 20_000;

pub(crate) const OWNER_BRIEF_HEADER: &str = "\n\n## Owner planning brief / 用户原始规划要求\n\
         Apply relevant owner constraints within this task's scope. Overall acceptance is context, \
         not a replacement for task-specific acceptance. Owner answers for this specific work \
         take precedence over planner assumptions and broader defaults.\n\nOwner goal:\n";

pub(super) fn owner_text(input: &StartRequest, decisions: &[Decision]) -> Result<String> {
    let mut text = String::from(OWNER_BRIEF_HEADER);
    text.push_str(&input.goal);
    if !input.acceptance.trim().is_empty() {
        text.push_str("\n\nOverall acceptance:\n");
        text.push_str(&input.acceptance);
    }
    for decision in decisions
        .iter()
        .filter(|decision| decision.source == AssumptionSource::User)
    {
        text.push_str("\n\nClarification:\n");
        text.push_str(
            decision.question["question"]
                .as_str()
                .context("OBJECT_PLANNING_DECISION_INVALID")?,
        );
        text.push_str("\nOwner answer:\n");
        text.push_str(&decision.answer);
    }
    ensure!(
        text.len() < MAX_PROMPT_BYTES,
        "OBJECT_PLANNING_BRIEF_TOO_LONG: shorten the goal, overall acceptance or owner answers; none were truncated"
    );
    Ok(text)
}

pub(crate) fn attach(
    proposal: &mut PlanProposal,
    input: &StartRequest,
    decisions: &[Decision],
) -> Result<()> {
    let text = owner_text(input, decisions)?;
    let media: BTreeSet<_> = proposal
        .tasks
        .iter()
        .filter(|task| task.granularity == Granularity::Medium)
        .map(|task| task.id.clone())
        .collect();
    for task in &mut proposal.tasks {
        // The worker receives both the medium and fine definitions. Attach once
        // per new medium, or directly to the fine when its parent is unchanged.
        if task.granularity == Granularity::Fine
            && task
                .parent_task_id
                .as_ref()
                .is_some_and(|id| media.contains(id))
        {
            continue;
        }
        ensure!(
            task.prompt.len() + text.len() <= MAX_PROMPT_BYTES,
            "OBJECT_PLANNING_TASK_PROMPT_TOO_LONG: shorten only the proposed task instructions for {}; the owner brief must remain intact",
            task.id
        );
        task.prompt.push_str(&text);
    }
    Ok(())
}
