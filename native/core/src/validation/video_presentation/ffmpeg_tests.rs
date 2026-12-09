use super::presentation_filter;
use crate::process::run;
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    time::Duration,
};

fn tool(executable: &Path, directory: &Path, args: &[&str]) -> Result<String> {
    let result = run(executable, args, Some(directory), Duration::from_secs(30))?;
    ensure!(
        result.code == 0,
        "{}: {}",
        executable.display(),
        result.text
    );
    Ok(result.text)
}

fn verify_placement(pixels: &[u8], window: [u32; 2], content: [u32; 4]) {
    let [width, height] = window.map(|item| item as usize);
    let [x, y, w, h] = content.map(|item| item as usize);
    assert_eq!(pixels.len(), width * height);
    // Compare luma at the middle of the image. Chroma and lossy edge noise
    // need not match a source pixel exactly, but the pixel boundary must.
    let row = &pixels[(y + h / 2) * width..(y + h / 2 + 1) * width];
    assert_eq!(row.iter().position(|level| *level > 100), Some(x));
    assert_eq!(row.iter().rposition(|level| *level > 100), Some(x + w - 1));
    let column: Vec<_> = pixels
        .chunks_exact(width)
        .map(|line| line[x + w / 2])
        .collect();
    assert_eq!(column.iter().position(|level| *level > 100), Some(y));
    assert_eq!(
        column.iter().rposition(|level| *level > 100),
        Some(y + h - 1)
    );
}

#[test]
#[ignore = "requires BEAVER_TEST_FFMPEG and sibling ffprobe (or BEAVER_TEST_FFPROBE)"]
fn real_ffmpeg_preserves_odd_movie_geometry_and_all_frames() -> Result<()> {
    let ffmpeg = std::env::var_os("BEAVER_TEST_FFMPEG")
        .map(PathBuf::from)
        .context("Set BEAVER_TEST_FFMPEG")?;
    let ffprobe = std::env::var_os("BEAVER_TEST_FFPROBE").map_or_else(
        || {
            ffmpeg.with_file_name(if cfg!(windows) {
                "ffprobe.exe"
            } else {
                "ffprobe"
            })
        },
        PathBuf::from,
    );
    let temporary = tempfile::tempdir()?;
    let directory = temporary.path();
    // Match the Movie Maker's JPEG 4:2:0 source, without storing a binary fixture.
    tool(
        &ffmpeg,
        directory,
        &[
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0xEDFBC4:s=160x120:r=30,format=yuvj420p",
            "-frames:v",
            "6",
            "-c:v",
            "mjpeg",
            "-pix_fmt",
            "yuvj420p",
            "-color_range",
            "pc",
            "source.avi",
        ],
    )?;
    for (window, content) in [
        ([160, 128], [0, 4, 160, 120]),
        ([166, 120], [3, 0, 160, 120]),
        ([160, 126], [0, 3, 160, 120]),
        ([161, 125], [0, 3, 161, 120]),
    ] {
        let record = json!({"presentation": {
            "window":window, "viewport":[160,120], "content":content
        }});
        let filter = presentation_filter(&record, (160, 120))?;
        tool(
            &ffmpeg,
            directory,
            &[
                "-nostdin",
                "-y",
                "-i",
                "source.avi",
                "-vf",
                &filter,
                "-c:v",
                "libvpx-vp9",
                "-deadline",
                "realtime",
                "-cpu-used",
                "8",
                "-crf",
                "32",
                "-b:v",
                "0",
                "movie.webm",
            ],
        )?;
        let probe = tool(&ffprobe, directory, &[
            "-v", "error", "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,pix_fmt,color_range,sample_aspect_ratio,r_frame_rate,nb_read_frames",
            "-of", "json", "movie.webm",
        ])?;
        let metadata: Value = serde_json::from_str(&probe)?;
        let stream = &metadata["streams"][0];
        assert_eq!(stream["width"], window[0], "{filter}");
        assert_eq!(stream["height"], window[1], "{filter}");
        assert_eq!(stream["pix_fmt"], "yuv420p", "{filter}");
        assert_eq!(stream["color_range"], "pc", "{filter}");
        assert_eq!(stream["sample_aspect_ratio"], "1:1", "{filter}");
        assert_eq!(stream["r_frame_rate"], "30/1", "{filter}");
        assert_eq!(stream["nb_read_frames"], "6", "{filter}");
        tool(
            &ffmpeg,
            directory,
            &[
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-i",
                "movie.webm",
                "-frames:v",
                "1",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "frame.gray",
            ],
        )?;
        verify_placement(&fs::read(directory.join("frame.gray"))?, window, content);
    }
    Ok(())
}
