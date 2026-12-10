use super::live_preview::View;
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::Path,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread,
    time::Duration,
};

#[derive(Clone, Copy, PartialEq, Eq)]
struct FrameRequest {
    width: u32,
    height: u32,
    revision: u64,
    frozen: bool,
}

impl From<&View> for FrameRequest {
    fn from(view: &View) -> Self {
        Self {
            width: view.width,
            height: view.height,
            revision: view.revision,
            frozen: view.frozen,
        }
    }
}

fn observe_frame<'a>(
    view: &'a Mutex<View>,
    state: std::sync::MutexGuard<'a, View>,
    sequence: &mut u64,
    read: impl FnOnce(FrameRequest) -> Result<Value>,
) -> Result<std::sync::MutexGuard<'a, View>> {
    let request = FrameRequest::from(&*state);
    let (mut state, result) = if request.frozen {
        // A frozen view and its pick receipts keep their original lock boundary.
        (state, read(request))
    } else {
        drop(state);
        let result = read(request);
        let state = view
            .lock()
            .map_err(|_| anyhow::anyhow!("Preview view unavailable"))?;
        (state, result)
    };
    if let Ok(frame) = result {
        if let Some(error) = frame["error"].as_str() {
            anyhow::bail!("{error}");
        }
        // A newer camera, size or freeze command can arrive during PNG decoding.
        // Only a frame already verified for the still-current view can advance.
        if request == FrameRequest::from(&*state) {
            ensure!(frame["frozen"] == state.frozen, "PREVIEW_FREEZE_MISMATCH");
            *sequence = frame["sequence"]
                .as_u64()
                .context("PREVIEW_FRAME_SEQUENCE")?;
            state.frame = frame;
            state.status = "ready".into();
        }
    }
    Ok(state)
}

pub(super) fn execute(
    output: &Path,
    session: &str,
    stop: &AtomicBool,
    view: &Arc<Mutex<View>>,
    exact_pick_project: Option<&str>,
    launch: impl FnOnce() -> Result<()> + Send,
) -> Result<()> {
    thread::scope(|scope| {
        let process = scope.spawn(launch);
        let mut command = Value::Null;
        let mut sequence = 0;
        let mut failure = None;
        while !process.is_finished() {
            let update = (|| -> Result<()> {
                let state = view
                    .lock()
                    .map_err(|_| anyhow::anyhow!("Preview view unavailable"))?;
                if state.touched.elapsed() > Duration::from_secs(15) {
                    stop.store(true, Ordering::SeqCst);
                }
                let pick = super::live_preview_pick::wire_request(
                    &state.pick_request,
                    exact_pick_project,
                )?;
                let mut next = json!({"revision":state.revision,"camera":state.camera,
                    "pick":pick,
                    "frozen":state.frozen,
                    "width":state.width,"height":state.height,
                    "active":state.touched.elapsed() < Duration::from_secs(2)});
                if exact_pick_project.is_some()
                    && next["active"] == true
                    && !stop.load(Ordering::SeqCst)
                {
                    if let Some(accepted) = verified_540p_sequence(&state, session, sequence) {
                        next["acceptedSequence"] = json!(accepted);
                    }
                }
                if next != command {
                    let temporary = output.join("command.tmp");
                    fs::write(&temporary, serde_json::to_vec(&next)?)?;
                    fs::rename(temporary, output.join("command.json"))?;
                    command = next;
                }
                let previous = sequence;
                let mut state = observe_frame(view, state, &mut sequence, |expected| {
                    read_frame(
                        output,
                        session,
                        previous,
                        expected.width,
                        expected.height,
                        expected.revision,
                    )
                })?;
                super::live_preview_pick::receive(&output, &mut state, exact_pick_project)?;
                Ok(())
            })();
            if let Err(error) = update {
                if let Ok(mut state) = view.lock() {
                    state.error = Some(error.to_string());
                }
                failure = Some(error);
                stop.store(true, Ordering::SeqCst);
            }
            thread::sleep(Duration::from_millis(125));
        }
        reconcile_worker_exit(process.join(), failure)
    })
}

pub(super) fn verified_540p_sequence(view: &View, session: &str, observed: u64) -> Option<u64> {
    // The sequence advances only after the monitor has verified, decoded and
    // hashed a frame for this view. A write alone is never an acknowledgment.
    (observed > 0
        && view.status == "ready"
        && !view.frozen
        && (view.width, view.height) == (960, 540)
        && view.frame["sessionId"] == session
        && view.frame["revision"] == view.revision
        && view.frame["width"] == view.width
        && view.frame["height"] == view.height
        && view.frame["frozen"] == false
        && view.frame["sequence"] == observed
        && view.frame["sha256"]
            .as_str()
            .is_some_and(|sha| sha.len() == 64))
    .then_some(observed)
}

