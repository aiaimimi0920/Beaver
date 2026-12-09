use super::*;
use crate::object_run_recovery::candidate::publication::followup::frames::{
    observe_archive_loads, Reference,
};

fn reference(frame: &Value) -> Reference {
    Reference {
        run_id: frame["runId"].as_str().unwrap().into(),
        frame_id: frame["id"].as_str().unwrap().into(),
    }
}

fn metadata(frame: &Value) -> Value {
    let mut metadata = frame.clone();
    metadata["frame"].as_object_mut().unwrap().remove("dataUrl");
    metadata
}

#[test]
fn deferred_relocation_loads_each_distinct_frame_once_per_scoped_read() -> Result<()> {
    let f = fixture()?;
    let (mut publish, feedback, source, target) = historical(&f)?;
    let expected = vec![reference(&source), reference(&target)];
    assert_ne!(source["frame"]["dataUrl"], target["frame"]["dataUrl"]);
    deferred::create(&f.runtime, &feedback)?;
    let (preview, reads) =
        observe_archive_loads(|| publication::preview(&f.runtime, &feedback.review));
    assert_eq!(reads, expected);
    assert_eq!(
        preview?
            .feedback
            .iter()
            .filter(|item| item.relocation.is_some())
            .count(),
        1
    );

    approve(&f, &mut publish)?;
    let published = publication::publish(&f.runtime, &publish)?;
    assert_eq!(published.state, State::Published);
    let receipt = followup::list(&f.runtime, "project-1", "publish")?.remove(0);
    let mut lease = super::super::delivery::start_followup(&f, &receipt)?;
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;

    let (context, reads) = observe_archive_loads(|| callback::context(&f.runtime, &lease));
    assert_eq!(reads, expected);
    let context = context?;
    let binding = &context["feedbackImage"];
    assert_eq!(binding["previewFrame"], metadata(&target));
    assert_eq!(binding["relocation"]["sourceFrame"], metadata(&source));
    assert_eq!(
        binding["relocation"]["confirmation"],
        serde_json::to_value(&feedback.relocation)?
    );
    let params = json!({
        "tool":callback::TOOL, "threadId":"thread","turnId":"turn",
        "arguments":{"operation":"feedbackImage"}
    });
    let (reply, reads) = observe_archive_loads(|| callback::call(&f.runtime, &lease, &params));
    assert_eq!(reads, expected);
    let reply = reply?;
    let items = reply["contentItems"].as_array().unwrap();
    let images: Vec<_> = items
        .iter()
        .filter(|item| item["type"] == "inputImage")
        .map(|item| &item["imageUrl"])
        .collect();
    assert_eq!(
        images,
        vec![&target["frame"]["dataUrl"], &source["frame"]["dataUrl"]]
    );
    let transported: Value = items
        .iter()
        .filter_map(|item| item["text"].as_str())
        .find_map(|s| serde_json::from_str(s).ok())
        .unwrap();
    assert_eq!(
        serde_json::to_vec(&transported)?,
        serde_json::to_vec(binding)?
    );

    // Reuse must not survive the transaction or mask corruption in either role.
    for (index, frame) in [&source, &target].into_iter().enumerate() {
        let mut corrupt = frame.clone();
        corrupt["frame"]["dataUrl"] = json!("data:image/png;base64,broken");
        let id = frame["runId"].as_str().unwrap();
        let save = |value: &Value| {
            f.runtime
                .store()
                .lock()
                .unwrap()
                .put("objectPreviewFrames", id, &[value.clone()])
        };
        save(&corrupt)?;
        let (reply, failure_reads) =
            observe_archive_loads(|| callback::call(&f.runtime, &lease, &params));
        assert!(reply.is_err());
        assert_eq!(failure_reads, expected[..=index]);
        save(frame)?;
    }
    let (restored, reads) = observe_archive_loads(|| callback::call(&f.runtime, &lease, &params));
    assert_eq!(reads, expected);
    assert_eq!(restored?, reply);
    Ok(())
}

