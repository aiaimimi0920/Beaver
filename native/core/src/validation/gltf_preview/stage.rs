//! Composite a single trusted renderer readback over a neutral review stage.
use anyhow::{ensure, Context, Result};
use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::Read,
    path::Path,
};

pub(super) const RAW_FRAME: &str = "capture.rgba";
pub(super) const FORMAT: &str = "rgba8-premultiplied-v1";
const DARK: [u8; 3] = [30, 35, 43];
const LIGHT: [u8; 3] = [217, 223, 232];
const MAX_PNG_BYTES: usize = 16 * 1024 * 1024;
const DARK_LUMA: u32 = 82;

pub(super) struct Evidence {
    pub sha256: String,
    pub backdrop: &'static str,
}

pub(super) fn byte_count((width, height): (u32, u32)) -> Result<usize> {
    ensure!(
        (1..=1920).contains(&width) && (1..=1080).contains(&height),
        "PREVIEW_GLTF_FRAME_SIZE_LIMIT"
    );
    Ok(width as usize * height as usize * 4)
}

fn read_raw(path: &Path, size: (u32, u32)) -> Result<Vec<u8>> {
    let mut frame = vec![0; byte_count(size)?];
    let mut file = File::open(path).context("PREVIEW_GLTF_FRAME_MISSING")?;
    file.read_exact(&mut frame)
        .context("PREVIEW_GLTF_FRAME_SIZE_MISMATCH")?;
    ensure!(
        file.read(&mut [0])? == 0,
        "PREVIEW_GLTF_FRAME_SIZE_MISMATCH"
    );
    Ok(frame)
}

fn display_backdrop(frame: &[u8], size: (u32, u32)) -> Result<([u8; 3], &'static str)> {
    let row_bytes = size.0 as usize * 4;
    // Projected framing guarantees an empty border. Do not misread an opaque
    // driver clear color as authored geometry on a backend without alpha.
    ensure!(
        [
            3,
            row_bytes - 1,
            frame.len() - row_bytes + 3,
            frame.len() - 1
        ]
        .into_iter()
        .all(|offset| frame[offset] == 0),
        "PREVIEW_GLTF_ALPHA_UNAVAILABLE: 图形设备未能提供透明背景"
    );
    let (mut coverage, mut dark) = (0_u64, 0_u64);
    for pixel in frame.chunks_exact(4) {
        let alpha = u32::from(pixel[3]);
        if alpha == 0 {
            continue;
        }
        // Cheap luma in the rendered 8-bit color space. Compare after scaling
        // by alpha so translucent light materials are not mistaken for dark.
        let luma = 54 * u32::from(pixel[0]) + 183 * u32::from(pixel[1]) + 19 * u32::from(pixel[2]);
        coverage += u64::from(alpha);
        if luma * 255 < alpha * DARK_LUMA * 256 {
            dark += u64::from(alpha);
        }
    }
    ensure!(
        coverage > 0,
        "PREVIEW_GLTF_EMPTY_FRAME: 未生成可显示的模型预览"
    );
    Ok(if dark * 10 >= coverage * 6 {
        (LIGHT, "light-neutral-v1")
    } else {
        (DARK, "dark-neutral-v1")
    })
}

fn over(pixel: [u8; 4], backdrop: [u8; 3]) -> [u8; 3] {
    let [r, g, b, a] = pixel;
    match a {
        0 => backdrop,
        255 => [r, g, b],
        _ => {
            // Godot Compatibility returns premultiplied RGB. Apply the
            // source alpha to the background only; don't darken RGB twice.
            let clear = 255 - u16::from(a);
            let blend = |source: u8, stage: u8| {
                (u16::from(source) + (u16::from(stage) * clear + 127) / 255).min(255) as u8
            };
            [
                blend(r, backdrop[0]),
                blend(g, backdrop[1]),
                blend(b, backdrop[2]),
            ]
        }
    }
}

fn composite(frame: &mut Vec<u8>, backdrop: [u8; 3]) {
    // The final preview is opaque. Compact to RGB in this allocation after
    // reading each source pixel, instead of allocating a second full frame.
    let pixels = frame.len() / 4;
    for i in 0..pixels {
        let src = i * 4;
        let dst = i * 3;
        let pixel = frame[src..src + 4].try_into().unwrap();
        frame[dst..dst + 3].copy_from_slice(&over(pixel, backdrop));
    }
    frame.truncate(pixels * 3);
}

pub(super) fn write(raw: &Path, image: &Path, size: (u32, u32)) -> Result<Evidence> {
    let mut frame = read_raw(raw, size)?;
    let (color, backdrop) = display_backdrop(&frame, size)?;
    composite(&mut frame, color);
    let mut png = Vec::new();
    PngEncoder::new(&mut png).write_image(&frame, size.0, size.1, ExtendedColorType::Rgb8)?;
    ensure!(png.len() <= MAX_PNG_BYTES, "PREVIEW_GLTF_FRAME_SIZE_LIMIT");
    let sha256 = format!("{:x}", Sha256::digest(&png));
    fs::write(image, png)?;
    Ok(Evidence { sha256, backdrop })
}

#[cfg(test)]
#[path = "stage_tests.rs"]
mod tests;
