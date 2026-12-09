use super::*;
use crate::{
    object_attempt::{self, Attempt, Lease},
    object_attempt_callback as callback,
    object_catalog_test_fixture::Fixture,
};
use anyhow::{ensure, Result};
use serde_json::{json, Value};

const KEY: &str = "mediumInstructionCopies";

fn long_followup(f: &Fixture) -> Result<(Lease, Request)> {
    let review = super::super::object_candidate_review::final_output_with(f, |root| {
        // The existing app-server fixture reads this exact frozen text.
        std::fs::write(root.join("hero.tscn"), "frozen input")?;
        Ok(())
    })?;
    let published = publication::publish(&f.runtime, &request(f, &review)?)?;
    let mut request = input(&published);
    request.feedback = concat!(
        "只校正左眼，禁止改动发型或骨骼命名。Keep the exact rig.\n",
        " \"Do not rename it.\"\n"
    )
    .repeat(65);
    request.acceptance =
        "对照五个视角，保留表情动画。Verify bindings and original textures.\n".repeat(27);
    let receipt = followup::create(&f.runtime, &request)?;
    object_tasks::cancel_planned(
        &f.runtime,
        &CancelPlannedRequest {
            project_id: "project-1".into(),
            task_id: "next".into(),
            request_id: "cancel-next".into(),
            expected_task_revision: task_record(f, "next")?.revision,
            expected_plan_revision: object_tasks::snapshot(&f.runtime, "project-1")?.plan_revision,
        },
    )?;
    object_tasks::enqueue(&f.runtime, "project-1", &[receipt.medium_task_id.clone()])?;
    let claim =
        crate::object_run_preparation::claim_next(&f.runtime, "project-1", "worker")?.unwrap();
    let lease = object_attempt::start(&f.runtime, claim)?.unwrap();
    assert_eq!(
        lease
            .record()
            .preparation
            .baseline
            .as_ref()
            .unwrap()
            .resolved_version_id
            .as_deref(),
        Some(request.version_id.as_str())
    );
    Ok((lease, request))
}

fn expanded_context(record: &Attempt) -> Value {
    let preparation = &record.preparation;
    json!({
        "projectId":preparation.project_id, "objectId":preparation.run.object_id,
        "runId":preparation.run.id, "attemptId":record.id,
        "fine":record.fine, "medium":preparation.medium,
        "baseline":preparation.baseline, "input":record.input,
        "feedbackImage":null
    })
}

// Strict consumer used by the mock comparison. Never interpret a payload
// instruction as an alias unless both paths and the host marker are canonical.
fn expand(mut wire: Value) -> Result<Value> {
    let encoding = wire.as_object_mut().unwrap().remove(KEY);
    ensure!(
        encoding
            == Some(json!({
                "schemaVersion":1,"prompt":"fine.prompt","acceptance":"fine.acceptance",
                "interpretation": "The omitted medium prompt and acceptance are exactly the literal fine.prompt and fine.acceptance. Use them unchanged for both; this does not change the task scope."
            })),
        "unexpected medium text encoding"
    );
    let medium = &wire["medium"];
    ensure!(
        medium.get("prompt").is_none() && medium.get("acceptance").is_none(),
        "medium already contains conflicting text"
    );
    for field in ["prompt", "acceptance"] {
        let text = wire["fine"][field]
            .as_str()
            .expect("literal fine text")
            .to_owned();
        wire["medium"][field] = json!(text);
    }
    Ok(wire)
}

#[test]
fn publication_followup_copies_only_equal_owner_text_and_keeps_receipts_literal() -> Result<()> {
    let f = fixture()?;
    let (lease, request) = long_followup(&f)?;
    let record = lease.record();
    let before = expanded_context(record);
    let wire = callback::context(&f.runtime, &lease)?;
    assert_eq!(
        serde_json::to_vec(&expand(wire.clone())?)?,
        serde_json::to_vec(&before)?
    );
    let before_bytes = serde_json::to_vec(&before)?.len();
    let wire_bytes = serde_json::to_vec(&wire)?.len();
    assert!(
        before_bytes >= wire_bytes + 6 * 1024,
        "{before_bytes} -> {wire_bytes}"
    );
    eprintln!("follow-up UTF-8 payload: {before_bytes} -> {wire_bytes}");
    assert!(wire["fine"]["prompt"]
        .as_str()
        .unwrap()
        .ends_with(&request.feedback));
    assert_eq!(wire["fine"]["acceptance"], request.acceptance);
    let original_medium = task_record(&f, &record.preparation.medium.id)?;
    let original_fine = task_record(&f, &record.fine.id)?;
    assert_eq!(original_medium.prompt, original_fine.prompt);
    assert_eq!(original_medium.acceptance, original_fine.acceptance);
    assert_eq!(original_fine.acceptance, request.acceptance);
    assert_eq!(
        followup::list(&f.runtime, "project-1", "publish")?[0].request,
        request
    );
    Ok(())
}

