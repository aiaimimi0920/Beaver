use super::{
    super::{
        live_preview::{Camera, View},
        live_preview_monitor::verified_540p_sequence,
        runner,
        service::{Service, Tools},
        test_support::Fixture,
    },
    wait_frame,
};
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::Path,
    sync::{atomic::AtomicBool, Arc, Mutex},
    thread,
    time::{Duration, Instant},
};

#[test]
fn live_preview_ack_requires_current_verified_540p_frame() {
    let mut view = View {
        touched: Instant::now(),
        revision: 2,
        frozen: false,
        camera: Camera::default(),
        width: 960,
        height: 540,
        status: "ready".into(),
        error: None,
        pick_request: Value::Null,
        frame: json!({"sessionId":"session","revision":2,"sequence":7,"frozen":false,
            "width":960,"height":540,"sha256":"a".repeat(64)}),
    };
    assert_eq!(verified_540p_sequence(&view, "session", 0), None);
    assert_eq!(verified_540p_sequence(&view, "session", 6), None);
    assert_eq!(verified_540p_sequence(&view, "other", 7), None);
    assert_eq!(verified_540p_sequence(&view, "session", 7), Some(7));
    for (key, bad) in [
        ("revision", json!(1)),
        ("width", json!(1280)),
        ("height", json!(1080)),
        ("frozen", json!(true)),
        ("sha256", Value::Null),
    ] {
        let original = view.frame[key].clone();
        view.frame[key] = bad;
        assert_eq!(verified_540p_sequence(&view, "session", 7), None);
        view.frame[key] = original;
    }
    view.frozen = true;
    assert_eq!(verified_540p_sequence(&view, "session", 7), None);
    view.frozen = false;
    view.status = "starting".into();
    assert_eq!(verified_540p_sequence(&view, "session", 7), None);
    view.status = "ready".into();
    view.width = 1920;
    view.height = 1080;
    view.frame["width"] = json!(1920);
    view.frame["height"] = json!(1080);
    assert_eq!(verified_540p_sequence(&view, "session", 7), None);
}

fn frame_sequence(frame: &Value) -> u64 {
    frame["sequence"].as_u64().expect("verified frame sequence")
}

fn held_frame(service: &Service, read: &Value, revision: u64) -> Result<Value> {
    let start = Instant::now();
    let mut quiet = Instant::now();
    let mut held = wait_frame(service, read, revision)?["frame"].clone();
    loop {
        thread::sleep(Duration::from_millis(120));
        let next = service.preview("validation.preview.read", read)?;
        assert_eq!(next["status"], "ready");
        let frame = &next["frame"];
        assert_eq!(frame["revision"], revision);
        if frame_sequence(frame) != frame_sequence(&held) {
            held = frame.clone();
            quiet = Instant::now();
        } else if quiet.elapsed() >= Duration::from_millis(1100) {
            assert_eq!(frame, &held);
            return Ok(held);
        }
        ensure!(
            start.elapsed() < Duration::from_secs(7),
            "Verified identical frames did not settle"
        );
    }
}

