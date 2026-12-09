use super::fixture::{frame, stage, Fixture};
use anyhow::Result;
use base64::Engine;
use beaver_core::{
    asset_agent,
    asset_feedback::Submission,
    asset_preview::Client,
    asset_reference,
    asset_task::{self, Annotation, Pick},
};
use image::{ImageEncoder, Rgba, RgbaImage};
use serde_json::{json, Value};
use std::{
    fs,
    io::{Read, Write},
    net::TcpListener,
    sync::{Arc, Mutex},
    thread,
};

fn context(fixture: Fixture, port: u16) -> Result<(asset_agent::Context, tempfile::TempDir)> {
    let checkpoints = fixture.root.join("checkpoints");
    fs::create_dir_all(&checkpoints)?;
    let client = Client::new(
        port,
        "fixture-token".into(),
        fixture.id,
        "project".into(),
        "session".into(),
        checkpoints,
    )?;
    Ok((
        asset_agent::Context {
            store: Arc::new(Mutex::new(fixture.store)),
            files: Arc::new(fixture.files),
            client,
        },
        fixture._temp,
    ))
}

fn params(arguments: Value) -> Value {
    json!({"threadId":"thread","turnId":"turn","arguments":arguments})
}

#[tokio::test]
async fn poll_carries_actual_png_and_acknowledgement_waits_for_transport_delivery() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let input = fixture.input("image", "now")?;
    fixture.submit(input)?;
    let (context, _temp) = context(fixture, 0)?;
    let reply = context.call(&params(json!({"operation":"poll"}))).await?;
    assert_eq!(reply.delivered.as_deref(), Some("image"));
    let data = reply.value["contentItems"][1]["imageUrl"]
        .as_str()
        .unwrap()
        .strip_prefix("data:image/png;base64,")
        .unwrap();
    let bytes = base64::engine::general_purpose::STANDARD.decode(data)?;
    assert_eq!(image::load_from_memory(&bytes)?.width(), 64);
    let acknowledge = params(
        json!({"operation":"acknowledge","feedbackId":"image","frameId":"frame",
        "imageObservation":"White fixture image","impact":"No geometry in the fixture","affectedStages":[]}),
    );
    assert!(context.call(&acknowledge).await.is_err());
    context.delivered("image")?;
    context.call(&acknowledge).await?;
    let db = context.store.lock().unwrap();
    let state = asset_task::get(&db, &context.client.task_id)?;
    assert_eq!(state.feedback[0].status, "acknowledged");
    assert_eq!(state.feedback[0].history[1]["transport"], "inputImage");
    Ok(())
}

#[tokio::test]
async fn poll_shows_markers_on_gold_without_changing_frozen_input() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let frame = frame();
    let gold = Rgba([255, 195, 50, 255]);
    let black = Rgba([0, 0, 0, 255]);
    let white = Rgba([255, 255, 255, 255]);
    let outline = Rgba([20, 17, 12, 255]);
    let raw = RgbaImage::from_fn(frame.width, frame.height, |x, y| match (x < 32, y < 24) {
        (true, true) => gold,
        (_, true) => black,
        _ => white,
    });
    let mut source = Vec::new();
    image::codecs::png::PngEncoder::new(&mut source).write_image(
        raw.as_raw(),
        frame.width,
        frame.height,
        image::ExtendedColorType::Rgba8,
    )?;
    let reference = asset_reference::capture(
        &fixture.store,
        &fixture.files,
        &fixture.id,
        frame.clone(),
        &source,
    )?;
    assert_eq!(
        asset_reference::annotated(&fixture.files, &reference, &[])?,
        source
    );
    let pick = Pick {
        frame_id: frame.id.clone(),
        object_id: "mesh".into(),
        object_name: "Mesh".into(),
        instance_id: "instance".into(),
        local: [0.0; 3],
        world: [0.0; 3],
        normal: [0.0, 0.0, 1.0],
        face: 0,
        vertices: 3,
        polygons: 1,
        point: [1.0, 1.0],
    };
    asset_reference::set_pick(&fixture.store, &fixture.id, &reference.id, pick.clone())?;
    let annotations = vec![
        Annotation {
            kind: "box".into(),
            points: vec![[0.125, 0.125], [0.38, 0.39]],
        },
        Annotation {
            kind: "arrow".into(),
            points: vec![[0.60, 0.20], [0.90, 0.20]],
        },
        Annotation {
            kind: "brush".into(),
            points: vec![[0.10, 0.65], [0.20, 0.65], [0.30, 0.75]],
        },
    ];
    fixture.submit(Submission {
        id: fixture.id.clone(),
        feedback_id: "marked".into(),
        timing: "now".into(),
        text: "Adjust the object inside the marked gold panel.".into(),
        reference_id: reference.id.clone(),
        annotations: annotations.clone(),
    })?;
    let (context, _temp) = context(fixture, 0)?;
    let reply = context.call(&params(json!({"operation":"poll"}))).await?;
    assert_eq!(reply.delivered.as_deref(), Some("marked"));
    let items = &reply.value["contentItems"];
    let metadata: Value = serde_json::from_str(items[0]["text"].as_str().unwrap())?;
    let feedback = &metadata["feedback"];
    assert_eq!(feedback["reference"]["sha256"], reference.sha256);
    assert_eq!(feedback["reference"]["frame"], serde_json::to_value(frame)?);
    assert_eq!(feedback["reference"]["pick"], serde_json::to_value(pick)?);
    assert_eq!(feedback["annotations"], serde_json::to_value(annotations)?);
    let png = items[1]["imageUrl"]
        .as_str()
        .unwrap()
        .strip_prefix("data:image/png;base64,")
        .unwrap();
    let rendered =
        image::load_from_memory(&base64::engine::general_purpose::STANDARD.decode(png)?)?
            .to_rgba8();
    assert_eq!(rendered.dimensions(), raw.dimensions());
    for (point, expected) in [
        ((7, 10), gold),
        ((5, 10), outline),
        ((4, 10), gold),
        ((56, 9), gold), // existing arrow tip and both heads
        ((42, 3), gold),
        ((42, 15), gold),
        ((58, 9), outline),
        ((59, 9), black),
        ((10, 30), gold),
        ((10, 28), outline),
        ((10, 27), white),
        ((63, 47), gold), // pick clipped at the lower-right corner
        ((61, 42), outline),
        ((60, 42), white),
        ((0, 42), white),
    ] {
        assert_eq!(*rendered.get_pixel(point.0, point.1), expected, "{point:?}");
    }
    assert_eq!(asset_reference::read(&context.files, &reference)?, source);
    Ok(())
}

