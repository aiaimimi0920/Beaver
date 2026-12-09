use super::*;
use crate::object_catalog_test_fixture::Fixture;
use serde_json::{json, Value};

pub(super) fn attach(f: &Fixture, request: &mut deferred::Request) -> Result<Value> {
    attach_named(f, request, "attempt-preview")
}

pub(super) fn attach_named(
    f: &Fixture,
    request: &mut deferred::Request,
    archive: &str,
) -> Result<Value> {
    use base64::{engine::general_purpose::STANDARD, Engine};
    use sha2::{Digest, Sha256};
    let image = request.image.take().unwrap();
    let bytes = std::fs::read(f.runtime.files().blob(&image.sha256)?)?;
    let hash = format!("{:x}", Sha256::digest(&bytes));
    let source = f.runtime.store().lock().unwrap().transaction(|db| {
        crate::object_attempt_view::read(db, "project-1", &request.review.target.attempt_id)
    })?;
    let store = f.runtime.store();
    let store = store.lock().unwrap();
    let output = source.output.as_ref().unwrap();
    let mut item = json!({
        "projectId":"project-1","runId":archive,"snapshotId":"attempt-snapshot",
        "savedAt":"2026-09-26T00:00:00Z",
        "source":{"runId":archive,"sourceDigest":crate::framework_checks::digest(output)?,"projectConfig":"project.godot",
          "target":{"projectId":"project-1","runId":source.preparation.run.id,"attemptId":source.id,
            "checkpoint":"output","path":image.path,"sha256":image.sha256}},
        "frame":{"sequence":2,"frozen":true,"revision":3,"width":20,"height":10,
          "sha256":hash,"dataUrl":format!("data:image/png;base64,{}",STANDARD.encode(bytes)),"camera":{"yaw":0.5}},
        "selection":{"kind":"image-regions","sequence":2,"sha256":hash,"regions":image.regions,
          "prompt":"keep the rest","coordinateSpace":"normalized-image","hitCapability":"unavailable"}
    });
    item["id"] = json!(crate::framework_checks::digest(&item)?);
    store.put("validationRun", archive, &json!({"id":archive,"projectId":"project-1",
        "kind":"objectPreview","status":"completed","snapshotId":"attempt-snapshot","snapshot":output}))?;
    store.put("objectPreviewFrames", archive, &json!([item.clone()]))?;
    request.preview_frame = Some(followup::frames::Reference {
        run_id: archive.into(),
        frame_id: item["id"].as_str().unwrap().into(),
    });
    Ok(item)
}

pub(super) fn final_frame(f: &Fixture, publish: &Request) -> Result<Value> {
    let preview = publication::preview(&f.runtime, &review(publish))?;
    let hash = preview
        .paths
        .iter()
        .find(|p| p.path == "preview.png")
        .and_then(|p| p.after.clone())
        .unwrap();
    let mut target = input(publish);
    target.image = Some(
        crate::object_run_recovery::resume::rework::image::Feedback {
            path: "preview.png".into(),
            sha256: hash,
            width: 20,
            height: 10,
            regions: vec![crate::object_run_recovery::resume::rework::image::Region {
                x: 0.1,
                y: 0.2,
                width: 0.5,
                height: 0.5,
                prompt: "Final position".into(),
            }],
        },
    );
    attach_named(f, &mut target, "final-frame")
}

pub(crate) fn approve(f: &Fixture, publish: &mut Request) -> Result<()> {
    let preview = publication::preview(&f.runtime, &review(publish))?;
    let target = if preview
        .feedback
        .iter()
        .any(|item| item.relocation_requirement.is_some())
    {
        let mut frames =
            deferred::frames::list(&f.runtime, "project-1", &publish.target.attempt_id, None)?;
        Some(if frames.is_empty() {
            final_frame(f, publish)?
        } else {
            frames.remove(0)
        })
    } else {
        None
    };
    publish.preview_digest = preview.digest;
    publish.feedback = preview.feedback.iter().map(|item| FeedbackDecision {
        request_id: item.request_id.clone(),
        resolution: if item.later.is_some() { Resolution::Deferred } else { Resolution::Resolved },
        note: "Reviewed exact final output".into(),
        final_relocation: item.relocation_requirement.as_ref().map(|required| publication::relocation::Confirmation {
            source_digest: required.source_digest.clone(),
            target_frame: followup::frames::Reference {
                run_id: target.as_ref().unwrap()["runId"].as_str().unwrap().into(),
                frame_id: target.as_ref().unwrap()["id"].as_str().unwrap().into(),
            },
            regions: (0..required.region_count).map(|index| if index == 0 {
                crate::object_run_recovery::resume::rework::relocation::Region::Matched { source_region: index, target_region: 0 }
            } else {
                crate::object_run_recovery::resume::rework::relocation::Region::Absent { source_region: index, note: "Removed from final output".into() }
            }).collect(),
            confirmed: true,
        }),
    }).collect();
    Ok(())
}

