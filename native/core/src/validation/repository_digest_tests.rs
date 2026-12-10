use super::*;
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::ser::{Error, SerializeMap};
use std::io::Cursor;

fn legacy(value: &impl Serialize) -> Result<String> {
    Ok(format!("{:x}", Sha256::digest(serde_json::to_vec(value)?)))
}

#[test]
fn streaming_digest_preserves_legacy_validation_id_bytes() -> Result<()> {
    let request = json!([
        "validation.preview.capture",
        {"requestId":"fixture","projectId":"世界","caption":"CR\r\n\t, quote \" and \\"}
    ]);
    let snapshot = Snapshot::from([
        ("scenes/世界.tscn".into(), "2".repeat(64)),
        ("assets/normal-map.webp".into(), "5".repeat(64)),
        ("Project.godot".into(), "3".repeat(64)),
    ]);
    let mut png = Cursor::new(Vec::new());
    image::RgbImage::from_fn(16, 8, |x, y| {
        image::Rgb([(x * 13) as u8, (y * 21) as u8, 23])
    })
    .write_to(&mut png, image::ImageFormat::Png)?;
    let mut frame = json!({
        "source":{"runId":"preview","target":{"path":"scenes/世界.tscn","projectId":"世界"}},
        "frame":{"width":16,"height":8,"dataUrl":format!("data:image/png;base64,{}",STANDARD.encode(png.into_inner()))},
        "unknown":[{"z":["caption\n",false,-0.25],"a":null}]
    });
    assert_eq!(digest(&request)?, legacy(&request)?);
    assert_eq!(digest(&snapshot)?, legacy(&snapshot)?);
    let original = digest(&frame)?;
    assert_eq!(original, legacy(&frame)?);
    frame["frame"]["width"] = json!(15);
    assert_eq!(digest(&frame)?, legacy(&frame)?);
    assert_ne!(digest(&frame)?, original);
    Ok(())
}

struct FailsAfterFirstField;

impl Serialize for FailsAfterFirstField {
    fn serialize<S: serde::Serializer>(
        &self,
        serializer: S,
    ) -> std::result::Result<S::Ok, S::Error> {
        let mut map = serializer.serialize_map(None)?;
        map.serialize_entry("first", &true)?;
        Err(S::Error::custom(
            "validation digest fixture failed after first field",
        ))
    }
}

#[test]
fn streaming_digest_does_not_return_hash_for_partial_failed_json() {
    let expected = legacy(&FailsAfterFirstField).unwrap_err();
    let actual = digest(&FailsAfterFirstField).unwrap_err();
    assert!(actual.is::<serde_json::Error>());
    assert_eq!(format!("{actual:#}"), format!("{expected:#}"));
}
