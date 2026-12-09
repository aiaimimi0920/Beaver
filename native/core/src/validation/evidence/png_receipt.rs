use anyhow::{anyhow, ensure, Context, Result};
use image::{
    codecs::png::PngDecoder, error::LimitErrorKind, DynamicImage, ImageDecoder, ImageError, Limits,
    RgbaImage,
};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, BufReader, Read, Seek, SeekFrom, Take},
    path::Path,
};

// 3840 × 2160 × 8 bytes plus compression and metadata overhead. The
// decoded frame and PNG decoder have a separate, combined allocation budget.
const MAX_COMPRESSED: u64 = 80 * 1024 * 1024;
const MAX_DECODE: u64 = 128 * 1024 * 1024;

struct ReceiptInput<R> {
    source: Take<R>,
    bytes: u64,
    sha256: Sha256,
}

impl<R: Read> Read for ReceiptInput<R> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        let length = self.source.read(buffer)?;
        self.bytes += length as u64;
        self.sha256.update(&buffer[..length]);
        Ok(length)
    }
}

impl<R> Seek for ReceiptInput<R> {
    fn seek(&mut self, position: SeekFrom) -> io::Result<u64> {
        // The pinned PNG decoder works forward-only. Allow position queries,
        // never a rewind that could hash different bytes from the same offset.
        match position {
            SeekFrom::Current(0) => Ok(self.bytes),
            _ => Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "PNG receipt stream cannot rewind",
            )),
        }
    }
}

pub(super) fn verify(
    path: &Path,
    expected_hash: &str,
    expected_size: (u32, u32),
    point: &str,
) -> Result<()> {
    read_verified(path, expected_hash, expected_size, point, 0).map(drop)
}

pub(super) fn rgba(
    path: &Path,
    expected_hash: &str,
    expected_size: (u32, u32),
    point: &str,
    retained_bytes: u64,
) -> Result<RgbaImage> {
    check_pair_budget(expected_size, retained_bytes)?;
    read_verified(path, expected_hash, expected_size, point, retained_bytes)
        .map(DynamicImage::into_rgba8)
}

fn check_pair_budget(expected_size: (u32, u32), retained_bytes: u64) -> Result<()> {
    // Conversion can briefly hold the first RGBA8 frame, decoded RGBA16
    // source, and new RGBA8 frame together. The decoder has its own limit.
    let pixels = u64::from(expected_size.0) * u64::from(expected_size.1);
    ensure!(
        retained_bytes.saturating_add(pixels.saturating_mul(8 + 4)) <= MAX_DECODE,
        "PNG evidence pair exceeds decoded size limit"
    );
    Ok(())
}

fn read_verified(
    path: &Path,
    expected_hash: &str,
    expected_size: (u32, u32),
    point: &str,
    held_pixels: u64,
) -> Result<DynamicImage> {
    let file =
        File::open(path).with_context(|| format!("Evidence is missing or has changed: {point}"))?;
    verify_stream(
        checked_file(file)?,
        MAX_COMPRESSED,
        expected_hash,
        expected_size,
        point,
        held_pixels,
    )
}

/// Register newly captured bytes only after the same stream has validated the
/// PNG dimensions, decoded the complete image and supplied its digest.
pub(in super::super) fn certify(path: &Path, expected_size: (u32, u32)) -> Result<String> {
    let file = checked_file(File::open(path)?)?;
    certify_stream(file, MAX_COMPRESSED, expected_size)
}

fn checked_file(file: File) -> Result<File> {
    let metadata = file.metadata()?;
    ensure!(metadata.is_file(), "PNG evidence is not a regular file");
    ensure!(
        metadata.len() <= MAX_COMPRESSED,
        "PNG evidence exceeds compressed size limit"
    );
    Ok(file)
}

fn certify_stream(source: impl Read, byte_limit: u64, size: (u32, u32)) -> Result<String> {
    let (digest, image) = decoded_stream(source, byte_limit, size, 0)?;
    drop(image?);
    Ok(digest)
}

fn verify_stream(
    source: impl Read,
    byte_limit: u64,
    expected_hash: &str,
    expected_size: (u32, u32),
    point: &str,
    held_pixels: u64,
) -> Result<DynamicImage> {
    let (digest, decoded) = decoded_stream(source, byte_limit, expected_size, held_pixels)?;
    ensure!(
        digest == expected_hash,
        "Evidence is missing or has changed: {point}"
    );
    decoded
}

fn decoded_stream(
    source: impl Read,
    byte_limit: u64,
    expected_size: (u32, u32),
    held_pixels: u64,
) -> Result<(String, Result<DynamicImage>)> {
    let mut input = ReceiptInput {
        source: source.take(byte_limit.saturating_add(1)),
        bytes: 0,
        sha256: Sha256::new(),
    };
    let decoded = decode_png(&mut input, expected_size, held_pixels);
    // BufReader read-ahead was already hashed below the decoder, even if its
    // bytes were not used. Hash the rest from the same stream through EOF.
    io::copy(&mut input, &mut io::sink())?;
    ensure!(
        input.bytes <= byte_limit,
        "PNG evidence exceeds compressed size limit"
    );
    Ok((format!("{:x}", input.sha256.finalize()), decoded))
}

fn decode_png(
    input: &mut ReceiptInput<impl Read>,
    expected: (u32, u32),
    held_pixels: u64,
) -> Result<DynamicImage> {
    let maximum_pixels = u64::from(expected.0)
        .saturating_mul(u64::from(expected.1))
        .saturating_mul(8);
    let decoder_budget = MAX_DECODE
        .checked_sub(maximum_pixels.saturating_add(held_pixels))
        .context("PNG evidence exceeds decoded size limit")?;
    let mut limits = Limits::default();
    limits.max_image_width = Some(expected.0);
    limits.max_image_height = Some(expected.1);
    limits.max_alloc = Some(decoder_budget);
    let decoder = PngDecoder::with_limits(BufReader::new(input), limits).map_err(|error| {
        if matches!(&error, ImageError::Limits(limit) if matches!(limit.kind(), LimitErrorKind::DimensionError))
        {
            anyhow!("Evidence resolution changed")
        } else {
            error.into()
        }
    })?;
    ensure!(
        decoder.dimensions() == expected,
        "Evidence resolution changed"
    );
    ensure!(
        decoder.total_bytes() <= maximum_pixels,
        "PNG evidence exceeds decoded size limit"
    );
    // Read every pixel, not only IHDR: a valid header and hash do not make a
    // truncated or corrupt IDAT stream valid evidence.
    Ok(DynamicImage::from_decoder(decoder)?)
}

#[cfg(test)]
mod tests;
