use super::{call, KIND, LIMIT};
use crate::{
    store::Store,
    validation::{
        service::{State, Storage},
        test_support::Fixture,
    },
};
use anyhow::{Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    io::Cursor,
    sync::{atomic::AtomicBool, Arc, Mutex},
};

fn preview_frame(sequence: usize) -> Result<Value> {
    let mut png = Cursor::new(Vec::new());
    image::RgbImage::from_pixel(64, 64, image::Rgb([32, 64, sequence as u8]))
        .write_to(&mut png, image::ImageFormat::Png)?;
    let bytes = png.into_inner();
    Ok(json!({
        "sessionId":"s","frozen":true,"sequence":sequence,"revision":1,
        "width":64,"height":64,"sha256":format!("{:x}",Sha256::digest(&bytes)),
        "dataUrl":format!("data:image/png;base64,{}",STANDARD.encode(bytes))
    }))
}

#[test]
fn saved_preview_list_preserves_receipt_wire_and_validates_every_frame() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut run = fixture.run(None)?;
    run.kind = "objectPreview".into();
    run.status = "completed".into();
    fixture.save(&run)?;
    let source = json!({"runId":run.id,"target":{"projectId":"p","path":"game.gd",
        "sha256":run.snapshot["game.gd"],"objectId":"object","versionId":"version"}});
    fixture
        .store
        .put("objectScenePreviewSource", &run.id, &source)?;
    let data = fixture._temp.path().join("data");
    let store = Arc::new(Mutex::new(fixture.store));
    let files = Arc::new(fixture.files);
    let storage = Storage {
        store: store.clone(),
        files: files.clone(),
        project_id: None,
        draining: false,
        work_gate: Default::default(),
    };
    let state = State {
        store: store.clone(),
        files,
        storage: Arc::new(move |_| Ok(storage.clone())),
        enumerate: Arc::new(|| Ok(vec![])),
        resolve: Arc::new(|_| anyhow::bail!("Saved preview listing must not start an engine")),
        changed: Arc::new(|| {}),
        stop: AtomicBool::new(false),
        active: Mutex::new(BTreeMap::new()),
    };
    let input = json!({"projectId":"p","runId":run.id});
    let verified = std::cell::Cell::new(0);
    let read = || {
        super::call_with_saved_verifier(&state, "validation.preview.saved", &input, None, |item| {
            assert!(
                store.try_lock().is_ok(),
                "archive verification held the store"
            );
            verified.set(verified.get() + 1);
            super::validate_saved(item)
        })
    };
    let check_wire = |frames: &[Value]| -> Result<()> {
        let previously_verified = verified.get();
        let listed = read()?.context("Saved preview list is missing")?;
        assert_eq!(verified.get() - previously_verified, frames.len());
        let legacy =
            json!({"projectId":"p","runId":run.id,"snapshotId":run.snapshot_id,"frames":frames});
        assert_eq!(serde_json::to_vec(&listed)?, serde_json::to_vec(&legacy)?);
        Ok(())
    };
    let mut saved = Vec::new();
    check_wire(&saved)?;
    for sequence in 1..=LIMIT {
        let frame = preview_frame(sequence)?;
        let input = json!({"projectId":"p","runId":run.id,"sessionId":"s","revision":1,
            "requestId":format!("saved-{sequence}"),
            "selection":{"kind":"image-regions","sequence":sequence,"sha256":frame["sha256"],
                "regions":[{"x":0.125,"y":0.25,"width":0.5,"height":0.5,"prompt":"调整灯光"}],
                "prompt":"保留其他内容","coordinateSpace":"normalized-image","hitCapability":"unavailable"}});
        let item = call(&state, "validation.preview.capture", &input, Some(frame))?
            .context("Saved preview frame is missing")?;
        assert_eq!(item["source"], source);
        saved.push(item);
        if sequence == 1 {
            check_wire(&saved)?;
        }
    }
    *store.lock().unwrap() = Store::open(&data)?;
    check_wire(&saved)?;

    // A valid prefix must not let the read return a later damaged item.
    for (key, field, replacement, error) in [
        (
            "source",
            "runId",
            json!("wrong"),
            "PREVIEW_SAVED_DIGEST_MISMATCH",
        ),
        ("frame", "width", json!(63), "PREVIEW_FRAME_DIMENSIONS"),
        (
            "frame",
            "sha256",
            json!("b".repeat(64)),
            "PREVIEW_FRAME_HASH_MISMATCH",
        ),
        (
            "selection",
            "sequence",
            json!(0),
            "PREVIEW_SELECTION_FRAME_MISMATCH",
        ),
    ] {
        let mut damaged = saved.clone();
        damaged.last_mut().unwrap()[key][field] = replacement;
        store.lock().unwrap().put(KIND, &run.id, &damaged)?;
        assert_eq!(read().unwrap_err().to_string(), error);
    }
    let mut foreign = saved.clone();
    foreign.last_mut().unwrap()["snapshotId"] = json!("other");
    store.lock().unwrap().put(KIND, &run.id, &foreign)?;
    assert_eq!(
        read().unwrap_err().to_string(),
        "PREVIEW_SAVED_IDENTITY_MISMATCH"
    );
    store.lock().unwrap().put(KIND, &run.id, &saved)?;
    check_wire(&saved)?;
    Ok(())
}

#[test]
fn saved_preview_digest_preserves_legacy_bytes_and_failure_precedence() -> Result<()> {
    let mut saved = json!({
        "id": null,
        "frame": preview_frame(1)?,
        "source":{"target":{"path":"source/scene.tscn"}},
        "options":{"id":"保留嵌套 id", "notes":["quote:\"\n\\", 1.25, null, true]},
    });
    // The historical digest omitted exactly the top-level id and kept all
    // other members, including unknown fields and nested occurrences of id.
    let mut legacy_unsigned = saved.clone();
    legacy_unsigned.as_object_mut().unwrap().remove("id");
    saved["id"] = json!(format!(
        "{:x}",
        Sha256::digest(serde_json::to_vec(&legacy_unsigned)?)
    ));
    let fixture = Fixture::new()?;
    fixture.store.put(KIND, "archived", &[&saved])?;
    let data = fixture._temp.path().join("data");
    let before = serde_json::to_vec(&saved)?;
    let mut items: Vec<Value> = Store::open(&data)?
        .get(KIND, "archived")?
        .context("Archived preview row missing")?;
    let mut item = items.pop().context("Archived preview frame missing")?;
    super::validate_saved(&item)?;
    assert_eq!(serde_json::to_vec(&item)?, before);

    item["options"]["id"] = json!("changed");
    assert_eq!(
        super::validate_saved(&item).unwrap_err().to_string(),
        "PREVIEW_SAVED_DIGEST_MISMATCH"
    );
    item.as_object_mut().unwrap().remove("id");
    assert_eq!(
        super::validate_saved(&item).unwrap_err().to_string(),
        "PREVIEW_SAVED_ID_MISSING"
    );
    item["frame"]["sha256"] = json!("wrong");
    assert_eq!(
        super::validate_saved(&item).unwrap_err().to_string(),
        "PREVIEW_FRAME_HASH_MISMATCH"
    );
    Ok(())
}
