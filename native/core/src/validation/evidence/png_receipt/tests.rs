use super::*;
use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};
use std::{fs, io::Cursor};

fn png(pixel: &[u8], color: ExtendedColorType) -> Result<Vec<u8>> {
    let mut encoded = Vec::new();
    PngEncoder::new(&mut encoded).write_image(&pixel.repeat(64 * 64), 64, 64, color)?;
    Ok(encoded)
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

#[test]
fn matching_png_colors_and_hash_are_checked_with_one_read_through_eof() -> Result<()> {
    let variants = [
        (&[15, 20, 42][..], ExtendedColorType::Rgb8),
        (&[15, 20, 42, 87][..], ExtendedColorType::Rgba8),
        (
            &[5, 6, 8, 10, 12, 14, 16, 18][..],
            ExtendedColorType::Rgba16,
        ),
    ];
    for (pixel, color) in variants {
        let bytes = png(pixel, color)?;
        let mut source = Cursor::new(&bytes);
        verify_stream(
            &mut source,
            bytes.len() as u64,
            &digest(&bytes),
            (64, 64),
            "frame",
            0,
        )?;
        assert_eq!(source.position(), bytes.len() as u64);
    }
    Ok(())
}

#[test]
fn renderer_receipt_hashes_the_same_png_stream_used_for_decode() -> Result<()> {
    let bytes = png(&[15, 20, 42, 87], ExtendedColorType::Rgba8)?;
    let mut source = Cursor::new(&bytes);
    assert_eq!(
        certify_stream(&mut source, bytes.len() as u64, (64, 64))?,
        digest(&bytes)
    );
    assert_eq!(source.position(), bytes.len() as u64);
    let start = bytes.windows(4).position(|part| part == b"IDAT").unwrap();
    assert!(certify_stream(&bytes[..start + 6], bytes.len() as u64, (64, 64)).is_err());
    Ok(())
}

#[test]
fn replaced_png_of_the_same_dimensions_never_matches_the_old_receipt() -> Result<()> {
    let first = png(&[19, 47, 98], ExtendedColorType::Rgb8)?;
    let replacement = png(&[21, 71, 107], ExtendedColorType::Rgb8)?;
    let old_hash = digest(&first);
    let temp = tempfile::tempdir()?;
    let path = temp.path().join("evidence.png");
    fs::write(&path, &first)?;
    verify(&path, &old_hash, (64, 64), "before")?;
    fs::write(&path, &replacement)?;
    let failure = verify(&path, &old_hash, (64, 64), "before").unwrap_err();
    assert_eq!(
        failure.to_string(),
        "Evidence is missing or has changed: before"
    );
    verify(&path, &digest(&replacement), (64, 64), "before")?;
    let pixels = rgba(
        &path,
        &digest(&replacement),
        (64, 64),
        "before",
        64 * 64 * 4,
    )?;
    assert_eq!(pixels.get_pixel(0, 0).0, [21, 71, 107, 255]);
    let error = rgba(&path, &digest(&replacement), (64, 64), "before", MAX_DECODE).unwrap_err();
    assert_eq!(
        error.to_string(),
        "PNG evidence pair exceeds decoded size limit"
    );
    Ok(())
}

#[test]
fn rgba_pair_budget_includes_the_retained_first_frame_at_4k() -> Result<()> {
    let size = (3840, 2160);
    let pixels = u64::from(size.0) * u64::from(size.1);
    check_pair_budget(size, 4 * pixels)?;
    check_pair_budget(size, MAX_DECODE - 12 * pixels)?;
    assert_eq!(
        check_pair_budget(size, MAX_DECODE - 12 * pixels + 1)
            .unwrap_err()
            .to_string(),
        "PNG evidence pair exceeds decoded size limit"
    );
    Ok(())
}

#[test]
fn digest_matches_do_not_accept_wrong_dimensions_or_incomplete_pixel_data() -> Result<()> {
    let bytes = png(&[19, 47, 98], ExtendedColorType::Rgb8)?;
    let hash = digest(&bytes);
    for expected in [(63, 64), (65, 64)] {
        let result = verify_stream(&bytes[..], MAX_COMPRESSED, &hash, expected, "frame", 0);
        assert_eq!(
            result.unwrap_err().to_string(),
            "Evidence resolution changed"
        );
    }
    let idat = bytes.windows(4).position(|part| part == b"IDAT").unwrap();
    let truncated = &bytes[..idat + 6];
    let error = verify_stream(
        truncated,
        MAX_COMPRESSED,
        &digest(truncated),
        (64, 64),
        "frame",
        0,
    )
    .unwrap_err();
    assert!(error.downcast_ref::<ImageError>().is_some(), "{error}");
    Ok(())
}

#[test]
fn appended_bytes_are_hashed_and_limits_apply_to_the_entire_stream() -> Result<()> {
    let bytes = png(&[84, 125, 202], ExtendedColorType::Rgb8)?;
    let hash = digest(&bytes);
    let mut grown = bytes.clone();
    grown.extend([b' '; 64]);
    let mut source = Cursor::new(&grown);
    let limit = bytes.len() as u64;
    let error = verify_stream(&mut source, limit, &hash, (64, 64), "frame", 0).unwrap_err();
    assert_eq!(
        error.to_string(),
        "PNG evidence exceeds compressed size limit"
    );
    assert_eq!(source.position(), limit + 1);
    let error = verify_stream(&grown[..], MAX_COMPRESSED, &hash, (64, 64), "frame", 0).unwrap_err();
    assert!(error
        .to_string()
        .contains("Evidence is missing or has changed"));
    let error = verify_stream(
        &bytes[..],
        MAX_COMPRESSED,
        &hash,
        (100_000, 100_000),
        "frame",
        0,
    )
    .unwrap_err();
    assert_eq!(error.to_string(), "PNG evidence exceeds decoded size limit");
    Ok(())
}
