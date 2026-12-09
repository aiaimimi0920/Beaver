//! Opt-in GPU acceptance through the frozen source, live session and pick routes.
use super::{
    super::{
        evidence, repository, runner,
        service::{Service, Tools},
        test_support::Fixture,
    },
    wait_frame,
};
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use image::{Rgb, RgbImage};
use serde_json::{json, Value};
use std::{
    fs,
    path::Path,
    sync::{atomic::AtomicBool, Arc, Mutex},
    thread,
    time::{Duration, Instant},
};

const SCENE: &str = "layout_fixture.tscn";
const SCRIPT: &str = "live_layout_fixture.gd";
const SIDE: [u32; 2] = [1200, 900];
const TOP: [u32; 2] = [1440, 600];

fn authored_scene(
    fixture: &Fixture,
    mode: &str,
    [width, height]: [u32; 2],
    hdr_2d: bool,
) -> Result<()> {
    fs::write(
        fixture.project.join("project.godot"),
        format!(
            concat!(
                "config_version=5\n[display]\nwindow/size/viewport_width={}\n",
                "window/size/viewport_height={}\nwindow/stretch/mode=\"{}\"\n",
                "window/stretch/aspect=\"keep\"\n[rendering]\n",
                "renderer/rendering_method=\"gl_compatibility\"\nviewport/hdr_2d={}\n"
            ),
            width, height, mode, hdr_2d
        ),
    )?;
    fs::write(
        fixture.project.join(SCRIPT),
        include_str!("../../../../resources/preview/tests/live_layout_fixture.gd"),
    )?;
    fs::write(
        fixture.project.join(SCENE),
        concat!(
            "[gd_scene load_steps=2 format=3]\n",
            "[ext_resource type=\"Script\" path=\"res://live_layout_fixture.gd\" id=\"1\"]\n",
            "[node name=\"SyntheticAuthored\" type=\"Node3D\"]\nscript = ExtResource(\"1\")\n"
        ),
    )?;
    Ok(())
}

fn ask_pick(
    service: &Service,
    read: &Value,
    frame: &Value,
    id: &str,
    [x, y]: [f64; 2],
    rect: Option<[f64; 4]>,
) -> Result<Value> {
    let mut request = json!({
        "projectId":read["projectId"],"sessionId":read["sessionId"],
        "requestId":id,"revision":frame["revision"],"sequence":frame["sequence"],
        "sha256":frame["sha256"],"point":{"x":x,"y":y}
    });
    if let Some([x, y, width, height]) = rect {
        request["rectangle"] = json!({"x":x,"y":y,"width":width,"height":height});
    }
    let start = Instant::now();
    loop {
        let response = service.preview("validation.preview.pick", &request)?;
        if response["status"] == "ready" {
            let receipt = response["result"].clone();
            assert_eq!(receipt["sha256"], frame["sha256"]);
            assert_eq!(receipt["revision"], frame["revision"]);
            assert_eq!(receipt["sequence"], frame["sequence"]);
            assert!((receipt["point"]["x"].as_f64().unwrap() - x).abs() < 1e-10);
            assert!((receipt["point"]["y"].as_f64().unwrap() - y).abs() < 1e-10);
            return Ok(receipt);
        }
        ensure!(
            start.elapsed() < Duration::from_secs(20),
            "Pick timed out: {id}"
        );
        thread::sleep(Duration::from_millis(100));
    }
}

fn around([x, y]: [f64; 2]) -> Option<[f64; 4]> {
    Some([x - 0.022, y - 0.022, 0.044, 0.044])
}

fn check_layout(image: &RgbImage, logical: [u32; 2], mode: &str) {
    assert_eq!(image.dimensions(), (960, 540));
    assert!(image.pixels().filter(|p| **p == Rgb([255, 255, 0])).count() > 1_000);
    let black = Rgb([0, 0, 0]);
    if mode == "disabled" {
        assert_ne!(image.get_pixel(1, 270), &black);
        assert_ne!(image.get_pixel(480, 1), &black);
    } else if logical == SIDE {
        assert_eq!(image.get_pixel(20, 270), &black);
        assert_eq!(image.get_pixel(939, 270), &black);
        assert_ne!(image.get_pixel(480, 1), &black);
    } else {
        assert_eq!(image.get_pixel(480, 20), &black);
        assert_eq!(image.get_pixel(480, 519), &black);
        assert_ne!(image.get_pixel(1, 270), &black);
    }
}

fn check_picks(
    service: &Service,
    read: &Value,
    frame: &Value,
    logical: [u32; 2],
    mode: &str,
) -> Result<()> {
    let (label, visible, excluded, straddle) = if mode == "disabled" {
        ("Center", [0.5, 0.5], [0.04, 0.5], None)
    } else if logical == SIDE {
        (
            "LeftEdge",
            [0.1625, 0.5],
            [0.05, 0.5],
            Some([0.02, 0.45, 0.19, 0.1]),
        )
    } else {
        (
            "TopEdge",
            [0.5, 0.16667],
            [0.5, 0.05],
            Some([0.45, 0.02, 0.1, 0.19]),
        )
    };
    let point = ask_pick(service, read, frame, "object-point", visible, None)?;
    assert_eq!(point["hit"]["nodePath"], label);
    let region = ask_pick(service, read, frame, "object-box", visible, around(visible))?;
    assert_eq!(region["nodePaths"], json!([label]));
    assert!(ask_pick(service, read, frame, "bar-point", excluded, None)?["hit"].is_null());
    assert_eq!(
        ask_pick(service, read, frame, "bar-box", excluded, around(excluded))?["nodePaths"],
        json!([])
    );
    if straddle.is_some() {
        let clipped = ask_pick(
            service,
            read,
            frame,
            "clip-crossing-box",
            excluded,
            straddle,
        )?;
        assert_eq!(clipped["nodePaths"], json!([label]));
    }
    Ok(())
}

