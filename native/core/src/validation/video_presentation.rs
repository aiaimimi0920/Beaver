use super::sandbox::{engine_path, Sandbox};
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use serde_json::Value;
use std::{fs, io::Read, path::Path, sync::atomic::AtomicBool};

pub(super) const SOURCE_PROBE_FILE: &str = "recording-source.framecrc";

#[derive(Deserialize)]
struct Presentation {
    window: [u32; 2],
    viewport: [u32; 2],
    content: [u32; 4],
}

/// Match the captured window, without stretching or cropping away game content.
pub(super) fn filter(
    ffmpeg: &Path,
    sandbox: &Sandbox,
    record: &Value,
    cancelled: &AtomicBool,
) -> Result<(String, Option<u32>)> {
    let source = engine_path(&sandbox.output.join("recording.avi"));
    let probe = sandbox.output.join(SOURCE_PROBE_FILE);
    let output = sandbox.execute(
        ffmpeg,
        &[
            "-nostdin",
            "-y",
            "-i",
            &source,
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-c:v",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-threads:v",
            "1",
            "-f",
            "framecrc",
            &engine_path(&probe),
        ],
        60,
        cancelled,
    )?;
    fs::write(sandbox.output.join("recording-probe.log"), &output.text)?;
    ensure!(output.code == 0, "Cannot inspect Movie Maker output");
    let (dimensions, observed_fps) =
        decoded_probe(&probe).context("Cannot inspect Movie Maker output")?;
    Ok((presentation_filter(record, dimensions)?, observed_fps))
}

const MAX_PROBE_BYTES: u64 = 4 * 1024;

type DecodedProbe = ((u32, u32), Option<u32>);

fn decoded_probe(path: &Path) -> Result<DecodedProbe> {
    let mut report = String::new();
    fs::File::open(path)?
        .take(MAX_PROBE_BYTES + 1)
        .read_to_string(&mut report)?;
    ensure!(
        report.len() as u64 <= MAX_PROBE_BYTES,
        "Movie Maker frame probe exceeds size limit"
    );
    parse_decoded_probe(&report)
}

fn parse_decoded_probe(report: &str) -> Result<DecodedProbe> {
    let mut dimensions = None;
    let mut packet_bytes = None;
    let mut duration_ticks = 0;
    let mut time_base = None;
    let mut ambiguous_clock = false;
    let mut video = false;
    let mut rawvideo = false;
    for line in report
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
    {
        if let Some(value) = line.strip_prefix("#tb ") {
            if time_base.replace(value).is_some() {
                ambiguous_clock = true;
            }
        } else if let Some(value) = line.strip_prefix("#dimensions ") {
            let (width, height) = value
                .strip_prefix("0: ")
                .and_then(|value| value.split_once('x'))
                .context("Invalid Movie Maker frame dimensions")?;
            let width = width.parse::<u32>()?;
            let height = height.parse::<u32>()?;
            ensure!(
                width > 0 && height > 0 && dimensions.replace((width, height)).is_none(),
                "Invalid Movie Maker frame dimensions"
            );
        } else if line.starts_with("#media_type ") {
            ensure!(
                !video && line == "#media_type 0: video",
                "Invalid Movie Maker probe stream"
            );
            video = true;
        } else if line.starts_with("#codec_id ") {
            ensure!(
                !rawvideo && line == "#codec_id 0: rawvideo",
                "Invalid Movie Maker probe codec"
            );
            rawvideo = true;
        } else if !line.starts_with('#') {
            ensure!(
                packet_bytes.is_none(),
                "Movie Maker probe produced multiple frames"
            );
            let mut fields = line.split(',').map(str::trim);
            ensure!(
                fields.next() == Some("0"),
                "Invalid Movie Maker probe frame stream"
            );
            for _ in 0..2 {
                fields
                    .next()
                    .context("Missing Movie Maker frame timestamp")?
                    .parse::<i64>()?;
            }
            duration_ticks = fields
                .next()
                .context("Missing Movie Maker frame timestamp")?
                .parse::<i64>()?;
            packet_bytes = Some(
                fields
                    .next()
                    .context("Missing Movie Maker frame size")?
                    .parse::<u64>()?,
            );
            let checksum = fields
                .next()
                .and_then(|field| field.strip_prefix("0x"))
                .context("Missing Movie Maker frame checksum")?;
            ensure!(
                checksum.len() == 8 && checksum.bytes().all(|ch| ch.is_ascii_hexdigit()),
                "Invalid Movie Maker frame checksum"
            );
        }
    }
    let (width, height) = dimensions.context("Missing Movie Maker frame dimensions")?;
    // The probe emits packed gray8: exactly one byte per decoded pixel.
    // Stream metadata without this packet does not prove that any frame decoded.
    ensure!(
        video && rawvideo && packet_bytes == Some(u64::from(width) * u64::from(height)),
        "Missing or incomplete decoded Movie Maker frame"
    );
    let observed_fps = (!ambiguous_clock)
        .then(|| first_packet_rate(time_base?, duration_ticks))
        .flatten();
    Ok(((width, height), observed_fps))
}