fn view(
    service: &Service,
    read: &Value,
    revision: u64,
    [width, height]: [u32; 2],
    yaw: u32,
    frozen: bool,
) -> Result<Value> {
    service.preview("validation.preview.view", &json!({
        "projectId":"p","sessionId":read["sessionId"],"revision":revision,"width":width,"height":height,
        "frozen":frozen,"camera":{"yaw":yaw,"pitch":0,"panX":0,"panY":0,"zoom":0}
    }))?;
    Ok(wait_frame(service, read, revision)?["frame"].clone())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn live_preview_real_deduplicates_verified_540p_frames_only() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    let mut fixture = Fixture::new()?;
    const SCENE: &str = "dedup_fixture.tscn";
    fs::remove_file(fixture.project.join("export_presets.cfg"))?;
    fs::write(
        fixture.project.join("project.godot"),
        concat!(
            "config_version=5\n[display]\nwindow/size/viewport_width=1200\n",
            "window/size/viewport_height=900\nwindow/stretch/mode=\"disabled\"\n",
            "[rendering]\nrenderer/rendering_method=\"gl_compatibility\"\n",
        ),
    )?;
    fs::write(
        fixture.project.join("live_layout_fixture.gd"),
        include_str!("../../../../resources/preview/tests/live_layout_fixture.gd"),
    )?;
    fs::write(
        fixture.project.join(SCENE),
        concat!(
            "[gd_scene load_steps=2 format=3]\n",
            "[ext_resource type=\"Script\" path=\"res://live_layout_fixture.gd\" id=\"1\"]\n",
            "[node name=\"SyntheticAuthored\" type=\"Node3D\"]\nscript = ExtResource(\"1\")\n",
        ),
    )?;
    let mut flow = fixture.flow()?;
    flow.definition.entry = SCENE.into();
    flow.definition.config.width = 960;
    flow.definition.config.height = 540;
    flow.definition.steps = serde_json::from_value(json!([{"id":"preview","kind":"capture"}]))?;
    let mut run = fixture.run(Some(flow))?;
    run.kind = "objectPreview".into();
    // Opening the live route authenticates the source capture dimensions too.
    runner::execute(
        &fixture.files,
        Path::new(&engine),
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    ensure!(
        run.status == "completed",
        "Source capture failed: {:?}",
        run.error
    );
    fixture.save(&run)?;
    fixture.store.put(
        "objectScenePreviewSource",
        &run.id,
        &json!({
            "runId":run.id,"sourceDigest":run.snapshot_id,"projectConfig":"frozen",
            "target":{"projectId":"p","objectId":"object","versionId":"version","path":SCENE,
                "sha256":run.snapshot[SCENE]}
        }),
    )?;
    let service = Service::start(
        Arc::new(Mutex::new(fixture.store)),
        Arc::new(fixture.files),
        Arc::new(move |_| {
            Ok(Tools {
                engine: engine.clone().into(),
                ffmpeg: None,
            })
        }),
        Arc::new(|| {}),
    )?;
    let result = (|| -> Result<()> {
        let opened = service.preview(
            "validation.preview.open",
            &json!({"projectId":"p","runId":run.id,"requestId":"dedup-live"}),
        )?;
        let read = json!({"projectId":"p","sessionId":opened["sessionId"]});
        let stable = held_frame(&service, &read, 0)?;
        assert!(stable.get("acceptedSequence").is_none());
        let saved = service.preview(
            "validation.preview.capture",
            &json!({
                "projectId":"p","sessionId":read["sessionId"],"runId":run.id,
                "revision":0,"requestId":"save-dedup"
            }),
        )?;
        assert_eq!(saved["frame"], stable);
        assert_eq!(saved["snapshotId"], run.snapshot_id);
        let payload = stable["dataUrl"]
            .as_str()
            .and_then(|url| url.strip_prefix("data:image/png;base64,"))
            .unwrap();
        let bytes = STANDARD.decode(payload)?;
        assert_eq!(stable["sha256"], format!("{:x}", Sha256::digest(&bytes)));
        let pixels = image::load_from_memory(&bytes)?;
        assert_eq!((pixels.width(), pixels.height()), (960, 540));

        let new_revision = view(&service, &read, 1, [960, 540], 0, false)?;
        assert!(frame_sequence(&new_revision) > frame_sequence(&stable));
        assert_eq!(new_revision["sha256"], stable["sha256"]);
        let moved = view(&service, &read, 2, [960, 540], 25, false)?;
        assert_ne!(moved["sha256"], stable["sha256"]);
        assert_ne!(moved["camera"], stable["camera"]);

        let hd = view(&service, &read, 3, [1920, 1080], 25, false)?;
        assert_eq!(hd["width"], 1920);
        assert_eq!(hd["height"], 1080);
        let start = Instant::now();
        loop {
            let live = service.preview("validation.preview.read", &read)?;
            let frame = &live["frame"];
            assert_eq!(live["status"], "ready");
            assert_eq!(frame["revision"], 3);
            if frame_sequence(frame) > frame_sequence(&hd) {
                assert_eq!(frame["sha256"], hd["sha256"]);
                break;
            }
            ensure!(
                start.elapsed() < Duration::from_secs(6),
                "1080p live frames stopped"
            );
            thread::sleep(Duration::from_millis(120));
        }
        let frozen = view(&service, &read, 4, [1920, 1080], 25, true)?;
        assert_eq!(frozen["frozen"], true);
        assert_eq!(frozen, held_frame(&service, &read, 4)?);
        service.preview("validation.preview.close", &read)?;
        Ok(())
    })();
    let shutdown = service.shutdown();
    result?;
    shutdown
}