fn reconcile_worker_exit(
    worker: std::thread::Result<Result<()>>,
    monitor_error: Option<anyhow::Error>,
) -> Result<()> {
    let result = worker.map_err(|_| {
        crate::process::ProcessExitUnconfirmed::error(
            "Preview process worker failed before confirming process exit",
        )
    })?;
    // A later monitor error must not mask lost proof of process exit.
    if result.as_ref().is_err_and(crate::process::exit_unconfirmed) {
        return result;
    }
    monitor_error.map_or(result, Err)
}

#[cfg(test)]
mod exit_tests {
    use super::*;

    #[test]
    fn monitor_failure_cannot_hide_unconfirmed_wait_or_helper_panic() {
        let display_error = || Some(anyhow::anyhow!("monitor lost a frame"));
        let wait = crate::process::ProcessExitUnconfirmed::error("wait unverifiable");
        let error = reconcile_worker_exit(Ok(Err(wait)), display_error()).unwrap_err();
        assert!(crate::process::exit_unconfirmed(&error));
        let error = reconcile_worker_exit(Err(Box::new("panic")), display_error()).unwrap_err();
        assert!(crate::process::exit_unconfirmed(&error));
        let error = reconcile_worker_exit(Ok(Ok(())), display_error()).unwrap_err();
        assert!(!crate::process::exit_unconfirmed(&error));
        assert_eq!(error.to_string(), "monitor lost a frame");
    }
}

fn read_frame(
    output: &Path,
    session: &str,
    previous: u64,
    width: u32,
    height: u32,
    revision: u64,
) -> Result<Value> {
    let mut frame: Value = serde_json::from_slice(&fs::read(output.join("frame.json"))?)?;
    ensure!(
        frame["sessionId"] == session,
        "PREVIEW_FRAME_SESSION_MISMATCH"
    );
    if frame["error"].is_string() {
        return Ok(frame);
    }
    let sequence = frame["sequence"]
        .as_u64()
        .context("PREVIEW_FRAME_SEQUENCE")?;
    ensure!(
        sequence > previous
            && frame["width"] == width
            && frame["height"] == height
            && frame["revision"] == revision,
        "PREVIEW_STALE_FRAME"
    );
    let path = output.join(format!("frame-{sequence}.png"));
    ensure!(
        fs::metadata(&path)?.len() <= 16 * 1024 * 1024,
        "PREVIEW_FRAME_TOO_LARGE"
    );
    let bytes = fs::read(path)?;
    validate_frame_pixels(&bytes, (width, height))?;
    frame["sha256"] = json!(format!("{:x}", Sha256::digest(&bytes)));
    const PNG_PREFIX: &str = "data:image/png;base64,";
    let encoded_len = base64::encoded_len(bytes.len(), true)
        .expect("integer overflow when calculating buffer size");
    let mut data_url = String::with_capacity(PNG_PREFIX.len() + encoded_len);
    data_url.push_str(PNG_PREFIX);
    STANDARD.encode_string(bytes, &mut data_url);
    frame["dataUrl"] = Value::String(data_url);
    Ok(frame)
}

fn validate_frame_pixels(bytes: &[u8], size: (u32, u32)) -> Result<()> {
    if validate_preview_rows(bytes, size)? {
        return Ok(());
    }
    let image = image::load_from_memory(bytes)?;
    ensure!(
        (image.width(), image.height()) == size,
        "PREVIEW_FRAME_DIMENSIONS"
    );
    Ok(())
}

// Both worker encoders normally emit non-interlaced RGB/RGBA8. Verify the
// complete image data and checksum with the same codec as image::PngDecoder,
// but retain only one decoded row. Other formats use the previous decoder.
fn validate_preview_rows(bytes: &[u8], size: (u32, u32)) -> Result<bool> {
    let mut decoder = png::Decoder::new_with_limits(
        std::io::Cursor::new(bytes),
        png::Limits {
            bytes: 128 * 1024 * 1024,
        },
    );
    decoder.set_transformations(png::Transformations::EXPAND);
    decoder.set_ignore_text_chunk(false);
    let Ok(header) = decoder.read_header_info() else {
        return Ok(false);
    };
    if header.interlaced
        || header.bit_depth != png::BitDepth::Eight
        || !matches!(
            header.color_type,
            png::ColorType::Rgb | png::ColorType::Rgba
        )
        || (header.width, header.height) != size
    {
        return Ok(false);
    }
    let mut reader = decoder.read_info()?;
    if reader.info().animation_control.is_some() {
        return Ok(false);
    }
    let line_size = reader
        .output_line_size(size.0)
        .context("PREVIEW_FRAME_DIMENSIONS")?;
    let mut row = vec![0; line_size];
    let mut rows = 0;
    // The final None also flushes the remainder of IDAT and verifies its CRC.
    while reader.read_row(&mut row)?.is_some() {
        rows += 1;
    }
    ensure!(rows == size.1, "PREVIEW_FRAME_DIMENSIONS");
    Ok(true)
}

#[cfg(test)]
#[path = "live_preview_frame_wire_tests.rs"]
mod frame_wire_tests;

#[cfg(test)]
#[path = "live_preview_monitor_lock_tests.rs"]
mod lock_tests;