fn first_packet_rate(time_base: &str, duration_ticks: i64) -> Option<u32> {
    let (numerator, denominator) = time_base.strip_prefix("0: ")?.split_once('/')?;
    let numerator = numerator.parse::<u64>().ok()?;
    let denominator = denominator.parse::<u64>().ok()?;
    let frame_numerator = numerator.checked_mul(u64::try_from(duration_ticks).ok()?)?;
    if frame_numerator == 0 || denominator % frame_numerator != 0 {
        return None;
    }
    u32::try_from(denominator / frame_numerator)
        .ok()
        .filter(|fps| *fps > 0)
}

fn presentation_filter(record: &Value, source: (u32, u32)) -> Result<String> {
    let layout: Presentation = serde_json::from_value(record["presentation"].clone())
        .context("Missing captured window presentation")?;
    let [width, height] = layout.window;
    let [render_width, render_height] = layout.viewport;
    let [x, y, content_width, content_height] = layout.content;
    ensure!(
        width > 0
            && height > 0
            && render_width > 0
            && render_height > 0
            && content_width > 0
            && content_height > 0
            && u64::from(x) + u64::from(content_width) <= u64::from(width)
            && u64::from(y) + u64::from(content_height) <= u64::from(height),
        "Invalid captured window presentation"
    );
    // Movie Maker versions can crop when their configured aspect differs from
    // the viewport. Padding cannot recover missing pixels: reject that evidence.
    ensure!(
        u64::from(source.0) * u64::from(render_height)
            == u64::from(source.1) * u64::from(render_width),
        "Movie Maker aspect differs from captured viewport; recording may be cropped"
    );
    // FFmpeg's pad aligns subsampled chroma to even pixels, which can shift
    // the content or make a rounded output smaller than the scaled picture.
    // Do only odd geometry in full chroma, then return to compatible VP9 4:2:0.
    let odd_geometry = (width | height | x | y | content_width | content_height) & 1 != 0;
    let (before_pad, after_pad) = if odd_geometry {
        (",format=yuv444p", ",format=yuv420p")
    } else {
        ("", "")
    };
    Ok(format!(
        "scale={content_width}:{content_height}:flags=bilinear{before_pad},pad={width}:{height}:{x}:{y}:color=black{after_pad},setsar=1"
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const DECODED_GRAY: &str = concat!(
        "#software: FFmpeg\n",
        "#tb 0: 1/30\n",
        "#media_type 0: video\n",
        "#codec_id 0: rawvideo\n",
        "#dimensions 0: 1280x720\n",
        "0,          0,          0,        1,   921600, 0x4d2c8279\n",
    );

    #[test]
    fn probe_requires_one_real_frame_with_matching_dimensions() -> Result<()> {
        assert_eq!(parse_decoded_probe(DECODED_GRAY)?, ((1280, 720), Some(30)));
        assert_eq!(
            parse_decoded_probe(&DECODED_GRAY.replace("\n", "\r\n"))?,
            ((1280, 720), Some(30))
        );
        for report in [
            DECODED_GRAY.lines().take(4).collect::<Vec<_>>().join("\n"),
            DECODED_GRAY.replace("1280x720", "0x720"),
            DECODED_GRAY.replace("1280x720", "1920x720"),
            DECODED_GRAY.replace("921600", "921599"),
            DECODED_GRAY.replace("0x4d2c8279", "0xnotahash"),
            DECODED_GRAY.replace("#codec_id 0: rawvideo", "#codec_id 0: wrapped_avframe"),
            DECODED_GRAY.replace("\n0,", "\n1,"),
            format!("{DECODED_GRAY}#dimensions 0: 960x720\n"),
            format!("{DECODED_GRAY}0, 1, 1, 1, 921600, 0x4d2c8279\n"),
        ] {
            assert!(parse_decoded_probe(&report).is_err(), "accepted {report}");
        }
        Ok(())
    }

    #[test]
    fn first_probe_cadence_requires_one_exact_integer_rate() -> Result<()> {
        for fps in [1, 2, 24, 60] {
            let report = DECODED_GRAY.replace("#tb 0: 1/30", &format!("#tb 0: 1/{fps}"));
            assert_eq!(parse_decoded_probe(&report)?, ((1280, 720), Some(fps)));
        }
        assert_eq!(first_packet_rate("0: 1/60", 2), Some(30));
        for clock in [
            "",
            "#tb 1: 1/30",
            "#tb 0: 1001/30000",
            "#tb 0: 1/30\n#tb 0: 1/30",
            "#tb 0: 0/30",
            "#tb 0: 1/0",
            "#tb 0: invalid",
        ] {
            let report = DECODED_GRAY.replace("#tb 0: 1/30", clock);
            assert_eq!(
                parse_decoded_probe(&report)?,
                ((1280, 720), None),
                "{clock}"
            );
        }
        assert_eq!(first_packet_rate("0: 1/30", 0), None);
        assert_eq!(first_packet_rate("0: 1/30", -1), None);
        assert_eq!(first_packet_rate("0: 18446744073709551615/30", 2), None);
        Ok(())
    }

    #[test]
    fn movie_probe_read_has_exact_byte_limit() -> Result<()> {
        let input = tempfile::NamedTempFile::new()?;
        let prefix = "# ";
        let filler = MAX_PROBE_BYTES as usize - DECODED_GRAY.len() - prefix.len();
        let report = format!("{DECODED_GRAY}{prefix}{}", "a".repeat(filler));
        fs::write(input.path(), &report)?;
        assert_eq!(decoded_probe(input.path())?, ((1280, 720), Some(30)));
        fs::write(input.path(), report + "x")?;
        assert!(decoded_probe(input.path()).is_err());
        Ok(())
    }

    #[test]
    fn video_presentation_preserves_bars_and_rejects_cropped_movies() -> Result<()> {
        let record = json!({"presentation": {
            "window": [960, 720], "viewport": [960, 540], "content": [0, 90, 960, 540]
        }});
        assert_eq!(
            presentation_filter(&record, (1280, 720))?,
            "scale=960:540:flags=bilinear,pad=960:720:0:90:color=black,setsar=1"
        );
        assert!(presentation_filter(&record, (960, 720)).is_err());
        Ok(())
    }

    #[test]
    fn odd_geometry_keeps_exact_layout_without_weakening_the_gates() -> Result<()> {
        for (window, content, expected) in [
            ([962, 540], [121, 0, 720, 540], "scale=720:540:flags=bilinear,format=yuv444p,pad=962:540:121:0:color=black,format=yuv420p,setsar=1"),
            ([960, 722], [0, 91, 960, 540], "scale=960:540:flags=bilinear,format=yuv444p,pad=960:722:0:91:color=black,format=yuv420p,setsar=1"),
            ([961, 721], [0, 91, 961, 540], "scale=961:540:flags=bilinear,format=yuv444p,pad=961:721:0:91:color=black,format=yuv420p,setsar=1"),
            ([960, 720], [0, 90, 960, 541], "scale=960:541:flags=bilinear,format=yuv444p,pad=960:720:0:90:color=black,format=yuv420p,setsar=1"),
        ] {
            let mut record = json!({"presentation": {
                "window": window, "viewport": [1280, 720], "content": content
            }});
            assert_eq!(presentation_filter(&record, (1280, 720))?, expected);
            assert!(presentation_filter(&record, (961, 721)).is_err());
            record["presentation"]["content"][2] = json!(window[0] + 1);
            assert!(presentation_filter(&record, (1280, 720)).is_err());
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "video_presentation/ffmpeg_tests.rs"]
mod ffmpeg_tests;
