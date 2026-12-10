//! Persistence parity for saving already validated preview data.
use super::{call, repository, KIND};
use crate::{
    project_storage::ProjectStore,
    validation::{
        model::Run,
        service::{State, Storage},
    },
};
use anyhow::{Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use image::{codecs::png::PngEncoder, ColorType, ImageEncoder};
use rusqlite::{Connection, OpenFlags, OptionalExtension};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs,
    path::PathBuf,
    sync::{atomic::AtomicBool, Arc, Mutex},
};

const CAPTURE: &str = "validation.preview.capture";

struct Capture {
    state: State,
    run: Run,
    source: Value,
    temp: tempfile::TempDir,
}

impl Capture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::write(root.join("project.godot"), "config_version=5\n")?;
        fs::write(
            root.join("actor.tscn"),
            "[gd_scene format=3]\n\n[node name=\"Actor\" type=\"Node3D\"]\n",
        )?;
        let runtime = ProjectStore::initialize(root, "p")?.into_runtime();
        let store = runtime.store();
        let files = runtime.files();
        let snapshot = files.capture(root)?;
        let mut run = {
            let db = store.lock().unwrap();
            db.put("project", "p", &json!({"id":"p","path":root}))?;
            repository::build_run(&db, "p", snapshot, None, None, None)?
        };
        run.kind = "objectPreview".into();
        run.status = "completed".into();
        let source = json!({"runId":run.id,"target":{"projectId":"p","objectId":"object",
            "versionId":"version","path":"actor.tscn","sha256":run.snapshot["actor.tscn"]}});
        {
            let db = store.lock().unwrap();
            db.put("validationRun", &run.id, &run)?;
            db.put("objectScenePreviewSource", &run.id, &source)?;
        }
        let storage = Storage {
            store: store.clone(),
            files: files.clone(),
            project_id: Some("p".into()),
            draining: false,
            work_gate: Default::default(),
        };
        let state = State {
            store,
            files,
            storage: Arc::new(move |_| Ok(storage.clone())),
            enumerate: Arc::new(|| Ok(vec![])),
            resolve: Arc::new(|_| anyhow::bail!("Capture must not start an engine")),
            changed: Arc::new(|| {}),
            stop: AtomicBool::new(false),
            active: Mutex::new(BTreeMap::new()),
        };
        Ok(Self {
            state,
            run,
            source,
            temp,
        })
    }

    fn path(&self) -> PathBuf {
        self.temp.path().join(".beaver/project.sqlite")
    }

    fn raw(&self, kind: &str, key: &str) -> Result<Option<String>> {
        Ok(
            Connection::open_with_flags(self.path(), OpenFlags::SQLITE_OPEN_READ_ONLY)?
                .query_row(
                    "SELECT value FROM entities WHERE kind=? AND id=?",
                    [kind, key],
                    |row| row.get(0),
                )
                .optional()?,
        )
    }

    fn input(&self, id: &str, frame: &Value) -> Value {
        json!({"projectId":"p","runId":self.run.id,"requestId":id,"sessionId":"s","revision":1,
            "selection":{"kind":"image-regions","sequence":frame["sequence"],"sha256":frame["sha256"],
                "regions":[{"x":0.125,"y":0.25,"width":0.5,"height":0.5,"prompt":"调整灯光"}],
                "prompt":"保持轮廓不变","coordinateSpace":"normalized-image","hitCapability":"unavailable"}})
    }

    fn save(&self, input: &Value, frame: Option<Value>) -> Result<Option<Value>> {
        call(&self.state, CAPTURE, input, frame)
    }
}

fn image(sequence: u8) -> Result<Value> {
    let bytes: Vec<_> = (0u8..=255)
        .cycle()
        .take(16 * 12 * 3)
        .map(|sample| sample.wrapping_add(sequence))
        .collect();
    let mut encoded = Vec::new();
    PngEncoder::new(&mut encoded).write_image(&bytes, 16, 12, ColorType::Rgb8.into())?;
    Ok(
        json!({"sessionId":"s","sequence":sequence,"revision":1,"frozen":true,
        "width":16,"height":12,"sha256":format!("{:x}",Sha256::digest(&encoded)),
        "dataUrl":format!("data:image/png;base64,{}",STANDARD.encode(encoded))}),
    )
}

