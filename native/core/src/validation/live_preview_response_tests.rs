use super::*;

fn session() -> Session {
    Session {
        id: "session".into(),
        project: "project".into(),
        run: "run".into(),
        snapshot: "snapshot".into(),
        request: "request".into(),
        stop: Arc::new(AtomicBool::new(false)),
        view: Arc::new(Mutex::new(View {
            touched: Instant::now(),
            status: "ready".into(),
            error: None,
            frame: json!({
                "sessionId":"session", "sequence":4, "revision":2, "sha256":"a".repeat(64),
                "dataUrl":"data:image/png;base64,dGVzdA==", "width":960, "height":540,
                "frozen":true, "camera":{"exact":"frozen-camera"},
                "picks":[{"requestId":"later-pick"}],
            }),
            revision: 2,
            frozen: true,
            camera: Camera::default(),
            width: 960,
            height: 540,
            pick_request: Value::Null,
        })),
        worker: None,
        close_error: None,
        close_confirmed: false,
    }
}

fn cursor(sequence: u64, revision: u64, sha256: String) -> KnownFrame {
    KnownFrame {
        sequence,
        revision,
        sha256,
    }
}

#[test]
fn exact_known_image_omits_only_png_and_still_renews_viewer_lease() -> Result<()> {
    let session = session();
    let prior = Instant::now() - std::time::Duration::from_secs(16);
    session.view.lock().unwrap().touched = prior;
    let full = response(&session, false, None)?;
    let mut compact = response(&session, true, Some(&cursor(4, 2, "a".repeat(64))))?;
    assert!(session.view.lock().unwrap().touched > prior);
    assert_eq!(compact["frame"]["picks"][0]["requestId"], "later-pick");
    assert_eq!(compact["frame"]["camera"]["exact"], "frozen-camera");
    assert_eq!(
        compact
            .as_object_mut()
            .unwrap()
            .remove("frameImageUnchanged"),
        Some(json!(true))
    );
    assert!(compact["frame"].get("dataUrl").is_none());
    compact["frame"]["dataUrl"] = full["frame"]["dataUrl"].clone();
    assert_eq!(compact, full);
    Ok(())
}

#[test]
fn changed_or_terminal_preview_reads_keep_complete_legacy_response() -> Result<()> {
    let session = session();
    for wrong in [
        cursor(3, 2, "a".repeat(64)),
        cursor(4, 1, "a".repeat(64)),
        cursor(4, 2, "b".repeat(64)),
    ] {
        assert_eq!(
            response(&session, false, Some(&wrong))?,
            response(&session, false, None)?
        );
    }
    let exact = cursor(4, 2, "a".repeat(64));
    session.stop.store(true, Ordering::SeqCst);
    assert_eq!(
        response(&session, false, Some(&exact))?,
        response(&session, false, None)?
    );
    session.stop.store(false, Ordering::SeqCst);
    {
        let mut view = session.view.lock().unwrap();
        view.status = "closed".into();
        view.error = Some("worker finished".into());
    }
    let closed = response(&session, false, Some(&exact))?;
    assert_eq!(closed, response(&session, false, None)?);
    assert_eq!(closed["error"], "worker finished");
    {
        let mut view = session.view.lock().unwrap();
        view.status = "starting".into();
        view.error = None;
        view.frame = Value::Null;
    }
    let starting = response(&session, false, Some(&exact))?;
    assert_eq!(starting, response(&session, false, None)?);
    assert!(starting["frame"].is_null());
    Ok(())
}

#[test]
fn known_preview_cursor_is_an_exact_optional_request() -> Result<()> {
    assert!(KnownFrame::from_input(&json!({}))?.is_none());
    let valid = json!({"sequence":1,"revision":0,"sha256":"0".repeat(64)});
    assert!(KnownFrame::from_input(&json!({"knownFrame":valid}))?.is_some());
    for malformed in [
        Value::Null,
        json!({}),
        json!({"sequence":0,"revision":0,"sha256":"0".repeat(64)}),
        json!({"sequence":1,"revision":-1,"sha256":"0".repeat(64)}),
        json!({"sequence":1,"revision":0,"sha256":"A".repeat(64)}),
        json!({"sequence":1,"revision":0,"sha256":"0".repeat(64),"scope":"wrong"}),
    ] {
        assert!(format!(
            "{:#}",
            KnownFrame::from_input(&json!({"knownFrame":malformed}))
                .err()
                .unwrap()
        )
        .contains("PREVIEW_FRAME_CURSOR_INVALID"));
    }
    Ok(())
}
