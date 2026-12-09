use super::*;
use crate::{object_attempt_callback as callback, object_attempt_control};
use base64::Engine;
use serde_json::{json, Value};

type Png = crate::object_run_recovery::resume::rework::image::Feedback;

struct Correction {
    lease: object_attempt::Lease,
    source_id: String,
    original: Png,
    original_bytes: Vec<u8>,
    edited_hash: String,
    edited_bytes: Vec<u8>,
}

fn after_failed_png_edit(f: &Fixture) -> Result<Correction> {
    let request = image_request(f, true)?;
    let approval = request.rework.as_ref().unwrap();
    let source_id = approval.attempt_id.clone();
    let original = approval.image.clone().unwrap();
    let original_bytes = std::fs::read(f.runtime.files().blob(&original.sha256)?)?;
    let stop = AtomicBool::new(false);
    let (_, lease) = resume::execute(&f.runtime, &request, &stop)?;
    let lease = lease.unwrap();
    let failed_id = lease.record().id.clone();
    let path = workspace(f, lease.record())?.join("preview.png");
    ::image::RgbaImage::from_pixel(20, 10, ::image::Rgba([0, 255, 0, 255])).save(&path)?;
    let edited_bytes = std::fs::read(&path)?;
    assert_ne!(edited_bytes, original_bytes);
    object_attempt::finish(
        &f.runtime,
        lease,
        State::Failed,
        Some("fixture import failed after edit".into()),
        &stop,
    )?;
    let failed = attempts(f, "head")?
        .into_iter()
        .find(|a| a.id == failed_id)
        .unwrap();
    let edited_hash = failed.output.as_ref().unwrap()["preview.png"].clone();
    assert_ne!(edited_hash, original.sha256);
    let verification = recovery::VerifyRequest {
        project_id: request.project_id.clone(),
        request_id: "verify-correction".into(),
        target: recovery::get(&f.runtime, "project-1", "head")?
            .unwrap()
            .target,
    };
    recovery::verify(&f.runtime, &verification, false)?;
    let view = recovery::get(&f.runtime, "project-1", "head")?.unwrap();
    assert!(view.can_resume);
    let (_, lease) = resume::execute(
        &f.runtime,
        &resume::Request {
            project_id: request.project_id,
            request_id: "correct-png".into(),
            target: view.target,
            verification_request_id: verification.request_id,
            advance: None,
            rework: None,
        },
        &stop,
    )?;
    let lease = lease.unwrap();
    assert_eq!(lease.record().input["preview.png"], edited_hash);
    assert_eq!(lease.record().fine.id, failed.fine.id);
    assert_eq!(lease.record().fine.prompt, failed.fine.prompt);
    Ok(Correction {
        lease,
        source_id,
        original,
        original_bytes,
        edited_hash,
        edited_bytes,
    })
}

fn data_url(bytes: &[u8]) -> String {
    format!(
        "data:image/png;base64,{}",
        base64::engine::general_purpose::STANDARD.encode(bytes)
    )
}

fn feedback_params() -> Value {
    json!({"tool":callback::TOOL,"threadId":"thread","turnId":"turn",
        "arguments":{"operation":"feedbackImage"}})
}

fn assert_original_attachment(
    reply: &Value,
    source: &str,
    approved: &Png,
    bytes: &[u8],
) -> Result<()> {
    let items = reply["contentItems"].as_array().unwrap();
    assert_eq!(items.len(), 3);
    assert_eq!(items[1]["type"], "inputImage");
    assert_eq!(items[1]["imageUrl"], data_url(bytes));
    let delivered: Value = serde_json::from_str(items[0]["text"].as_str().unwrap())?;
    assert_eq!(delivered["request"]["attemptId"], source);
    assert_eq!(delivered["request"]["checkpoint"], "output");
    assert_eq!(delivered["request"]["path"], approved.path);
    assert_eq!(delivered["request"]["sha256"], approved.sha256);
    assert_eq!(delivered["content"]["width"], 20);
    assert_eq!(delivered["content"]["height"], 10);
    let binding: Value = serde_json::from_str(items[2]["text"].as_str().unwrap())?;
    assert_eq!(binding["sourceAttemptId"], source);
    assert_eq!(binding["reworkRequestId"], "rework");
    assert_eq!(binding["image"], serde_json::to_value(approved)?);
    assert!(!items[2]["text"].as_str().unwrap().contains("data:image"));
    Ok(())
}

