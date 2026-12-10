use super::*;
use serde_json::Value;
#[path = "object_blender_pick_tests.rs"]
mod picking;

fn wait(service: &Service, input: &Value, revision: u64) -> Result<Value> {
    let start = Instant::now();
    loop {
        let value = service.preview("validation.preview.read", input)?;
        ensure!(
            value["status"] != "closed",
            "Preview closed: {}",
            value["error"]
        );
        if value["frame"]["revision"].as_u64() == Some(revision) {
            return Ok(value["frame"].clone());
        }
        ensure!(
            start.elapsed() < Duration::from_secs(120),
            "Frame timeout: {value}"
        );
        std::thread::sleep(Duration::from_millis(200));
    }
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER and a graphical Blender render device"]
fn object_blender_live_camera_archive_and_lease() -> Result<()> {
    exercise("automatic")
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER and a graphical Blender render device"]
fn object_blender_real_mesh_picking_and_archive() -> Result<()> {
    exercise("picking")
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER and a graphical Blender render device"]
fn object_blender_real_collection_instance_orbits_around_generated_center() -> Result<()> {
    exercise("collection-instance")
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER and a graphical Blender render device"]
fn object_blender_real_orbit_ignores_render_hidden_mesh_bounds() -> Result<()> {
    exercise("direct-hidden-far")
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER and a graphical Blender render device"]
fn object_blender_real_render_only_array_keeps_framed_orbit_receipts() -> Result<()> {
    let reference = exercise_array_orbit("render-viewport-array")?
        .context("Viewport-aligned Blender reference frames missing")?;
    let preview = exercise_array_orbit("render-only-array")?
        .context("Render-only Blender preview frames missing")?;
    assert_eq!(preview, reference);
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_BLENDER with the native mathutils engine"]
fn object_blender_real_shared_vertex_cache_is_local_to_object() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_BLENDER").context("Set BEAVER_TEST_BLENDER")?;
    let work = tempfile::tempdir()?;
    let script = work.path().join("shared_vertices.py");
    fs::write(
        &script,
        include_str!("../../../resources/preview/tests/blender_shared_vertex_fixture.py"),
    )?;
    fs::write(
        work.path().join("blender_picking.py"),
        include_str!("../../../resources/preview/blender_picking.py"),
    )?;
    let mut command = std::process::Command::new(engine);
    command
        .current_dir(work.path())
        .args([
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--threads",
            "2",
            "--python-exit-code",
            "1",
            "--python",
        ])
        .arg(script);
    for variable in [
        "BLENDER_USER_CONFIG",
        "BLENDER_USER_SCRIPTS",
        "BLENDER_USER_DATAFILES",
        "BLENDER_USER_EXTENSIONS",
    ] {
        let directory = work.path().join(variable);
        fs::create_dir(&directory)?;
        command.env(variable, directory);
    }
    let output = command.output()?;
    ensure!(
        output.status.success()
            && String::from_utf8_lossy(&output.stdout)
                .contains("BEAVER_BLENDER_SHARED_VERTEX_OBJECT_SCOPE_OK"),
        "Shared vertex regression failed: {} {}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    Ok(())
}

type ArrayOrbit = [(Value, [u8; 32]); 3];

fn exercise(mode: &str) -> Result<()> {
    exercise_array_orbit(mode).map(|_| ())
}

fn exercise_array_orbit(mode: &str) -> Result<Option<ArrayOrbit>> {
    let array_case = matches!(mode, "render-viewport-array" | "render-only-array");
    let engine = std::env::var("BEAVER_TEST_BLENDER").context("Set BEAVER_TEST_BLENDER")?;
    let (f, target) = capture(&engine, mode)?;
    let receipt = enqueue(
        &f.runtime,
        &json!({"projectId":target.project_id,"target":target,"requestId":"render","resolution":"540p"}),
    )?;
    let service = Service::start(
        f.runtime.store(),
        f.runtime.files(),
        Arc::new(move |context| {
            ensure!(context.engine == "blender", "Wrong live engine selected");
            Ok(Tools {
                engine: engine.clone().into(),
                ffmpeg: None,
            })
        }),
        Arc::new(|| {}),
    )?;
    let result = (|| -> Result<Option<ArrayOrbit>> {
        let start = Instant::now();
        loop {
            let value = latest(&f.runtime, &target)?;
            if value["run"]["status"] == "completed" {
                break;
            }
            ensure!(value["run"]["status"] != "failed", "{value}");
            ensure!(
                start.elapsed() < Duration::from_secs(180),
                "Capture timeout"
            );
            std::thread::sleep(Duration::from_millis(200));
        }
        let open =
            json!({"projectId":target.project_id,"runId":receipt["runId"],"requestId":"live"});
        let opened = service.preview("validation.preview.open", &open)?;
        assert_eq!(
            service.preview("validation.preview.open", &open)?["sessionId"],
            opened["sessionId"]
        );
        let mut other = open.clone();
        other["requestId"] = json!("other");
        assert!(service
            .preview("validation.preview.open", &other)
            .unwrap_err()
            .to_string()
            .contains("PREVIEW_SESSION_LIMIT"));
        let read = json!({"projectId":target.project_id,"sessionId":opened["sessionId"]});
        let first = wait(&service, &read, 0)?;
        assert_eq!(first["width"], 960);
        assert_eq!(first["picking"]["capability"], "frozen-static-mesh-ray");
        if mode == "collection-instance" || array_case {
            assert_eq!(first["picking"]["triangles"], 0);
            assert_eq!(first["picking"]["skipped"], 1);
        }
        if mode == "picking" {
            let live_pick = json!({
                "projectId": target.project_id, "sessionId": opened["sessionId"],
                "requestId": "unfrozen-point", "revision": first["revision"],
                "sequence": first["sequence"], "sha256": first["sha256"],
                "point": {"x": 0.5, "y": 0.5}
            });
            assert!(service
                .preview("validation.preview.pick", &live_pick)
                .unwrap_err()
                .to_string()
                .contains("PREVIEW_PICK_FRAME_MISMATCH"));
        }
        let mut view = read.clone();
        view["revision"] = json!(1);
        view["width"] = json!(960);
        view["height"] = json!(540);
        view["camera"] = json!({"yaw":25,"pitch":10,"panX":0.1,"panY":0.05,"zoom":-0.2});
        if mode == "picking" {
            // Deliberately distant clipping fixtures enlarge the orbit bounds.
            view["camera"] = json!({"yaw":0.025,"pitch":0.01,"panX":0,"panY":0,"zoom":0});
        } else if mode == "collection-instance" {
            view["camera"] = json!({"yaw":100,"pitch":0,"panX":0,"panY":0,"zoom":0});
        } else if mode == "direct-hidden-far" || array_case {
            view["camera"] = json!({"yaw":36,"pitch":-13,"panX":0,"panY":0,"zoom":0});
        }
        service.preview("validation.preview.view", &view)?;
        let moved = wait(&service, &read, 1)?;
        assert_ne!(moved["sha256"], first["sha256"]);
        assert_ne!(moved["camera"]["transform"], first["camera"]["transform"]);
        assert_eq!(moved["picking"], first["picking"]);
        assert_eq!(moved["camera"]["near"], first["camera"]["near"]);
        assert_eq!(moved["camera"]["far"], first["camera"]["far"]);
        {
            use base64::{engine::general_purpose::STANDARD, Engine};
            let bytes = STANDARD.decode(
                moved["dataUrl"]
                    .as_str()
                    .unwrap()
                    .strip_prefix("data:image/png;base64,")
                    .unwrap(),
            )?;
            let image = image::load_from_memory(&bytes)?.to_rgb8();
            let green = image
                .pixels()
                .filter(|p| {
                    u16::from(p[1]) > u16::from(p[0]) + 30 && u16::from(p[1]) > u16::from(p[2]) + 30
                })
                .count();
            assert!(
                green > 1000,
                "Orbit must keep the fixture geometry visible: {green}"
            );
        }
        for (revision, width, height) in [(2, 1280, 720), (3, 1920, 1080), (4, 960, 540)] {
            view["revision"] = json!(revision);
            view["width"] = json!(width);
            view["height"] = json!(height);
            service.preview("validation.preview.view", &view)?;
            let resized = wait(&service, &read, revision)?;
            assert_eq!(resized["width"], width);
            assert_eq!(resized["height"], height);
            assert_eq!(resized["camera"]["transform"], moved["camera"]["transform"]);
        }
        view["revision"] = json!(5);
        view["camera"] = json!({"yaw":0,"pitch":0,"panX":0,"panY":0,"zoom":0});
        service.preview("validation.preview.view", &view)?;
        let reset = wait(&service, &read, 5)?;
        assert_eq!(reset["camera"], first["camera"]);
        // Blender PNG metadata includes Date and RenderTime; compare decoded pixels.
        {
            use base64::{engine::general_purpose::STANDARD, Engine};
            let pixels = |frame: &Value| -> Result<_> {
                Ok(image::load_from_memory(
                    &STANDARD.decode(
                        frame["dataUrl"]
                            .as_str()
                            .unwrap()
                            .strip_prefix("data:image/png;base64,")
                            .unwrap(),
                    )?,
                )?
                .to_rgba8())
            };
            assert_eq!(pixels(&reset)?, pixels(&first)?);
        }
        view["revision"] = json!(6);
        view["frozen"] = json!(true);
        service.preview("validation.preview.view", &view)?;
        let frozen = wait(&service, &read, 6)?;
        assert_eq!(frozen["frozen"], true);
        assert_eq!(frozen["picking"], first["picking"]);
        assert_eq!(frozen["sha256"], reset["sha256"]);
        std::thread::sleep(Duration::from_secs(2));
        assert_eq!(
            service.preview("validation.preview.read", &read)?["frame"],
            frozen
        );
        let mut selection = json!({"kind":"image-regions","sequence":frozen["sequence"],"sha256":frozen["sha256"],
            "regions":[{"x":0.2,"y":0.2,"width":0.5,"height":0.5,"prompt":"Preserve the green cube"}],
            "prompt":"Historical Blender image only","coordinateSpace":"normalized-image","hitCapability":"unavailable"});
        if mode == "picking" {
            selection = picking::exercise(&service, &read, &frozen)?;
        }
        let frozen = service.preview("validation.preview.read", &read)?["frame"].clone();
        let capture = json!({"projectId":target.project_id,"runId":receipt["runId"],"sessionId":opened["sessionId"],
            "revision":6,"requestId":"archive","selection":selection});
        let archived = service.preview("validation.preview.capture", &capture)?;
        assert_eq!(archived["frame"], frozen);
        assert_eq!(archived["selection"], selection);
        assert_eq!(archived["snapshotId"], opened["snapshotId"]);
        assert_eq!(
            service.preview("validation.preview.capture", &capture)?,
            archived
        );
        if let Ok(output) = std::env::var("BEAVER_PREVIEW_PROOF") {
            use base64::{engine::general_purpose::STANDARD, Engine};
            fs::create_dir_all(&output)?;
            for (name, frame) in [("initial", &first), ("moved", &moved), ("frozen", &frozen)] {
                fs::write(
                    Path::new(&output).join(format!("blender-live-{name}.png")),
                    STANDARD.decode(
                        frame["dataUrl"]
                            .as_str()
                            .unwrap()
                            .strip_prefix("data:image/png;base64,")
                            .unwrap(),
                    )?,
                )?;
            }
            fs::write(
                Path::new(&output).join("blender-live-archive.json"),
                serde_json::to_vec_pretty(&archived)?,
            )?;
        }
        service.preview("validation.preview.close", &read)?;
        let start = Instant::now();
        while service.preview("validation.preview.read", &read)?["status"] != "closed" {
            ensure!(start.elapsed() < Duration::from_secs(10), "Close timeout");
            std::thread::sleep(Duration::from_millis(100));
        }

        if array_case {
            use base64::{engine::general_purpose::STANDARD, Engine};
            let observe = |frame: &Value| -> Result<(Value, [u8; 32])> {
                let bytes = STANDARD.decode(
                    frame["dataUrl"]
                        .as_str()
                        .and_then(|url| url.strip_prefix("data:image/png;base64,"))
                        .context("Expected Blender PNG data URL")?,
                )?;
                let pixels = image::load_from_memory(&bytes)?.to_rgba8();
                Ok((
                    frame["camera"].clone(),
                    Sha256::digest(pixels.as_raw()).into(),
                ))
            };
            // The archive above validates exact snapshot/frame identities. Separate
            // renderer processes only differ in incidental PNG text timestamps.
            return Ok(Some([
                observe(&first)?,
                observe(&moved)?,
                observe(&frozen)?,
            ]));
        }
        let reopened = service.preview("validation.preview.open", &other)?;
        let second = json!({"projectId":target.project_id,"sessionId":reopened["sessionId"]});
        wait(&service, &second, 0)?;
        let lease_started = Instant::now();
        let ready = service.preview("validation.preview.read", &second)?;
        assert_eq!(ready["status"], "ready");
        let mut idle_probe = second.clone();
        idle_probe["revision"] = json!(0);
        idle_probe["camera"] = json!({"yaw":0.0,"pitch":0.0,"panX":0.0,"panY":0.0,"zoom":0.0});
        idle_probe["width"] = ready["frame"]["width"].clone();
        idle_probe["height"] = ready["frame"]["height"].clone();
        idle_probe["frozen"] = json!(false);
        loop {
            // An identical view leaves the lease untouched. Reading before
            // cancellation would renew it and change what this test measures.
            match service.preview("validation.preview.view", &idle_probe) {
                Ok(result) => assert_eq!(result["revision"], 0),
                Err(error) if error.to_string() == "PREVIEW_SESSION_CLOSED" => break,
                Err(error) => return Err(error),
            }
            ensure!(
                lease_started.elapsed() < Duration::from_secs(30),
                "Idle preview lease never expired"
            );
            std::thread::sleep(Duration::from_millis(200));
        }
        assert!(
            lease_started.elapsed() >= Duration::from_secs(15),
            "Preview stopped before the idle lease elapsed"
        );
        let settling = Instant::now();
        loop {
            let result = service.preview("validation.preview.read", &second)?;
            if result["status"] == "closed" {
                assert!(result["error"].is_null(), "{result}");
                break;
            }
            ensure!(
                settling.elapsed() < Duration::from_secs(12),
                "Idle preview process did not close cleanly"
            );
            std::thread::sleep(Duration::from_millis(125));
        }
        service.shutdown()?;
        let reader = Service::start(
            f.runtime.store(),
            f.runtime.files(),
            Arc::new(|_| anyhow::bail!("Archive must not launch an engine")),
            Arc::new(|| {}),
        )?;
        let saved = reader.preview(
            "validation.preview.saved",
            &json!({"projectId":target.project_id,"runId":receipt["runId"]}),
        )?;
        assert_eq!(saved["frames"], json!([archived]));
        reader.shutdown()?;
        Ok(None)
    })();
    service.shutdown()?;
    result
}
