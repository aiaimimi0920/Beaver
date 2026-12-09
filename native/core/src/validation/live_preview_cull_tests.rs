//! Real frozen screenshot and selection receipts for face culling and viewport worlds.
use super::{
    super::{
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

const SCENE: &str = "cull_fixture.tscn";

fn write_fixture(fixture: &Fixture, script: &str, properties: &str) -> Result<()> {
    fs::remove_file(fixture.project.join("export_presets.cfg"))?;
    fs::write(
        fixture.project.join("project.godot"),
        concat!(
            "config_version=5\n[display]\nwindow/size/viewport_width=960\n",
            "window/size/viewport_height=540\nwindow/stretch/mode=\"disabled\"\n",
            "[rendering]\nrenderer/rendering_method=\"gl_compatibility\"\n"
        ),
    )?;
    fs::write(fixture.project.join("live_cull_fixture.gd"), script)?;
    fs::write(
        fixture.project.join(SCENE),
        format!(
            concat!(
                "[gd_scene load_steps=2 format=3]\n",
                "[ext_resource type=\"Script\" path=\"res://live_cull_fixture.gd\" id=\"1\"]\n",
                "[node name=\"SyntheticFaceCull\" type=\"Node3D\"]\nscript = ExtResource(\"1\")\n{}"
            ),
            properties
        ),
    )?;
    Ok(())
}

fn pick(
    service: &Service,
    read: &Value,
    frame: &Value,
    name: &str,
    [x, y]: [f64; 2],
    through_box: bool,
) -> Result<Value> {
    let suffix = if through_box { "box" } else { "point" };
    let mut query = json!({"projectId":"p","sessionId":read["sessionId"],
        "requestId":format!("{name}-{suffix}"),"revision":frame["revision"],
        "sequence":frame["sequence"],"sha256":frame["sha256"],"point":{"x":x,"y":y}});
    if through_box {
        query["rectangle"] = json!({"x":x-0.035,"y":y-0.036,"width":0.07,"height":0.072});
    }
    let deadline = Instant::now() + Duration::from_secs(12);
    loop {
        let response = service.preview("validation.preview.pick", &query)?;
        if response["status"] == "ready" {
            let receipt = response["result"].clone();
            for key in [
                "requestId",
                "sessionId",
                "revision",
                "sequence",
                "sha256",
                "point",
            ] {
                assert_eq!(receipt[key], query[key]);
            }
            assert_eq!(receipt["rectangle"], query["rectangle"]);
            return Ok(receipt);
        }
        ensure!(Instant::now() < deadline, "Missing {name}-{suffix} receipt");
        thread::sleep(Duration::from_millis(100));
    }
}

fn verified_pixels(frame: &Value) -> Result<image::RgbImage> {
    let url = frame["dataUrl"]
        .as_str()
        .and_then(|value| value.strip_prefix("data:image/png;base64,"))
        .context("Missing frozen preview PNG")?;
    let bytes = STANDARD.decode(url)?;
    assert_eq!(frame["sha256"], format!("{:x}", Sha256::digest(&bytes)));
    let pixels = image::load_from_memory(&bytes)?.into_rgb8();
    assert_eq!(pixels.dimensions(), (960, 540));
    Ok(pixels)
}

fn assert_visible_faces(service: &Service, read: &Value, frame: &Value) -> Result<()> {
    let pixels = verified_pixels(frame)?;
    for (name, world_x, world_y, visible_near, triangle) in [
        ("FrontBackCull", -2.2, 1.0, true, None),
        ("BackBackCull", 0.0, 1.0, false, None),
        ("BackDoubleSide", 2.2, 1.0, true, None),
        ("FrontFrontCull", -2.2, -1.0, false, None),
        ("MirrorFront", 0.0, -1.0, true, None),
        ("MirrorBack", 2.2, -1.0, false, None),
        ("MixedLeft", -2.2, 0.0, false, None),
        ("MixedCenter", 0.0, 0.0, true, Some(3)),
        ("MixedRight", 2.2, 0.0, true, Some(5)),
    ] {
        let x: f64 = 0.5 + world_x / (4.0 * 960.0 / 540.0);
        let y: f64 = 0.5 - world_y / 4.0;
        let color = if visible_near {
            [255, 0, 0]
        } else {
            [0, 255, 0]
        };
        assert_eq!(
            pixels
                .get_pixel((960.0 * x).round() as u32, (540.0 * y).round() as u32)
                .0,
            color,
            "{name}"
        );
        let near = if name.starts_with("Mixed") {
            "MixedNear".into()
        } else {
            format!("{name}Near")
        };
        let far = format!("{name}Far");
        let point = pick(service, read, frame, name, [x, y], false)?;
        let node = if visible_near { &near } else { &far };
        assert_eq!(
            point["hit"]["nodePath"].as_str(),
            Some(node.as_str()),
            "{name}"
        );
        if let Some(index) = triangle {
            assert_eq!(point["hit"]["triangle"], index, "{name}");
        }
        let region = pick(service, read, frame, name, [x, y], true)?;
        assert_eq!(region["nodePaths"], json!([near, far]), "{name}");
    }
    assert_visible_worlds(service, read, frame, &pixels)
}

fn assert_visible_worlds(
    service: &Service,
    read: &Value,
    frame: &Value,
    pixels: &image::RgbImage,
) -> Result<()> {
    for (label, world_x, color, path) in [
        ("other-world", 0.0, [25, 30, 40], None),
        (
            "inherited-world",
            1.5,
            [0, 255, 255],
            Some("InheritedView/SharedCyan"),
        ),
        (
            "rejoined-world",
            -1.5,
            [255, 215, 0],
            Some("Portrait/RejoinedView/SharedGold"),
        ),
    ] {
        let x: f64 = 0.5 + world_x / (4.0 * 960.0 / 540.0);
        let y: f64 = 0.5 - 1.75 / 4.0;
        assert_eq!(
            pixels
                .get_pixel((960.0 * x).round() as u32, (540.0 * y).round() as u32)
                .0,
            color,
            "{label}"
        );
        let point = pick(service, read, frame, label, [x, y], false)?;
        assert_eq!(point["hit"]["nodePath"].as_str(), path, "{label}");
        let region = pick(service, read, frame, label, [x, y], true)?;
        let paths: Vec<_> = path.into_iter().collect();
        assert_eq!(region["nodePaths"], json!(paths), "{label}");
    }
    Ok(())
}

fn exercise_fixture(
    script: &str,
    properties: &str,
    request_id: &str,
    verify_frame: impl FnOnce(&Service, &Value, &Value) -> Result<()>,
) -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    let mut fixture = Fixture::new()?;
    write_fixture(&fixture, script, properties)?;
    let mut flow = fixture.flow()?;
    flow.definition.entry = SCENE.into();
    flow.definition.config.width = 960;
    flow.definition.config.height = 540;
    flow.definition.steps = serde_json::from_value(json!([
        {"id":"settle","kind":"wait","frames":30}, {"id":"preview","kind":"capture"}
    ]))?;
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
        "Source preview failed: {:?}",
        run.error
    );
    fixture.save(&run)?;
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
    let result =
        (|| -> Result<()> {
            let opened = service.preview(
                "validation.preview.open",
                &json!({
                    "projectId":"p","runId":run.id,"requestId":request_id
                }),
            )?;
            let read = json!({"projectId":"p","sessionId":opened["sessionId"]});
            let live = wait_frame(&service, &read, 0)?;
            service.preview("validation.preview.view", &json!({
            "projectId":"p","sessionId":read["sessionId"],"revision":1,"width":960,"height":540,
            "frozen":true,"camera":{"yaw":0,"pitch":0,"panX":0,"panY":0,"zoom":0}
        }))?;
            let frozen = wait_frame(&service, &read, 1)?;
            ensure!(frozen["snapshotId"] == run.snapshot_id);
            let frame = &frozen["frame"];
            assert_eq!(frame["sha256"], live["frame"]["sha256"]);
            assert_eq!(frame["sha256"], run.evidence[0].sha256);
            verify_frame(&service, &read, frame)?;
            service.preview("validation.preview.close", &read)?;
            Ok(())
        })();
    let shutdown = service.shutdown();
    result?;
    shutdown
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn live_preview_real_point_picks_honor_surface_culling_but_boxes_remain_through() -> Result<()> {
    exercise_fixture(
        include_str!("../../../../resources/preview/tests/live_cull_fixture.gd"),
        "",
        "cull-surface-proof",
        assert_visible_faces,
    )
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn live_preview_real_over_budget_grid_preserves_pixels_and_picks() -> Result<()> {
    for properties in ["", "channels = true\n"] {
        exercise_fixture(
            include_str!("../../../../resources/preview/tests/live_pick_budget_fixture.gd"),
            properties,
            "cull-grid-budget-proof",
            |service, read, frame| {
                let pixels = verified_pixels(frame)?;
                // The heavy grid crosses the left frustum boundary. Budgeting
                // skips copies for picking, not the rendered geometry.
                let purple = [179, 42, 191];
                assert_eq!(pixels.get_pixel(100, 270).0, purple);
                assert_ne!(pixels.get_pixel(950, 270).0, purple);
                assert_eq!(pixels.get_pixel(480, 270).0, [0, 255, 0]);
                assert_eq!(frame["picking"]["triangles"], 12);
                assert_eq!(frame["picking"]["skipped"], 1);

                let visible = pick(service, read, frame, "center", [0.5, 0.5], false)?;
                assert_eq!(visible["hit"]["nodePath"], "VisibleCenter");
                let boxed = pick(service, read, frame, "center", [0.5, 0.5], true)?;
                assert_eq!(boxed["nodePaths"], json!(["VisibleCenter"]));
                let grid = [100.0 / 960.0, 0.5];
                let omitted = pick(service, read, frame, "omitted-grid", grid, false)?;
                assert!(omitted["hit"].is_null());
                let boxed = pick(service, read, frame, "omitted-grid", grid, true)?;
                assert_eq!(boxed["nodePaths"], json!([]));
                Ok(())
            },
        )?;
    }
    Ok(())
}