#[tokio::test]
async fn stages_validate_before_io_and_commit_only_after_a_real_checkpoint() -> Result<()> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    let (context, _temp) = context(Fixture::new()?, listener.local_addr()?.port())?;
    let before = params(json!({"operation":"stages","revision":0,"stages":[]}));
    assert!(context.call(&before).await.is_err());
    let server = checkpoint_server(listener, context.clone(), false);
    context
        .call(&params(
            json!({"operation":"stages","revision":0,"stages":[stage("body","running",&[])]}),
        ))
        .await?;
    server.join().unwrap()?;
    let db = context.store.lock().unwrap();
    let state = asset_task::get(&db, &context.client.task_id)?;
    assert_eq!(state.revision, 1);
    assert_eq!(state.stages[0].id, "body");
    assert!(state
        .checkpoint
        .as_deref()
        .is_some_and(|p| std::path::Path::new(p).is_file()));
    Ok(())
}

#[tokio::test]
async fn a_turn_change_during_checkpoint_cannot_commit_stale_stages() -> Result<()> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    let (context, _temp) = context(Fixture::new()?, listener.local_addr()?.port())?;
    let server = checkpoint_server(listener, context.clone(), true);
    let result = context
        .call(&params(
            json!({"operation":"stages","revision":0,"stages":[stage("body","running",&[])]}),
        ))
        .await;
    server.join().unwrap()?;
    assert!(result
        .err()
        .unwrap()
        .to_string()
        .contains("Stale asset tool invocation"));
    let db = context.store.lock().unwrap();
    let state = asset_task::get(&db, &context.client.task_id)?;
    assert_eq!(state.revision, 0);
    assert!(state.stages.is_empty());
    Ok(())
}

#[tokio::test]
async fn missing_identity_and_other_tasks_cannot_read_the_asset_tool() -> Result<()> {
    let (context, _temp) = context(Fixture::new()?, 0)?;
    for invalid in [
        json!({"arguments":{"operation":"state"}}),
        json!({"threadId":"other","turnId":"turn","arguments":{"operation":"state"}}),
        json!({"threadId":"thread","turnId":"old","arguments":{"operation":"state"}}),
    ] {
        assert!(context.call(&invalid).await.is_err());
    }
    let mut old_session = context.clone();
    old_session.client.session_id = "old-session".into();
    assert!(old_session
        .call(&params(json!({"operation":"state"})))
        .await
        .is_err());
    Ok(())
}

pub(super) fn checkpoint_server(
    listener: TcpListener,
    context: asset_agent::Context,
    change_turn: bool,
) -> thread::JoinHandle<Result<()>> {
    thread::spawn(move || {
        let (mut stream, _) = listener.accept()?;
        stream.set_read_timeout(Some(std::time::Duration::from_secs(5)))?;
        let mut headers = Vec::new();
        while !headers.ends_with(b"\r\n\r\n") {
            let mut byte = [0];
            stream.read_exact(&mut byte)?;
            headers.push(byte[0]);
            anyhow::ensure!(headers.len() < 16384);
        }
        let headers = String::from_utf8(headers)?.to_ascii_lowercase();
        anyhow::ensure!(headers.starts_with("post /checkpoint "));
        anyhow::ensure!(headers.contains("authorization: bearer fixture-token"));
        anyhow::ensure!(headers.contains(&format!("x-beaver-task: {}", context.client.task_id)));
        anyhow::ensure!(headers.contains("x-beaver-project: project"));
        anyhow::ensure!(headers.contains("x-beaver-session: session"));
        let size: usize = headers
            .lines()
            .find_map(|line| line.strip_prefix("content-length: "))
            .unwrap()
            .parse()?;
        let mut body = vec![0; size];
        stream.read_exact(&mut body)?;
        let path = context.client.checkpoints.join("checkpoint.blend");
        fs::write(&path, "BLENDER fixture scene")?;
        if change_turn {
            let db = context.store.lock().unwrap();
            let mut task: Value = db.get("task", &context.client.task_id)?.unwrap();
            task["turnId"] = json!("new-turn");
            db.put("task", &context.client.task_id, &task)?;
        }
        let response = json!({"path":path}).to_string();
        write!(stream,"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",response.len(),response)?;
        Ok(())
    })
}