#[test]
fn publication_deferred_frames_validate_binding_and_retry_without_mutation() -> Result<()> {
    let f = fixture()?;
    let (_, mut request) = image_feedback(&f)?;
    let image = request.image.clone();
    let item = attach(&f, &mut request)?;
    let before = object_tasks::snapshot(&f.runtime, "project-1")?;
    let mut bad = request.clone();
    bad.image = image;
    assert!(deferred::create(&f.runtime, &bad)
        .unwrap_err()
        .to_string()
        .contains("CONFLICT"));
    for field in ["runId", "attemptId", "checkpoint", "sha256"] {
        let mut tampered = item.clone();
        tampered["source"]["target"][field] = json!("foreign");
        tampered.as_object_mut().unwrap().remove("id");
        tampered["id"] = json!(crate::framework_checks::digest(&tampered)?);
        f.runtime.store().lock().unwrap().put(
            "objectPreviewFrames",
            "attempt-preview",
            &json!([tampered.clone()]),
        )?;
        let mut bad = request.clone();
        bad.preview_frame.as_mut().unwrap().frame_id = tampered["id"].as_str().unwrap().into();
        assert!(deferred::create(&f.runtime, &bad).is_err(), "{field}");
        assert!(publication::preview(&f.runtime, &request.review)?
            .feedback
            .is_empty());
    }
    f.runtime.store().lock().unwrap().put(
        "objectPreviewFrames",
        "attempt-preview",
        &json!([item.clone()]),
    )?;
    assert_eq!(
        deferred::frames::list(
            &f.runtime,
            "project-1",
            &request.review.target.attempt_id,
            request.preview_frame.as_ref()
        )?,
        vec![item]
    );
    assert_eq!(deferred::create(&f.runtime, &request)?, request);
    assert_eq!(deferred::create(&f.runtime, &request)?, request);
    assert_eq!(object_tasks::snapshot(&f.runtime, "project-1")?, before);
    assert_eq!(
        publication::preview(&f.runtime, &request.review)?.feedback[0].preview_frame,
        request.preview_frame
    );
    Ok(())
}

// Re-sign only synthetic receipts after adjusting their recorded metadata.
fn revise_frame(mut frame: Value, seconds: usize) -> Result<Value> {
    frame["savedAt"] = json!(format!("2026-09-26T00:00:{seconds:02}Z"));
    resign_frame(frame)
}

fn resign_frame(mut frame: Value) -> Result<Value> {
    frame.as_object_mut().unwrap().remove("id");
    frame["id"] = json!(crate::framework_checks::digest(&frame)?);
    Ok(frame)
}

#[test]
fn deferred_recent_frame_list_reuses_archives_without_skipping_exact_verification() -> Result<()> {
    use followup::frames::{observe_archive_rows, Reference};

    let f = fixture()?;
    let (_, mut request) = image_feedback(&f)?;
    let attempt = request.review.target.attempt_id.clone();
    let mut middle_request = request.clone();
    let original = attach(&f, &mut request)?;
    let archive_a = original["runId"].as_str().unwrap();
    let middle = revise_frame(attach_named(&f, &mut middle_request, "middle-preview")?, 8)?;
    let frames = (0..8)
        .map(|index| revise_frame(original.clone(), index * 2 + 1))
        .collect::<Result<Vec<_>>>()?;
    let store = f.runtime.store();
    let put = |archive: &str, values: &[Value]| {
        store
            .lock()
            .unwrap()
            .put("objectPreviewFrames", archive, &values)
    };
    let list = || deferred::frames::list(&f.runtime, "project-1", &attempt, None);
    let exact = |frame: &Value| {
        let reference = Reference {
            run_id: frame["runId"].as_str().unwrap().into(),
            frame_id: frame["id"].as_str().unwrap().into(),
        };
        deferred::frames::list(&f.runtime, "project-1", &attempt, Some(&reference))
    };

    // Start all eight in one archive. Each exact read still verifies the
    // same untouched original receipt and its PNG and frozen output scope.
    put(archive_a, &frames)?;
    put("middle-preview", &[])?;
    let (actual, reads) = observe_archive_rows(list);
    let mut ordered = frames.clone();
    ordered.reverse();
    assert_eq!(reads, 1);
    assert_eq!(serde_json::to_vec(&actual?)?, serde_json::to_vec(&ordered)?);
    for item in &ordered {
        assert_eq!(exact(item)?, vec![item.clone()]);
    }

    // An intervening run must stay interleaved, not be moved by grouping.
    put("middle-preview", &[middle.clone()])?;
    ordered.insert(4, middle);
    ordered.truncate(8);
    let (actual, reads) = observe_archive_rows(list);
    assert_eq!(reads, 3);
    assert_eq!(serde_json::to_vec(&actual?)?, serde_json::to_vec(&ordered)?);
    put("middle-preview", &[])?;

    // The first matching ID remains authoritative even when a legacy archive
    // has a later, altered duplicate. Do not validate the duplicate instead.
    let mut duplicate = frames[0].clone();
    duplicate["savedAt"] = json!("2026-09-26T00:00:19Z");
    duplicate["selection"]["prompt"] = json!("not the first record");
    let mut repeated = frames[..7].to_vec();
    repeated.push(duplicate);
    put(archive_a, &repeated)?;
    let actual = list()?;
    assert_eq!(actual[0], frames[0]);
    assert_eq!(actual[7], frames[0]);
    assert_eq!(exact(&frames[0])?, vec![frames[0].clone()]);

    let mut damaged = frames.clone();
    damaged[3]["frame"]["sha256"] = json!("bad");
    let mut foreign_scope = damaged[4].clone();
    foreign_scope["source"]["sourceDigest"] = json!("another-output");
    damaged[4] = resign_frame(foreign_scope)?;
    put(archive_a, &damaged)?;
    assert_eq!(
        list().unwrap_err().to_string(),
        exact(&damaged[4]).unwrap_err().to_string()
    );
    assert_eq!(
        list().unwrap_err().to_string(),
        "PREVIEW_FEEDBACK_ATTEMPT_MISMATCH"
    );
    damaged[4] = frames[4].clone();
    put(archive_a, &damaged)?;
    assert_eq!(
        list().unwrap_err().to_string(),
        "PREVIEW_FRAME_HASH_MISMATCH"
    );
    assert_eq!(
        exact(&damaged[3]).unwrap_err().to_string(),
        "PREVIEW_FRAME_HASH_MISMATCH"
    );
    assert_eq!(exact(&frames[7])?, vec![frames[7].clone()]);
    Ok(())
}
