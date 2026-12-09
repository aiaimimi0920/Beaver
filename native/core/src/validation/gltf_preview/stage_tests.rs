use super::*;
use image::Rgb;

fn rejected(raw: &Path, image: &Path, size: (u32, u32), expected: &str) {
    let result = write(raw, image, size);
    let error = result.err().expect("invalid capture was accepted");
    assert!(format!("{error:#}").contains(expected), "{error:#}");
    assert!(!image.exists());
}

#[test]
fn gltf_static_preview_stage_rejects_missing_wrong_size_invisible_and_opaque_clear() -> Result<()> {
    let directory = tempfile::tempdir()?;
    let raw = directory.path().join(RAW_FRAME);
    let image = directory.path().join("preview.png");
    let size = (4, 3);
    let bytes = byte_count(size)?;
    rejected(&raw, &image, size, "FRAME_MISSING");
    for invalid in [bytes - 1, bytes + 1] {
        fs::write(&raw, vec![0; invalid])?;
        rejected(&raw, &image, size, "FRAME_SIZE_MISMATCH");
    }
    fs::write(&raw, vec![0; bytes])?;
    rejected(&raw, &image, size, "EMPTY_FRAME");
    // Some render backends can return an opaque clear color; its RGB is not proof.
    fs::write(&raw, [30, 35, 43, 255].repeat(bytes / 4))?;
    rejected(&raw, &image, size, "ALPHA_UNAVAILABLE");
    rejected(&raw, &image, (1921, 1080), "FRAME_SIZE_LIMIT");
    assert_eq!(byte_count((1920, 1080))?, 8_294_400);
    Ok(())
}

#[test]
fn gltf_static_preview_stage_preserves_authored_rgb_and_premultiplied_translucency() -> Result<()> {
    let directory = tempfile::tempdir()?;
    let raw = directory.path().join(RAW_FRAME);
    let image = directory.path().join("preview.png");
    let size = (4, 3);
    let mut bytes = vec![0; byte_count(size)?];
    // The dark opaque pixel matches the old stage; never use color as coverage.
    bytes[20..24].copy_from_slice(&[30, 35, 43, 255]);
    bytes[24..28].copy_from_slice(&[21, 24, 31, 191]);
    fs::write(&raw, &bytes)?;
    let receipt = write(&raw, &image, size)?;
    assert_eq!(receipt.backdrop, "light-neutral-v1");
    assert_eq!(
        receipt.sha256,
        format!("{:x}", Sha256::digest(fs::read(&image)?))
    );
    let output = image::open(image)?.to_rgb8();
    assert_eq!(output.dimensions(), size);
    assert_eq!(output.get_pixel(0, 0), &Rgb([217, 223, 232]));
    assert_eq!(output.get_pixel(1, 1), &Rgb([30, 35, 43]));
    assert_eq!(output.get_pixel(2, 1), &Rgb([75, 80, 89]));
    Ok(())
}

#[test]
fn gltf_static_preview_stage_ignores_transparent_pixels_and_keeps_one_bright_pixel() -> Result<()> {
    let directory = tempfile::tempdir()?;
    let raw = directory.path().join(RAW_FRAME);
    let image = directory.path().join("preview.png");
    let size = (4, 3);
    let mut pixels = [75, 90, 20, 0].repeat(12);
    pixels[20..24].copy_from_slice(&[246, 132, 80, 255]);
    fs::write(&raw, pixels)?;
    let receipt = write(&raw, &image, size)?;
    let output = image::open(image)?.to_rgb8();
    assert_eq!(receipt.backdrop, "dark-neutral-v1");
    assert_eq!(output.get_pixel(2, 1), &Rgb([30, 35, 43]));
    assert_eq!(output.get_pixel(1, 1), &Rgb([246, 132, 80]));
    Ok(())
}