#[test]
fn saved_preview_capture_preserves_raw_archive_receipt_and_idempotent_reply() -> Result<()> {
    let fixture = Capture::new()?;
    let mut archived = Vec::new();
    for sequence in 1..=2 {
        let request_id = format!("capture-{sequence}");
        let frame = image(sequence)?;
        let input = fixture.input(&request_id, &frame);
        assert!(fixture.save(&input, None)?.is_none());
        let saved = fixture
            .save(&input, Some(frame.clone()))?
            .context("missing capture")?;
        let mut expected = json!({"projectId":"p","runId":fixture.run.id,"snapshotId":fixture.run.snapshot_id,
            "source":fixture.source,"savedAt":saved["savedAt"],"frame":frame,
            "selection":input["selection"]});
        expected["id"] = json!(repository::digest(&expected)?);
        assert_eq!(serde_json::to_vec(&saved)?, serde_json::to_vec(&expected)?);
        let key = repository::digest(&json!(["p", request_id]))?;
        let hash = repository::digest(&json!([CAPTURE, input]))?;
        let receipt = json!({"projectId":"p","hash":hash,"result":expected});
        archived.push(expected);
        assert_eq!(
            fixture.raw(KIND, &fixture.run.id)?,
            Some(serde_json::to_string(&archived)?)
        );
        assert_eq!(
            fixture.raw("validationRequest", &key)?,
            Some(serde_json::to_string(&receipt)?)
        );
        assert_eq!(fixture.save(&input, None)?, Some(saved));
        let mut changed = input;
        changed["selection"]["prompt"] = json!("different intent");
        assert_eq!(
            fixture.save(&changed, None).unwrap_err().to_string(),
            "requestId was already used with different parameters"
        );
    }
    Ok(())
}

#[test]
fn saved_preview_capture_rolls_back_append_if_receipt_cannot_commit() -> Result<()> {
    let fixture = Capture::new()?;
    let first = image(1)?;
    fixture.save(&fixture.input("first", &first), Some(first))?;
    let next = image(2)?;
    let input = fixture.input("next", &next);
    let key = repository::digest(&json!(["p", "next"]))?;
    let before = fixture
        .raw(KIND, &fixture.run.id)?
        .context("missing archive")?;
    let connection = Connection::open(fixture.path())?;
    connection.execute_batch(
        "CREATE TRIGGER reject_capture_receipt BEFORE INSERT ON entities
         WHEN NEW.kind='validationRequest' BEGIN SELECT RAISE(ABORT, 'fixture receipt failure'); END;",
    )?;
    assert!(fixture
        .save(&input, Some(next.clone()))
        .unwrap_err()
        .to_string()
        .contains("fixture receipt failure"));
    assert_eq!(fixture.raw(KIND, &fixture.run.id)?, Some(before));
    assert_eq!(fixture.raw("validationRequest", &key)?, None);
    connection.execute_batch("DROP TRIGGER reject_capture_receipt;")?;
    let recovered = fixture
        .save(&input, Some(next))?
        .context("missing capture")?;
    assert_eq!(fixture.save(&input, None)?, Some(recovered));
    Ok(())
}

#[test]
fn saved_preview_archive_limit_matches_compact_json_and_never_writes_an_oversize_receipt(
) -> Result<()> {
    let mut example = json!({
        "padding":"",
        "nested":{"number":-2.5,"text":"换行\n和引号\"","sequence":[null,true,1,42]}
    });
    let base = serde_json::to_vec(std::slice::from_ref(&example))?.len();
    example["padding"] = Value::String("x".repeat(super::MAX_BYTES - base - 1));
    super::check_archive_size(std::slice::from_ref(&example))?;
    for too_large in [false, true] {
        let Value::String(padding) = &mut example["padding"] else {
            unreachable!("fixture padding is text")
        };
        padding.push('x');
        let result = super::check_archive_size(std::slice::from_ref(&example));
        if too_large {
            assert_eq!(
                result.unwrap_err().to_string(),
                "PREVIEW_SAVED_STORAGE_LIMIT"
            );
        } else {
            result?;
        }
    }

    drop(example);
    let fixture = Capture::new()?;
    let request_id = "over-cap-retry";
    let png = image(1)?;
    let input = fixture.input(request_id, &png);
    let mut enlarged = png.clone();
    // Escaping makes this archive exceed the *wire byte* cap even though
    // the padding string itself is only about 8 MiB. PNG/hash remain valid.
    enlarged["legacyMetadata"] = Value::String("\"".repeat(super::MAX_BYTES / 2));
    let key = repository::digest(&json!(["p", request_id]))?;
    assert_eq!(
        fixture
            .save(&input, Some(enlarged))
            .unwrap_err()
            .to_string(),
        "PREVIEW_SAVED_STORAGE_LIMIT"
    );
    assert_eq!(fixture.raw(KIND, &fixture.run.id)?, None);
    assert_eq!(fixture.raw("validationRequest", &key)?, None);
    let valid = fixture
        .save(&input, Some(png))?
        .context("under-cap capture missing")?;
    assert_eq!(fixture.save(&input, None)?, Some(valid));
    Ok(())
}
