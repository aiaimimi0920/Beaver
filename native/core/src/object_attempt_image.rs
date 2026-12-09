//! Deliver verified frozen PNG bytes as a model image, without copying base64 into text.
use crate::{
    frozen_media::{self, MediaType},
    object_attempt_file::{self, CheckedMember, Request},
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use base64::Engine;
use serde_json::{json, Value};

pub(super) fn archived(data_url: String) -> Result<Value> {
    let encoded = data_url
        .strip_prefix("data:image/png;base64,")
        .context("PREVIEW_FRAME_PNG_REQUIRED")?;
    let bytes = base64::engine::general_purpose::STANDARD.decode(encoded)?;
    if bytes.len() > crate::object_attempt_file::INLINE_LIMIT {
        return Ok(crate::asset_tool::text_result(
            json!({"content":{"kind":"tooLarge"}}),
        ));
    }
    // The archive resolver has verified the digest, bounded PNG decode and frame identity.
    drop(bytes);
    let mut value = json!({"success":true,"contentItems":[
        {"type":"inputText","text":"Inspect this frozen historical Godot frame and its numbered regions. Optional engine receipts describe historical static mesh rays or through-frustum box node sets, including occluded geometry and explicit truncation. Image-only regions assert no geometry. Re-locate against current content before editing; do not reuse historical topology."},
        {"type":"inputImage"}
    ]});
    value["contentItems"][1]["imageUrl"] = Value::String(data_url);
    Ok(value)
}

pub(super) fn read(
    runtime: &ProjectRuntime,
    request: &Request,
    required_size: Option<(u32, u32)>,
) -> Result<Value> {
    let member = object_attempt_file::read_checked_member(runtime, request)?;
    render_member(request, member, required_size)
}

fn render_member(
    request: &Request,
    member: CheckedMember,
    required_size: Option<(u32, u32)>,
) -> Result<Value> {
    // Use the same media classification as the public file API. The owned bytes
    // already passed checkpoint identity, the inline size bound and content hash.
    if let Some(bytes) = member.bytes.as_deref().filter(|bytes| {
        matches!(
            frozen_media::media_type(&request.path, bytes),
            Some(MediaType::Image("image/png"))
        )
    }) {
        return render_png(request, member.byte_count, bytes, required_size);
    }
    ensure!(required_size.is_none(), "OBJECT_REWORK_IMAGE_UNAVAILABLE");
    Ok(crate::asset_tool::text_result(serde_json::to_value(
        member.into_response(request),
    )?))
}

fn render_png(
    request: &Request,
    byte_count: u64,
    bytes: &[u8],
    required_size: Option<(u32, u32)>,
) -> Result<Value> {
    let mut reader =
        image::ImageReader::with_format(std::io::Cursor::new(bytes), image::ImageFormat::Png);
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(16384);
    limits.max_image_height = Some(16384);
    limits.max_alloc = Some(128 * 1024 * 1024);
    reader.limits(limits);
    let decoded = reader
        .decode()
        .context("OBJECT_ATTEMPT_IMAGE_DECODE_FAILED")?;
    let (width, height) = (decoded.width(), decoded.height());
    ensure!(
        u64::from(width) * u64::from(height) <= 16_777_216,
        "OBJECT_ATTEMPT_IMAGE_TOO_LARGE"
    );
    ensure!(
        required_size.is_none_or(|size| size == (width, height)),
        "OBJECT_REWORK_IMAGE_DIMENSIONS_MISMATCH"
    );
    // Verification needs the pixels; the model receives the original PNG.
    drop(decoded);
    const PREFIX: &str = "data:image/png;base64,";
    let capacity = base64::encoded_len(bytes.len(), true)
        .and_then(|size| size.checked_add(PREFIX.len()))
        .unwrap_or(PREFIX.len());
    let mut url = String::with_capacity(capacity);
    url.push_str(PREFIX);
    base64::engine::general_purpose::STANDARD.encode_string(bytes, &mut url);
    let label = if required_size.is_some() {
        "approved historical output"
    } else {
        "frozen input"
    };
    let text = json!({
        "request":request,"byteCount":byte_count,
        "content":{"kind":"image","mime":"image/png","width":width,"height":height},
        "instruction":format!("Inspect the attached {label} image. Feedback region numbers follow array order, with normalized top-left coordinates. Re-locate against current content before editing; image regions do not assert geometric hits.")
    }).to_string();
    let mut result =
        json!({"success":true,"contentItems":[{"type":"inputText"},{"type":"inputImage"}]});
    result["contentItems"][0]["text"] = Value::String(text);
    result["contentItems"][1]["imageUrl"] = Value::String(url);
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::object_attempt_file::Checkpoint;

    #[test]
    fn archived_image_moves_the_checked_url_and_keeps_the_inline_refusal() -> Result<()> {
        use image::ImageEncoder;

        const PREFIX: &str = "data:image/png;base64,";
        let encoder = base64::engine::general_purpose::STANDARD;
        let mut png = Vec::new();
        image::codecs::png::PngEncoder::new(&mut png).write_image(
            &[12, 34, 56, 255],
            1,
            1,
            image::ExtendedColorType::Rgba8,
        )?;
        let mut url = String::from(PREFIX);
        encoder.encode_string(&png, &mut url);
        let original_allocation = url.as_ptr();
        let original_wire = url.clone();
        let result = archived(url)?;
        let image = &result["contentItems"][1];
        assert_eq!(image["type"], "inputImage");
        assert_eq!(image["imageUrl"], original_wire);
        assert_eq!(
            image["imageUrl"].as_str().unwrap().as_ptr(),
            original_allocation
        );
        assert_eq!(
            archived("not a data URL".into()).unwrap_err().to_string(),
            "PREVIEW_FRAME_PNG_REQUIRED"
        );
        assert!(archived(format!("{PREFIX}!not-base64")).is_err());
        let big = encoder.encode(vec![0; object_attempt_file::INLINE_LIMIT + 1]);
        let refusal = archived(format!("{PREFIX}{big}"))?;
        assert_eq!(
            refusal,
            crate::asset_tool::text_result(json!({"content":{"kind":"tooLarge"}}))
        );
        Ok(())
    }

    #[test]
    fn frozen_png_delivery_rejects_invalid_png_and_keeps_size_refusal_textual() -> Result<()> {
        let request = Request {
            project_id: "p".into(),
            run_id: "r".into(),
            attempt_id: "a".into(),
            checkpoint: Checkpoint::Input,
            path: "image.PNG".into(),
            sha256: "a".repeat(64),
        };
        let member = |bytes| CheckedMember {
            byte_count: 9,
            bytes,
        };
        let invalid = member(Some(b"not a PNG".to_vec()));
        assert!(render_member(&request, invalid, None)
            .unwrap_err()
            .to_string()
            .contains("DECODE_FAILED"));
        let refusal = render_member(&request, member(None), None)?;
        assert!(refusal["contentItems"].as_array().unwrap().len() == 1);
        let metadata: Value =
            serde_json::from_str(refusal["contentItems"][0]["text"].as_str().unwrap())?;
        assert_eq!(metadata["content"]["kind"], "tooLarge");
        assert_eq!(
            render_member(&request, member(None), Some((2, 2)))
                .unwrap_err()
                .to_string(),
            "OBJECT_REWORK_IMAGE_UNAVAILABLE"
        );
        Ok(())
    }
}
