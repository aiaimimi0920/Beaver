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