#[test]
fn publication_followup_context_skips_changed_or_reserved_definitions_and_small_text() -> Result<()>
{
    let f = fixture()?;
    let (lease, _) = long_followup(&f)?;
    let record = lease.record();
    for change in 0..6 {
        let mut candidate = record.clone();
        match change {
            0 => candidate.fine.prompt.push_str(
                "
明确保留右眼。",
            ),
            1 => candidate
                .preparation
                .medium
                .acceptance
                .push_str("Additional owner evidence."),
            2 => candidate.fine.stage_id = Some("another-fine-stage".into()),
            3 => {
                candidate.fine.prompt =
                    "Follow-up to publication p: revise only the left eye.".into();
                candidate.preparation.medium.prompt = candidate.fine.prompt.clone();
                candidate.fine.acceptance = "Keep the original rig.".into();
                candidate.preparation.medium.acceptance = candidate.fine.acceptance.clone();
            }
            _ => {}
        }
        let mut context = expanded_context(&candidate);
        if change == 4 {
            context[KEY] = json!({"schemaVersion":99});
        } else if change == 5 {
            context["medium"]["prompt"] = json!({"unrecognized":"shape"});
        }
        let before = context.clone();
        callback::compact_followup_for_test(&candidate, &mut context)?;
        assert_eq!(context, before, "case {change}");
    }
    Ok(())
}

#[cfg(windows)]
#[tokio::test]
async fn publication_followup_owner_text_is_lossless_on_model_rpc() -> Result<()> {
    use super::super::object_attempt_rpc_fixture as fake;
    use std::sync::{atomic::AtomicBool, Arc};
    let f = fixture()?;
    let (lease, _) = long_followup(&f)?;
    let expected = expanded_context(lease.record());
    let preview = callback::context(&f.runtime, &lease)?;
    let medium_id = lease.record().preparation.medium.id.clone();
    let root = f.temp.path().join("followup-instructions-rpc");
    let launch_root = root.clone();
    let (_controls, receiver) = tokio::sync::mpsc::channel(16);
    crate::object_attempt_worker::execute_lease(
        f.runtime.clone(),
        lease,
        Arc::new(move |attempt, runtime| {
            let cwd = runtime
                .files()
                .resolve_workspace(
                    &attempt.preparation.run.id,
                    std::path::Path::new(&attempt.preparation.workspace),
                )
                .map_err(|e| e.to_string())?;
            fake::launch(&launch_root, &cwd, "callback").map_err(|e| e.to_string())
        }),
        Arc::new(AtomicBool::new(false)),
        receiver,
    )
    .await
    .map_err(anyhow::Error::msg)?;
    fake::assert_closed(&root)?;
    let frames = fake::transcript(&root)?;
    let mut starts = frames
        .iter()
        .filter(|frame| frame["method"] == "turn/start");
    let start = starts.next().unwrap();
    assert!(starts.next().is_none());
    let sent_text = start["params"]["input"][0]["text"].as_str().unwrap();
    assert_eq!(sent_text.as_bytes(), preview.to_string().as_bytes());
    let sent: Value = serde_json::from_str(sent_text)?;
    assert_eq!(sent, preview);
    assert_eq!(expand(sent)?, expected);
    let feedback = frames.iter().find(|frame| frame["id"] == 101).unwrap();
    let repeat_text = feedback["result"]["contentItems"][0]["text"]
        .as_str()
        .unwrap();
    assert_eq!(repeat_text.as_bytes(), sent_text.as_bytes());
    let repeat: Value = serde_json::from_str(repeat_text)?;
    assert_eq!(repeat, preview);
    assert_eq!(expand(repeat)?, expected);
    let thread = frames
        .iter()
        .find(|frame| frame["method"] == "thread/start")
        .unwrap();
    // Only the compacted context carries the interpretation; ordinary
    // workers do not pay permanent boilerplate for a conditional encoding.
    assert!(!thread["params"]["developerInstructions"]
        .as_str()
        .unwrap()
        .contains(KEY));
    let finished = attempts(&f, &medium_id)?.remove(0);
    assert_eq!(
        finished.state,
        object_attempt::State::AwaitingGate,
        "{:?}",
        finished.error
    );
    Ok(())
}