#[test]
fn frozen_png_correction_keeps_only_the_approved_historical_attachment() -> Result<()> {
    let f = fixture()?;
    let Correction {
        mut lease,
        source_id,
        original,
        original_bytes,
        edited_hash,
        edited_bytes,
    } = after_failed_png_edit(&f)?;
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let context = callback::context(&f.runtime, &lease)?;
    assert_eq!(context["input"]["preview.png"], edited_hash);
    assert!(
        callback::call(&f.runtime, &lease, &params(&original.sha256))
            .unwrap_err()
            .to_string()
            .contains("STALE_HASH")
    );
    let updated = callback::call(&f.runtime, &lease, &params(&edited_hash))?;
    assert_eq!(
        updated["contentItems"][1]["imageUrl"],
        data_url(&edited_bytes)
    );

    let request = feedback_params();
    assert_original_attachment(
        &callback::call(&f.runtime, &lease, &request)?,
        &source_id,
        &original,
        &original_bytes,
    )?;
    assert_eq!(
        context["feedbackImage"]["image"],
        serde_json::to_value(&original)?
    );
    assert!(!context.to_string().contains("data:image"));
    let mut wrong_thread = request.clone();
    wrong_thread["threadId"] = json!("foreign");
    assert!(callback::call(&f.runtime, &lease, &wrong_thread).is_err());
    let mut wrong_file = request.clone();
    wrong_file["arguments"]["path"] = json!("other.png");
    assert!(callback::call(&f.runtime, &lease, &wrong_file).is_err());

    let blob = f.runtime.files().blob(&original.sha256)?;
    std::fs::write(&blob, b"tampered")?;
    assert!(callback::call(&f.runtime, &lease, &request)
        .unwrap_err()
        .to_string()
        .contains("HASH_MISMATCH"));
    std::fs::write(&blob, &original_bytes)?;

    // A different work lease in the same project owns no such attachment.
    crate::object_tasks::enqueue(&f.runtime, "project-1", &["independent".into()])?;
    let other = crate::object_run_preparation::claim_next(&f.runtime, "project-1", "other-worker")?
        .unwrap();
    let mut other = object_attempt::start(&f.runtime, other)?.unwrap();
    object_attempt::bind(&f.runtime, &mut other, "thread", Some("turn"))?;
    assert!(callback::context(&f.runtime, &other)?["feedbackImage"].is_null());
    assert!(callback::call(&f.runtime, &other, &request)
        .unwrap_err()
        .to_string()
        .contains("FEEDBACK_IMAGE_UNAVAILABLE"));

    object_attempt_control::request(&f.runtime, &interrupt_request(&f, "head")?, true)?;
    assert!(callback::call(&f.runtime, &lease, &request)
        .unwrap_err()
        .to_string()
        .contains("INTERRUPTED"));
    Ok(())
}

fn params(hash: &str) -> Value {
    json!({"tool":callback::TOOL,"threadId":"thread","turnId":"turn",
        "arguments":{"operation":"inputFile","path":"preview.png","sha256":hash}})
}

// Owned RPC execution requires the Windows-only process-tree fixture.
#[cfg(windows)]
#[tokio::test]
async fn frozen_png_rework_delivers_actual_image_over_model_rpc() -> Result<()> {
    let f = fixture()?;
    let request = image_request(&f, true)?;
    let image = request.rework.as_ref().unwrap().image.as_ref().unwrap();
    let bytes = std::fs::read(f.runtime.files().blob(&image.sha256)?)?;
    let (_, lease) = resume::execute(&f.runtime, &request, &AtomicBool::new(false))?;
    let (attempt, reply) = run_png_rpc(&f, lease.unwrap(), "image-callback").await?;
    let items = reply["contentItems"].as_array().unwrap();
    assert_eq!(items.len(), 2);
    assert_eq!(items[1]["imageUrl"], data_url(&bytes));
    let metadata: Value = serde_json::from_str(items[0]["text"].as_str().unwrap())?;
    assert_eq!(metadata["request"]["attemptId"], attempt.id);
    assert_eq!(metadata["request"]["sha256"], image.sha256);
    assert_eq!(metadata["content"]["width"], 20);
    assert_eq!(metadata["content"]["height"], 10);
    assert!(metadata["content"].get("base64").is_none());
    assert_eq!(
        std::fs::read(f.runtime.files().blob(&image.sha256)?)?,
        bytes
    );
    assert!(attempt.fine.prompt.contains("Brighten this area"));
    assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
    Ok(())
}

