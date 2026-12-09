use super::{list_available, resolve, Reference};
use crate::store::Store;
use anyhow::Result;
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{cell::Cell, io::Cursor};

thread_local! {
    static READS: Cell<usize> = const { Cell::new(0) };
}

pub(super) fn observe_archive_row() {
    READS.with(|reads| reads.set(reads.get() + 1));
}

pub(crate) fn observe_archive_rows<T>(work: impl FnOnce() -> T) -> (T, usize) {
    let before = READS.with(Cell::get);
    let result = work();
    (result, READS.with(Cell::get) - before)
}

fn list(store: &mut Store) -> (Result<Vec<Value>>, usize) {
    observe_archive_rows(|| store.transaction(|db| list_available(db, "p", "object", "version")))
}

fn frame(run: &str, second: u8) -> Result<Value> {
    let mut png = Cursor::new(Vec::new());
    image::RgbImage::from_pixel(64, 64, image::Rgb([20, 40, second]))
        .write_to(&mut png, image::ImageFormat::Png)?;
    let frame_hash = format!("{:x}", Sha256::digest(png.get_ref()));
    let mut item = json!({
        "projectId":"p","runId":run,"snapshotId":"snapshot","savedAt":format!("2026-12-09T00:00:{second:02}Z"),
        "source":{"runId":run,"target":{"projectId":"p","objectId":"object",
            "versionId":"version","path":"scene.tscn","sha256":"a".repeat(64)}},
        "frame":{"sessionId":"session","sequence":second+1,"revision":1,"frozen":true,
            "width":64,"height":64,"sha256":frame_hash,
            "dataUrl":format!("data:image/png;base64,{}",STANDARD.encode(png.into_inner()))},
        "selection":{"kind":"image-regions","sequence":second+1,"sha256":frame_hash,
            "regions":[{"x":0.125,"y":0.25,"width":0.5,"height":0.5,"prompt":"调整灯光"}],
            "prompt":"保留其他","coordinateSpace":"normalized-image","hitCapability":"unavailable"}
    });
    item["id"] = json!(crate::validation::repository::digest(&item)?);
    Ok(item)
}

fn save(store: &Store, run: &str, frames: &[Value]) -> Result<()> {
    store.put("objectPreviewFrames", run, &frames)?;
    store.put(
        "validationRun",
        run,
        &json!({"id":run,"projectId":"p","kind":"objectPreview","status":"completed",
            "snapshotId":"snapshot","snapshot":{"scene.tscn":"a".repeat(64)}}),
    )
}

#[test]
fn recent_preview_list_reads_one_archive_per_consecutive_run_group() -> Result<()> {
    let root = tempfile::tempdir()?;
    let mut store = Store::open(root.path())?;
    let frames = (0..8)
        .map(|i| frame("a", i * 2))
        .collect::<Result<Vec<_>>>()?;
    save(&store, "a", &frames)?;
    let (actual, reads) = list(&mut store);
    assert_eq!(reads, 1);
    let mut expected = frames.clone();
    expected.reverse();
    assert_eq!(
        serde_json::to_vec(&actual?)?,
        serde_json::to_vec(&expected)?
    );

    let middle = frame("b", 7)?;
    save(&store, "b", &[middle.clone()])?;
    let (actual, reads) = list(&mut store);
    assert_eq!(reads, 3);
    expected.insert(4, middle);
    expected.truncate(8);
    assert_eq!(
        serde_json::to_vec(&actual?)?,
        serde_json::to_vec(&expected)?
    );
    let first = &expected[0];
    let reference = Reference {
        run_id: first["runId"].as_str().unwrap().into(),
        frame_id: first["id"].as_str().unwrap().into(),
    };
    assert_eq!(
        store.transaction(|db| resolve(db, "p", "object", "version", &reference))?,
        *first
    );
    Ok(())
}

#[test]
fn recent_preview_list_keeps_first_match_and_original_error_order() -> Result<()> {
    let root = tempfile::tempdir()?;
    let mut store = Store::open(root.path())?;
    let first = frame("a", 1)?;
    let middle = frame("a", 2)?;
    let last = frame("a", 3)?;
    let mut duplicate = first.clone();
    duplicate["selection"]["prompt"] = json!("Not the first record");
    duplicate["savedAt"] = json!("2026-12-09T00:00:04Z");
    let mut unrelated = frame("a", 5)?;
    unrelated["selection"] = Value::Null;
    unrelated["frame"]["sha256"] = json!("not a valid image hash");
    save(
        &store,
        "a",
        &[first.clone(), middle.clone(), duplicate, unrelated],
    )?;
    let (actual, reads) = list(&mut store);
    assert_eq!(reads, 1);
    let actual = actual?;
    assert_eq!(actual, vec![first.clone(), middle.clone(), first.clone()]);

    let mut broken_scope = last.clone();
    broken_scope["source"]["runId"] = json!("other");
    let mut broken_png = middle.clone();
    broken_png["frame"]["sha256"] = json!("bad");
    save(&store, "a", &[first.clone(), broken_png, broken_scope])?;
    assert_eq!(
        list(&mut store).0.unwrap_err().to_string(),
        "PREVIEW_FEEDBACK_SOURCE_MISMATCH"
    );

    let mut missing = middle.clone();
    missing["runId"] = json!("absent");
    save(&store, "a", &[first.clone(), missing, last.clone()])?;
    assert_eq!(
        list(&mut store).0.unwrap_err().to_string(),
        "PREVIEW_SAVED_NOT_FOUND"
    );
    let mut malformed = middle.clone();
    malformed["runId"] = json!("malformed");
    store.put("objectPreviewFrames", "malformed", &json!({}))?;
    save(&store, "a", &[first.clone(), malformed, last.clone()])?;
    assert!(list(&mut store)
        .0
        .unwrap_err()
        .to_string()
        .contains("expected a sequence"));

    save(&store, "a", &[first.clone(), middle.clone(), last.clone()])?;
    assert_eq!(list(&mut store).0?, vec![last, middle, first]);
    Ok(())
}
