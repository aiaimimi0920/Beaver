//! Graphical regression for the authored-camera, observer and frozen pick flow.
use super::super::{
    runner,
    service::{Service, Tools},
    test_support::Fixture,
};
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use image::RgbImage;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::Path,
    sync::{atomic::AtomicBool, Arc, Mutex},
    thread,
    time::{Duration, Instant},
};

const SCENE: &str = "camera_fixture.tscn";

fn source(fixture: &Fixture) -> Result<()> {
    fs::remove_file(fixture.project.join("export_presets.cfg"))?;
    fs::write(
        fixture.project.join("project.godot"),
        concat!(
            "config_version=5\n[display]\nwindow/size/viewport_width=960\n",
            "window/size/viewport_height=540\nwindow/stretch/mode=\"disabled\"\n",
            "[rendering]\nrenderer/rendering_method=\"gl_compatibility\"\n"
        ),
    )?;
    fs::write(
        fixture.project.join("live_camera_fixture.gd"),
        include_str!("../../../../resources/preview/tests/live_camera_fixture.gd"),
    )?;
    fs::write(
        fixture.project.join(SCENE),
        concat!(
            "[gd_scene load_steps=2 format=3]\n",
            "[ext_resource type=\"Script\" path=\"res://live_camera_fixture.gd\" id=\"1\"]\n",
            "[node name=\"SyntheticCamera\" type=\"Node3D\"]\nscript = ExtResource(\"1\")\n"
        ),
    )?;
    Ok(())
}

fn view(service: &Service, read: &Value, revision: u64, pan_x: f64, frozen: bool) -> Result<()> {
    service.preview(
        "validation.preview.view",
        &json!({"projectId":"p","sessionId":read["sessionId"],"revision":revision,
            "width":960,"height":540,"frozen":frozen,
            "camera":{"yaw":0,"pitch":0,"panX":pan_x,"panY":0,"zoom":0}}),
    )?;
    Ok(())
}

fn image(frame: &Value) -> Result<RgbImage> {
    let data = frame["dataUrl"]
        .as_str()
        .and_then(|url| url.strip_prefix("data:image/png;base64,"))
        .context("Missing live PNG")?;
    let png = STANDARD.decode(data)?;
    ensure!(frame["sha256"] == format!("{:x}", Sha256::digest(&png)));
    let image = image::load_from_memory(&png)?.into_rgb8();
    ensure!(image.dimensions() == (960, 540));
    Ok(image)
}

fn shot(
    service: &Service,
    read: &Value,
    revision: u64,
    x: f64,
    color: [u8; 3],
    wait_for_authored_cut: bool,
) -> Result<Value> {
    let deadline = Instant::now() + Duration::from_secs(12);
    loop {
        let value = service.preview("validation.preview.read", read)?;
        ensure!(value["status"] != "closed", "Preview closed: {value}");
        let frame = &value["frame"];
        if frame["revision"] == revision
            && frame["camera"]["transform"][3][0]
                .as_f64()
                .is_some_and(|current| (current - x).abs() < 0.0001)
        {
            let pixels = image(frame)?;
            if !wait_for_authored_cut || pixels.get_pixel(10, 10).0 == [255, 0, 255] {
                ensure!(
                    pixels.get_pixel(480, 270).0 == color,
                    "Recorded camera x={x} did not produce expected centre colour {color:?}"
                );
                return Ok(frame.clone());
            }
        }
        ensure!(
            Instant::now() < deadline,
            "Missing camera x={x}, view {revision}"
        );
        thread::sleep(Duration::from_millis(110));
    }
}

fn check_frozen_pick(service: &Service, read: &Value, frame: &Value) -> Result<()> {
    let pick = json!({"projectId":"p","sessionId":read["sessionId"],"requestId":"camera-centre",
        "revision":frame["revision"],"sequence":frame["sequence"],"sha256":frame["sha256"],
        "point":{"x":0.5,"y":0.5}});
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        let response = service.preview("validation.preview.pick", &pick)?;
        if response["status"] == "ready" {
            let receipt = &response["result"];
            ensure!(receipt["hit"]["nodePath"] == "CutBlue");
            ensure!(receipt["sha256"] == frame["sha256"]);
            ensure!(receipt["sequence"] == frame["sequence"]);
            return Ok(());
        }
        ensure!(
            Instant::now() < deadline,
            "Frozen camera pick never responded"
        );
        thread::sleep(Duration::from_millis(110));
    }
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn live_preview_real_follows_authored_camera_until_manual_view_and_resets() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    let mut fixture = Fixture::new()?;
    source(&fixture)?;
    let mut flow = fixture.flow()?;
    flow.definition.entry = SCENE.into();
    flow.definition.config.width = 960;
    flow.definition.config.height = 540;
    flow.definition.steps = serde_json::from_value(json!([{"id":"preview","kind":"capture"}]))?;
    let mut run = fixture.run(Some(flow))?;
    run.kind = "objectPreview".into();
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
        "Authored source failed: {:?}",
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
            &json!({"projectId":"p","runId":run.id,"requestId":"authored-camera"}),
        )?;
        let read = json!({"projectId":"p","sessionId":opened["sessionId"]});
        shot(&service, &read, 0, -4.0, [255, 0, 0], false)?;
        shot(&service, &read, 0, 4.0, [0, 255, 0], false)?;
        let cut = shot(&service, &read, 0, 12.5, [0, 0, 255], false)?;
        view(&service, &read, 1, 0.0, true)?;
        let frozen = shot(&service, &read, 1, 12.5, [0, 0, 255], false)?;
        ensure!(frozen["frozen"] == true && frozen["sha256"] == cut["sha256"]);
        check_frozen_pick(&service, &read, &frozen)?;
        let saved = service.preview(
            "validation.preview.capture",
            &json!({
                "projectId":"p","sessionId":read["sessionId"],"runId":run.id,
                "revision":1,"requestId":"save-authored-cut"
            }),
        )?;
        ensure!(saved["frame"]["sha256"] == frozen["sha256"]);
        ensure!(saved["frame"]["camera"] == frozen["camera"]);
        ensure!(saved["snapshotId"] == run.snapshot_id);
        view(&service, &read, 2, 0.8, false)?;
        shot(&service, &read, 2, 20.5, [255, 255, 0], true)?;
        view(&service, &read, 3, 0.0, false)?;
        shot(&service, &read, 3, 4.0, [0, 255, 0], true)?;
        service.preview("validation.preview.close", &read)?;
        Ok(())
    })();
    let shutdown = service.shutdown();
    result?;
    shutdown
}