#[cfg(windows)]
#[tokio::test]
async fn frozen_png_correction_delivers_original_pixels_over_existing_model_rpc() -> Result<()> {
    let f = fixture()?;
    let Correction {
        lease,
        source_id,
        original,
        original_bytes,
        ..
    } = after_failed_png_edit(&f)?;
    let (_, reply) = run_png_rpc(&f, lease, "feedback-image-callback").await?;
    assert_original_attachment(&reply, &source_id, &original, &original_bytes)
}

#[cfg(windows)]
async fn run_png_rpc(
    f: &Fixture,
    lease: object_attempt::Lease,
    mode: &'static str,
) -> Result<(object_attempt::Attempt, Value)> {
    use crate::object_attempt_worker;
    use std::sync::Arc;
    let id = lease.record().id.clone();
    let root = f.temp.path().join("image-rpc");
    let launch_root = root.clone();
    let (_controls, receiver) = tokio::sync::mpsc::channel(16);
    object_attempt_worker::execute_lease(
        f.runtime.clone(),
        lease,
        Arc::new(move |attempt, runtime| {
            let cwd = runtime
                .files()
                .resolve_workspace(
                    &attempt.preparation.run.id,
                    std::path::Path::new(&attempt.preparation.workspace),
                )
                .map_err(|error| error.to_string())?;
            super::super::super::object_attempt_rpc_fixture::launch(&launch_root, &cwd, mode)
                .map_err(|error| error.to_string())
        }),
        Arc::new(AtomicBool::new(false)),
        receiver,
    )
    .await
    .map_err(anyhow::Error::msg)?;
    use super::super::super::object_attempt_rpc_fixture as rpc_fixture;
    rpc_fixture::assert_closed(&root)?;
    assert_eq!(
        rpc_fixture::transcript(&root)?
            .iter()
            .filter(|entry| entry["method"] == "turn/start")
            .count(),
        1
    );
    let attempt = attempts(f, "head")?
        .into_iter()
        .find(|a| a.id == id)
        .unwrap();
    assert_eq!(attempt.state, State::AwaitingGate, "{:?}", attempt.error);
    let hash = &attempt.output.as_ref().unwrap()["image-delivered.json"];
    let reply: Value = serde_json::from_slice(&std::fs::read(f.runtime.files().blob(hash)?)?)?;
    Ok((attempt, reply))
}

#[test]
fn frozen_png_delivery_rejects_stale_identity_corruption_and_interrupt() -> Result<()> {
    let f = fixture()?;
    let request = image_request(&f, true)?;
    let image = request.rework.as_ref().unwrap().image.as_ref().unwrap();
    let (_, lease) = resume::execute(&f.runtime, &request, &AtomicBool::new(false))?;
    let mut lease = lease.unwrap();
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let read = params(&image.sha256);
    for field in ["threadId", "turnId", "tool"] {
        let mut foreign = read.clone();
        foreign[field] = json!("foreign");
        assert!(callback::call(&f.runtime, &lease, &foreign).is_err());
    }
    assert!(callback::call(&f.runtime, &lease, &params(&"a".repeat(64))).is_err());
    let blob = f.runtime.files().blob(&image.sha256)?;
    let bytes = std::fs::read(&blob)?;
    std::fs::write(&blob, b"tampered")?;
    assert!(callback::call(&f.runtime, &lease, &read)
        .unwrap_err()
        .to_string()
        .contains("HASH_MISMATCH"));
    std::fs::write(&blob, bytes)?;
    assert_eq!(
        callback::call(&f.runtime, &lease, &read)?["contentItems"][1]["type"],
        "inputImage"
    );
    object_attempt_control::request(&f.runtime, &interrupt_request(&f, "head")?, true)?;
    assert!(callback::call(&f.runtime, &lease, &read)
        .unwrap_err()
        .to_string()
        .contains("INTERRUPTED"));
    Ok(())
}