#[test]
fn rework_relocation_loads_each_archive_once_per_receipt_and_delivery() -> Result<()> {
    let f = fixture()?;
    let (_, feedback, source, target) = historical(&f)?;
    let request = rework(&f, &feedback, "relocated-loads", true)?;
    let first = reference(&target);
    let second = reference(&source);
    let pair = [first.clone(), second.clone()];
    let expected = [first.clone(), second.clone(), first.clone(), second.clone()];
    let stop = AtomicBool::new(false);

    // A valid archived PNG from another validation run is not the reviewed target.
    let mut wrong_frame = request.clone();
    wrong_frame.rework.as_mut().unwrap().preview_frame = Some(second.clone());
    let before = object_tasks::snapshot(&f.runtime, "project-1")?;
    let (wrong, reads) = observe_archive_loads(|| resume::execute(&f.runtime, &wrong_frame, &stop));
    assert_eq!(
        wrong.err().unwrap().to_string(),
        "PREVIEW_FEEDBACK_ATTEMPT_MISMATCH"
    );
    assert_eq!(reads, [second.clone()]);
    assert_eq!(object_tasks::snapshot(&f.runtime, "project-1")?, before);

    let (receipt, lease) = resume::execute(&f.runtime, &request, &stop)?;
    let mut lease = lease.unwrap();
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let (context, reads) = observe_archive_loads(|| callback::context(&f.runtime, &lease));
    assert_eq!(reads, expected);
    let context = context?;
    let binding = &context["feedbackImage"];
    assert_eq!(binding["reworkRequestId"], request.request_id);
    assert_eq!(
        binding["sourceAttemptId"],
        feedback.review.target.attempt_id
    );
    assert_eq!(binding["previewFrame"], metadata(&target));
    assert_eq!(binding["relocation"]["sourceFrame"], metadata(&source));
    assert_eq!(
        binding["relocation"]["confirmation"],
        serde_json::to_value(&feedback.relocation)?
    );
    let params = json!({
        "tool":callback::TOOL, "threadId":"thread","turnId":"turn",
        "arguments":{"operation":"feedbackImage"}
    });
    let invoke = || observe_archive_loads(|| callback::call(&f.runtime, &lease, &params));
    let (reply, reads) = invoke();
    assert_eq!(reads, expected);
    let reply = reply?;
    let items = reply["contentItems"].as_array().unwrap();
    let images: Vec<_> = items
        .iter()
        .filter(|item| item["type"] == "inputImage")
        .map(|item| &item["imageUrl"])
        .collect();
    assert_eq!(
        images,
        vec![&target["frame"]["dataUrl"], &source["frame"]["dataUrl"]]
    );
    assert_ne!(images[0], images[1]);
    let transported = items
        .iter()
        .filter_map(|item| item["text"].as_str())
        .find(|text| text.starts_with('{'))
        .unwrap();
    let transported: Value = serde_json::from_str(transported)?;
    assert_eq!(
        serde_json::to_vec(&transported)?,
        serde_json::to_vec(binding)?
    );
    let (replay, reads) = observe_archive_loads(|| resume::execute(&f.runtime, &request, &stop));
    assert_eq!(reads, pair);
    let (replayed, replay_lease) = replay?;
    assert_eq!(replayed, receipt);
    assert!(replay_lease.is_none());

    // The earlier, cheap receipt consistency check still agrees. The exact
    // rebuilt definition must independently reject the changed prompt.
    let store = f.runtime.store();
    let key = crate::framework_checks::digest(&("project-1", &request.request_id))?;
    let receipt_kind = "object_recovery_resume";
    let journal: Value = store.lock().unwrap().get(receipt_kind, &key)?.unwrap();
    let mut bad_journal = journal.clone();
    bad_journal["next"]["prompt"] = json!("not the reviewed prompt");
    bad_journal["started"]["fine"]["prompt"] = bad_journal["next"]["prompt"].clone();
    store
        .lock()
        .unwrap()
        .put(receipt_kind, &key, &bad_journal)?;
    let (bad, reads) = invoke();
    assert_eq!(reads, pair);
    assert_eq!(
        bad.unwrap_err().to_string(),
        "OBJECT_CANDIDATE_REWORK_RECEIPT_MISMATCH"
    );
    store.lock().unwrap().put(receipt_kind, &key, &journal)?;

    // A structurally valid historic attempt with a different run must not
    // supply the mapping, even though its own archived PNG is still intact.
    let source_id = &feedback.relocation.as_ref().unwrap().source_attempt_id;
    let kind = object_attempt::KIND;
    let original: object_attempt::Attempt = store.lock().unwrap().get(kind, source_id)?.unwrap();
    let mut crossed = original.clone();
    let unrelated = "unrelated-run".to_owned();
    crossed.preparation.run.id = unrelated.clone();
    crossed.preparation.medium.run_id = Some(unrelated.clone());
    crossed.fine.run_id = Some(unrelated.clone());
    let crate::object_framework::Identity::Fine { run_id, .. } = &mut crossed.fine.identity else {
        panic!("required synthetic fine attempt");
    };
    *run_id = unrelated;
    store.lock().unwrap().put(kind, source_id, &crossed)?;
    let (crossed, reads) = invoke();
    assert_eq!(reads, [first]);
    assert_eq!(
        crossed.unwrap_err().to_string(),
        "FEEDBACK_RELOCATION_SOURCE_MISMATCH"
    );
    store.lock().unwrap().put(kind, source_id, &original)?;

    // A prior successful callback must not mask later archive corruption.
    let save_frame = |frame: &Value| {
        let id = frame["runId"].as_str().unwrap();
        store
            .lock()
            .unwrap()
            .put("objectPreviewFrames", id, &[frame])
    };
    for (index, frame) in [&target, &source].into_iter().enumerate() {
        let mut corrupt = frame.clone();
        corrupt["frame"]["sha256"] = json!("0".repeat(64));
        save_frame(&corrupt)?;
        let (bad, reads) = invoke();
        assert_eq!(reads, pair[..=index]);
        assert_eq!(bad.unwrap_err().to_string(), "PREVIEW_FRAME_HASH_MISMATCH");
        save_frame(frame)?;
    }
    let mut bad_target = target.clone();
    let original_width = target["frame"]["width"].as_u64().unwrap();
    bad_target["frame"]["width"] = json!(original_width + 1);
    let mut bad_source = source.clone();
    bad_source["frame"]["sha256"] = json!("0".repeat(64));
    save_frame(&bad_target)?;
    save_frame(&bad_source)?;
    let (bad, reads) = invoke();
    assert_eq!(reads, pair[..1]);
    assert_eq!(bad.unwrap_err().to_string(), "PREVIEW_FRAME_DIMENSIONS");
    save_frame(&target)?;
    save_frame(&source)?;
    let (restored, reads) = invoke();
    assert_eq!(reads, expected);
    assert_eq!(serde_json::to_vec(&restored?)?, serde_json::to_vec(&reply)?);
    Ok(())
}