fn exercise(engine: &str, mode: &str, logical: [u32; 2], hdr_2d: bool) -> Result<()> {
    let mut fixture = Fixture::new()?;
    authored_scene(&fixture, mode, logical, hdr_2d)?;
    fs::remove_file(fixture.project.join("export_presets.cfg"))?;
    let mut flow = fixture.flow()?;
    flow.definition.entry = SCENE.into();
    flow.definition.config.width = 960;
    flow.definition.config.height = 540;
    flow.definition.steps = serde_json::from_value(json!([
        {"id":"settle","kind":"wait","frames":30},
        {"id":"preview","kind":"capture"}
    ]))?;
    let mut run = fixture.run(Some(flow))?;
    run.kind = "objectPreview".into();
    runner::execute(
        &fixture.files,
        Path::new(engine),
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    assert_eq!(
        run.status, "completed",
        "{mode} {logical:?}: {:?}",
        run.error
    );
    assert_eq!(run.evidence.len(), 1);
    let fixture_frame = &run.evidence[0];
    let reference = fs::read(evidence::media_path(
        &fixture.files,
        &run,
        &fixture_frame.id,
    )?)?;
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
    // The live run must use the same frozen authored files, not current disk.
    fs::remove_file(fixture.project.join(SCENE))?;
    fs::remove_file(fixture.project.join(SCRIPT))?;
    let engine = engine.to_owned();
    let store = Arc::new(Mutex::new(fixture.store));
    let service = Service::start(
        store.clone(),
        Arc::new(fixture.files),
        Arc::new(move |_| {
            Ok(Tools {
                engine: engine.clone().into(),
                ffmpeg: None,
            })
        }),
        Arc::new(|| {}),
    )?;
    let result =
        (|| -> Result<()> {
            let opened = service.preview(
                "validation.preview.open",
                &json!({"projectId":"p","runId":run.id,"requestId":"layout"}),
            )?;
            let read = json!({"projectId":"p","sessionId":opened["sessionId"]});
            let first = wait_frame(&service, &read, 0)?;
            assert_eq!(first["frame"]["sha256"], fixture_frame.sha256);
            service.preview("validation.preview.view", &json!({
            "projectId":"p","sessionId":read["sessionId"],"revision":1,"width":960,"height":540,
            "frozen":true,"camera":{"yaw":0,"pitch":0,"panX":0,"panY":0,"zoom":0}
        }))?;
            let frozen = wait_frame(&service, &read, 1)?;
            assert_eq!(frozen["snapshotId"], run.snapshot_id);
            let frame = &frozen["frame"];
            assert_eq!(frame["sha256"], fixture_frame.sha256);
            let encoded = frame["dataUrl"]
                .as_str()
                .and_then(|data| data.strip_prefix("data:image/png;base64,"))
                .context("live preview receipt must include a PNG")?;
            let png = STANDARD.decode(encoded)?;
            assert!(
                png == reference,
                "{mode} {logical:?}: rendered PNG diverged from frozen capture"
            );
            let image = image::load_from_memory(&png)?.to_rgb8();
            check_layout(&image, logical, mode);
            if hdr_2d {
                let authored = [36, 48, 78];
                let actual = image.get_pixel(535, 525).0;
                assert!(
                    actual
                        .into_iter()
                        .zip(authored)
                        .all(|(seen, authored)| seen.abs_diff(authored) <= 2),
                    "Compatibility preview altered the authored midtone: {actual:?}"
                );
            }
            assert_eq!(frame["frozen"], true);
            check_picks(&service, &read, frame, logical, mode)?;
            let saved = service.preview(
                "validation.preview.capture",
                &json!({
                    "projectId":"p","sessionId":read["sessionId"],"runId":run.id,
                    "revision":1,"requestId":"save-layout"
                }),
            )?;
            assert_eq!(saved["frame"]["sha256"], fixture_frame.sha256);
            assert_eq!(saved["snapshotId"], run.snapshot_id);
            let original: super::super::model::Run =
                repository::get(&store.lock().unwrap(), "validationRun", &run.id)?;
            assert_eq!(serde_json::to_value(original)?, serde_json::to_value(&run)?);
            service.preview("validation.preview.close", &read)?;
            println!(
                "Authored layout {mode} {logical:?}: {}",
                fixture_frame.sha256
            );
            Ok(())
        })();
    let shutdown = service.shutdown();
    result?;
    shutdown
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn live_preview_real_preserves_authored_bars_hud_and_frozen_picks() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    for (mode, logical) in [
        ("viewport", SIDE),
        ("viewport", TOP),
        ("canvas_items", SIDE),
        ("canvas_items", TOP),
        ("disabled", SIDE),
    ] {
        exercise(&engine, mode, logical, false)?;
    }
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn live_preview_real_hdr_matches_frozen_capture_colors() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    exercise(&engine, "disabled", [960, 540], true)
}
