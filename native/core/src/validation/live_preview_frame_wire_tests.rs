//! Native monitor wire regression through real temporary PNG frames.
use super::read_frame;
use anyhow::Result;
use base64::{engine::general_purpose::STANDARD, Engine};
use image::{codecs::png::PngEncoder, ColorType, ImageEncoder};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

fn write_metadata(output: &Path, frame: &Value) -> Result<()> {
    fs::write(output.join("frame.json"), serde_json::to_vec(frame)?)?;
    Ok(())
}

fn metadata() -> Value {
    json!({
        "sessionId": "live-view", "sequence": 7, "width": 8, "height": 6,
        "revision": 2, "frozen": true, "camera": {"eye": [1, 2, 3]},
    })
}

fn png(width: u32, height: u32) -> Result<Vec<u8>> {
    let pixels: Vec<_> = (0..width * height * 4)
        .map(|index| index.wrapping_mul(49) as u8)
        .collect();
    let mut encoded = Vec::new();
    PngEncoder::new(&mut encoded).write_image(&pixels, width, height, ColorType::Rgba8.into())?;
    Ok(encoded)
}

#[test]
fn live_preview_wire_round_trips_exact_validated_png() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let output = temp.path();
    let mut expected = metadata();
    write_metadata(output, &expected)?;
    let payload = png(8, 6)?;
    fs::write(output.join("frame-7.png"), &payload)?;

    let received = read_frame(output, "live-view", 6, 8, 6, 2)?;
    let encoded = STANDARD.encode(&payload);
    expected["dataUrl"] = json!(format!("data:image/png;base64,{encoded}"));
    expected["sha256"] = json!(format!("{:x}", Sha256::digest(&payload)));
    assert_eq!(
        serde_json::to_vec(&received)?,
        serde_json::to_vec(&expected)?
    );
    assert_eq!(
        STANDARD.decode(
            received["dataUrl"]
                .as_str()
                .unwrap()
                .strip_prefix("data:image/png;base64,")
                .unwrap()
        )?,
        payload
    );
    Ok(())
}

#[test]
fn live_preview_wire_preserves_worker_error_and_validation_order() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let output = temp.path();
    let mut frame = metadata();
    frame["error"] = json!("capture worker stopped");
    write_metadata(output, &frame)?;
    // A worker receipt is returned before checking revision or touching a PNG.
    assert_eq!(read_frame(output, "live-view", 30, 8, 6, 99)?, frame);
    assert_eq!(
        read_frame(output, "other-view", 30, 8, 6, 99)
            .unwrap_err()
            .to_string(),
        "PREVIEW_FRAME_SESSION_MISMATCH"
    );
    frame.as_object_mut().unwrap().remove("error");
    write_metadata(output, &frame)?;
    assert_eq!(
        read_frame(output, "live-view", 7, 8, 6, 2)
            .unwrap_err()
            .to_string(),
        "PREVIEW_STALE_FRAME"
    );

    let file = output.join("frame-7.png");
    fs::write(&file, png(7, 6)?)?;
    assert_eq!(
        read_frame(output, "live-view", 6, 8, 6, 2)
            .unwrap_err()
            .to_string(),
        "PREVIEW_FRAME_DIMENSIONS"
    );
    fs::write(&file, b"truncated synthetic PNG")?;
    assert!(read_frame(output, "live-view", 6, 8, 6, 2).is_err());
    fs::File::create(&file)?.set_len(16 * 1024 * 1024 + 1)?;
    assert_eq!(
        read_frame(output, "live-view", 6, 8, 6, 2)
            .unwrap_err()
            .to_string(),
        "PREVIEW_FRAME_TOO_LARGE"
    );
    Ok(())
}
