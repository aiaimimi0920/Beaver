#[path = "object_attempt_fixed_reference_tests.rs"]
mod fixed_references;

use super::{attempt_fixture::*, run_fixture};
use crate::{object_attempt, object_attempt_callback as callback, object_attempt_control};
use anyhow::Result;
use serde_json::{json, Value};

fn params(arguments: Value) -> Value {
    json!({"tool":callback::TOOL,"threadId":"thread","turnId":"turn","arguments":arguments})
}

fn call(
    runtime: &crate::project_runtime::ProjectRuntime,
    lease: &object_attempt::Lease,
    params: &Value,
) -> Result<Value> {
    let reply = callback::call(runtime, lease, params)?;
    assert_eq!(reply["success"], true);
    Ok(serde_json::from_str(
        reply["contentItems"][0]["text"].as_str().unwrap(),
    )?)
}

#[test]
fn object_attempt_callback_scopes_frozen_input_and_rejects_invalid_requests() -> Result<()> {
    let f = fixture()?;
    let version = run_fixture::capture(&f, "hero", "input", "frozen input", vec![])?;
    run_fixture::accept(&f, "hero", &version)?;
    mutate(
        &f,
        "object_task",
        "head",
        "/identity/baseline",
        json!({"basePolicy":"latestAccepted"}),
    )?;
    let mut lease = start(&f)?;
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    let context = call(&f.runtime, &lease, &params(json!({"operation":"context"})))?;
    let token = &lease.record().preparation.claim_token;
    assert!(!context.to_string().contains(token));
    assert_eq!(context["attemptId"], lease.record().id);
    std::fs::write(workspace(&f, lease.record())?.join("hero.tscn"), "changed")?;
    let read =
        json!({"operation":"inputFile","path":"hero.tscn","sha256":context["input"]["hero.tscn"]});
    assert_eq!(
        call(&f.runtime, &lease, &params(read.clone()))?["content"]["text"],
        "frozen input"
    );
    for input in [
        json!({"operation":"context","attemptId":"foreign"}),
        json!({"operation":"publish"}),
        json!({"operation":"inputFile","path":"../hero.tscn","sha256":context["input"]["hero.tscn"]}),
        json!({"operation":"inputFile","path":"hero.tscn","sha256":"a".repeat(64)}),
        json!({"operation":"inputFile"}),
    ] {
        assert!(callback::call(&f.runtime, &lease, &params(input)).is_err());
    }
    for field in ["threadId", "turnId", "tool"] {
        let mut foreign = params(read.clone());
        foreign[field] = json!("foreign");
        assert!(callback::call(&f.runtime, &lease, &foreign).is_err());
    }
    let request = interrupt_request(&f, "head")?;
    object_attempt_control::request(&f.runtime, &request, true)?;
    assert!(callback::call(&f.runtime, &lease, &params(read))
        .unwrap_err()
        .to_string()
        .contains("INTERRUPTED"));
    Ok(())
}

#[test]
fn object_attempt_callback_rejects_unbound_and_stale_lease() -> Result<()> {
    let f = fixture()?;
    let mut lease = start(&f)?;
    let request = params(json!({"operation":"capabilities"}));
    assert!(callback::call(&f.runtime, &lease, &request).is_err());
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    assert_eq!(
        call(&f.runtime, &lease, &request)?["tools"][0],
        callback::definition()
    );
    mutate(
        &f,
        "object_attempt",
        &lease.record().id,
        "/state",
        json!("interrupted"),
    )?;
    assert!(callback::call(&f.runtime, &lease, &request).is_err());
    Ok(())
}

#[test]
fn frozen_inline_png_callback_preserves_wire_metadata_and_lease_checks() -> Result<()> {
    use crate::{
        object_attempt_file::{self as files, Checkpoint, Content, Request},
        object_catalog::ObjectFile,
        object_catalog_test_fixture::{capture_request, update_request},
        object_registration, object_version_capture,
    };
    use base64::{engine::general_purpose::STANDARD, Engine};
    use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};

    let f = fixture()?;
    let path = "reference.PNG";
    let mut png = Vec::new();
    PngEncoder::new(&mut png).write_image(
        &[16_u8, 32, 255, 255].repeat(19 * 13),
        19,
        13,
        ExtendedColorType::Rgba8,
    )?;
    std::fs::write(f.temp.path().join(path), &png)?;
    let mut edit = update_request(&f.object("hero")?, "register-png-input");
    edit.files.push(ObjectFile {
        path: path.into(),
        role: "texture".into(),
    });
    let object = object_registration::update(&f.runtime, &edit)?.object;
    let version =
        object_version_capture::capture(&f.runtime, &capture_request(&object, "freeze-png-input"))?
            .version_id
            .unwrap();
    run_fixture::accept(&f, "hero", &version)?;
    mutate(
        &f,
        "object_task",
        "head",
        "/identity/baseline",
        json!({"basePolicy":"latestAccepted"}),
    )?;
    let mut lease = start(&f)?;
    object_attempt::bind(&f.runtime, &mut lease, "thread", Some("turn"))?;
    std::fs::write(
        workspace(&f, lease.record())?.join(path),
        "changed working copy",
    )?;

    let request = Request {
        project_id: "project-1".into(),
        run_id: lease.record().preparation.run.id.clone(),
        attempt_id: lease.record().id.clone(),
        checkpoint: Checkpoint::Input,
        path: path.into(),
        sha256: lease.record().input[path].clone(),
    };
    let Content::Image { mime, base64 } = files::read(&f.runtime, &request)?.content else {
        panic!("public file API must retain its image representation");
    };
    assert_eq!(mime, "image/png");
    assert_eq!(base64, STANDARD.encode(&png));
    let params = params(json!({"operation":"inputFile","path":path,"sha256":request.sha256}));
    let expected = json!({"success":true,"contentItems":[
        {"type":"inputText","text":json!({
            "request":request,"byteCount":png.len(),
            "content":{"kind":"image","mime":"image/png","width":19,"height":13},
            "instruction":"Inspect the attached frozen input image. Feedback region numbers follow array order, with normalized top-left coordinates. Re-locate against current content before editing; image regions do not assert geometric hits."
        }).to_string()},
        {"type":"inputImage","imageUrl":format!("data:image/png;base64,{base64}")}
    ]});
    let actual = callback::call(&f.runtime, &lease, &params)?;
    assert_eq!(serde_json::to_vec(&actual)?, serde_json::to_vec(&expected)?);

    let blob = f.runtime.files().blob(&request.sha256)?;
    std::fs::write(&blob, "tampered frozen fixture")?;
    assert_eq!(
        callback::call(&f.runtime, &lease, &params)
            .unwrap_err()
            .to_string(),
        "OBJECT_ATTEMPT_FILE_HASH_MISMATCH"
    );
    std::fs::write(blob, png)?;
    object_attempt_control::request(&f.runtime, &interrupt_request(&f, "head")?, true)?;
    assert!(callback::call(&f.runtime, &lease, &params)
        .unwrap_err()
        .to_string()
        .contains("INTERRUPTED"));
    Ok(())
}
