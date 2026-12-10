use super::*;
use crate::validation::live_preview::Camera;
use std::time::Instant;

fn view(frozen: bool) -> Mutex<View> {
    Mutex::new(View {
        touched: Instant::now(),
        revision: 1,
        frozen,
        camera: Camera::default(),
        width: 16,
        height: 8,
        status: "starting".into(),
        error: None,
        frame: Value::Null,
        pick_request: Value::Null,
    })
}

fn ready_png(output: &Path, frozen: bool) -> Result<String> {
    let path = output.join("frame-1.png");
    image::RgbImage::from_pixel(16, 8, image::Rgb([20, 40, 60])).save(&path)?;
    fs::write(
        output.join("frame.json"),
        serde_json::to_vec(&json!({
            "sessionId":"fixture","sequence":1,"revision":1,
            "width":16,"height":8,"frozen":frozen
        }))?,
    )?;
    Ok(format!("{:x}", Sha256::digest(fs::read(path)?)))
}

#[test]
fn live_read_releases_view_lock_and_discards_a_superseded_verified_frame() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let expected_hash = ready_png(dir.path(), false)?;
    let fresh = view(false);
    let mut sequence = 0;
    let state = observe_frame(&fresh, fresh.lock().unwrap(), &mut sequence, |request| {
        assert!(fresh.try_lock().is_ok());
        read_frame(
            dir.path(),
            "fixture",
            0,
            request.width,
            request.height,
            request.revision,
        )
    })?;
    assert_eq!(sequence, 1);
    assert_eq!(state.frame["sha256"], expected_hash);
    assert_eq!(state.status, "ready");
    drop(state);

    let replacing = view(false);
    let mut sequence = 0;
    let state = observe_frame(
        &replacing,
        replacing.lock().unwrap(),
        &mut sequence,
        |request| {
            let observed = read_frame(
                dir.path(),
                "fixture",
                0,
                request.width,
                request.height,
                request.revision,
            )?;
            let mut newer = replacing.try_lock().unwrap();
            newer.revision += 1;
            newer.width = 960;
            newer.height = 540;
            newer.frozen = true;
            Ok(observed)
        },
    )?;
    assert_eq!(state.revision, 2);
    assert!(state.frozen);
    assert!(state.frame.is_null());
    assert_eq!(state.status, "starting");
    assert_eq!(sequence, 0);
    Ok(())
}

#[test]
fn frozen_read_retains_its_lock_and_live_errors_keep_original_behavior() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let expected_hash = ready_png(dir.path(), true)?;
    let frozen = view(true);
    let mut sequence = 0;
    let state = observe_frame(&frozen, frozen.lock().unwrap(), &mut sequence, |request| {
        assert!(matches!(
            frozen.try_lock(),
            Err(std::sync::TryLockError::WouldBlock)
        ));
        read_frame(
            dir.path(),
            "fixture",
            0,
            request.width,
            request.height,
            request.revision,
        )
    })?;
    assert_eq!(state.frame["sha256"], expected_hash);
    assert_eq!(sequence, 1);
    drop(state);

    let live = view(false);
    let state = observe_frame(&live, live.lock().unwrap(), &mut sequence, |_| {
        anyhow::bail!("unusable frame in progress")
    })?;
    assert_eq!(sequence, 1);
    assert!(state.frame.is_null());
    drop(state);

    let error = observe_frame(&live, live.lock().unwrap(), &mut sequence, |_| {
        Ok(json!({"frozen":true,"sequence":2}))
    })
    .err()
    .expect("freeze mismatches remain errors");
    assert_eq!(error.to_string(), "PREVIEW_FREEZE_MISMATCH");

    let error = observe_frame(&live, live.lock().unwrap(), &mut sequence, |_| {
        live.try_lock().unwrap().revision += 1;
        Ok(json!({"error":"same-session terminal failure"}))
    })
    .err()
    .expect("terminal worker errors remain observable");
    assert_eq!(error.to_string(), "same-session terminal failure");
    assert_eq!(sequence, 1);
    Ok(())
}
