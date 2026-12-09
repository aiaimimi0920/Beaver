use super::{encode, engine_path, final_video_progress, recording_timeline_matches};
use crate::{
    files::file_hash,
    process::run,
    validation::{sandbox::Sandbox, test_support::Fixture, video_presentation::SOURCE_PROBE_FILE},
};
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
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

fn unreadable_middle_frame(ffprobe: &Path, directory: &Path) -> Result<()> {
    let packets = tool(
        ffprobe,
        directory,
        &[
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_packets",
            "-show_entries",
            "packet=pos,size",
            "-of",
            "json",
            "recording.avi",
        ],
    )?;
    let parsed: Value = serde_json::from_str(&packets)?;
    let packets = parsed["packets"]
        .as_array()
        .context("Missing AVI packets")?;
    ensure!(packets.len() == 12, "Unexpected test video packet count");
    let packet = &packets[packets.len() / 2];
    let start = packet["pos"]
        .as_str()
        .context("Missing packet position")?
        .parse::<usize>()?;
    let size = packet["size"]
        .as_str()
        .context("Missing packet size")?
        .parse::<usize>()?;
    let end = start.checked_add(size).context("Invalid packet extent")?;
    let path = directory.join("recording.avi");
    let mut bytes = fs::read(&path)?;
    let payload = bytes.get_mut(start..end).context("Packet outside AVI")?;
    ensure!(payload.starts_with(&[0xff, 0xd8]), "Expected MJPEG packet");
    // Make only the selected fixture frame unreadable, not the header, audio,
    // the first-frame presentation probe or the rest of the container.
    payload.fill(0);
    fs::write(path, bytes)?;
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_FFMPEG and sibling ffprobe (or BEAVER_TEST_FFPROBE)"]
fn real_ffmpeg_rejects_a_dropped_middle_frame_before_registering_video() -> Result<()> {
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
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.video = true;
    flow.definition.config.width = 160;
    flow.definition.config.height = 128;
    let mut valid = fixture.run(Some(flow.clone()))?;
    let mut invalid = fixture.run(Some(flow))?;
    let good = Sandbox::prepare(&fixture.files, &valid)?;
    let bad = Sandbox::prepare(&fixture.files, &invalid)?;
    tool(
        &ffmpeg,
        &good.output,
        &[
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x120:rate=30",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-t",
            "0.4",
            "-c:v",
            "mjpeg",
            "-threads:v",
            "1",
            "-pix_fmt",
            "yuvj420p",
            "-c:a",
            "pcm_s16le",
            "recording.avi",
        ],
    )?;
    fs::copy(
        good.output.join("recording.avi"),
        bad.output.join("recording.avi"),
    )?;
    unreadable_middle_frame(&ffprobe, &bad.output)?;
    let presentation = json!({"duration":0.4, "events":[], "presentation":{
        "window":[160,128], "viewport":[160,120], "content":[0,4,160,120],
    }});
    let cancelled = AtomicBool::new(false);
    encode(
        &ffmpeg,
        &good,
        &mut valid,
        &presentation,
        Some(30),
        &cancelled,
        &|_| {},
    )?;
    assert_eq!(valid.evidence.len(), 1);
    assert_eq!(valid.evidence[0].file, "recording.webm");
    assert_eq!(
        file_hash(&good.output.join("recording.webm"))?.as_deref(),
        Some(valid.evidence[0].sha256.as_str())
    );
    assert!(!good.output.join("recording.avi").exists());
    let metadata: Value = serde_json::from_str(&tool(
        &ffprobe,
        &good.output,
        &[
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            "stream=codec_name,width,height,nb_read_frames",
            "-of",
            "json",
            "recording.webm",
        ],
    )?)?;
    assert_eq!(metadata["streams"][0]["codec_name"], "vp9");
    assert_eq!(metadata["streams"][0]["nb_read_frames"], "12");
    assert_eq!(metadata["streams"][0]["width"], 160);
    assert_eq!(metadata["streams"][0]["height"], 128);
    assert_eq!(metadata["streams"][1]["codec_name"], "opus");

    let failure = encode(
        &ffmpeg,
        &bad,
        &mut invalid,
        &presentation,
        Some(30),
        &cancelled,
        &|_| {},
    );
    assert_eq!(
        failure
            .expect_err("An incomplete movie must not pass")
            .to_string(),
        "Video encoding did not complete"
    );
    assert_eq!(
        fs::read(good.output.join(SOURCE_PROBE_FILE))?,
        fs::read(bad.output.join(SOURCE_PROBE_FILE))?,
        "The first-frame probe must succeed on both inputs"
    );
    assert!(bad.output.join("encoding.log").is_file());
    assert!(bad.output.join("recording.avi").is_file());
    assert!(
        invalid.evidence.is_empty(),
        "Failed video must not have a publishable receipt"
    );
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_FFMPEG"]
fn real_ffmpeg_rejects_audio_masking_a_short_picture_track() -> Result<()> {
    let ffmpeg = std::env::var_os("BEAVER_TEST_FFMPEG")
        .map(PathBuf::from)
        .context("Set BEAVER_TEST_FFMPEG")?;
    let mut fixture = Fixture::new()?;
    let mut flow = fixture.flow()?;
    flow.definition.video = true;
    flow.definition.config.width = 160;
    flow.definition.config.height = 128;
    flow.definition.config.fps = 30;
    let mut normal = fixture.run(Some(flow.clone()))?;
    let mut truncated = fixture.run(Some(flow))?;
    let good = Sandbox::prepare(&fixture.files, &normal)?;
    let bad = Sandbox::prepare(&fixture.files, &truncated)?;

    tool(
        &ffmpeg,
        &good.output,
        &[
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x120:rate=30:duration=4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=439:sample_rate=48000:duration=4",
            "-c:v",
            "mjpeg",
            "-threads:v",
            "1",
            "-pix_fmt",
            "yuvj420p",
            "-c:a",
            "pcm_s16le",
            "recording.avi",
        ],
    )?;
    // Create valid tracks, not a decode error: keep only nine pictures and
    // leave the full original audio track intact.
    tool(
        &ffmpeg,
        &good.output,
        &[
            "-nostdin",
            "-y",
            "-i",
            "recording.avi",
            "-map",
            "0:v:0",
            "-frames:v",
            "9",
            "-c:v",
            "copy",
            "short-picture.avi",
        ],
    )?;
    tool(
        &ffmpeg,
        &bad.output,
        &[
            "-nostdin",
            "-y",
            "-i",
            &engine_path(&good.output.join("short-picture.avi")),
            "-i",
            &engine_path(&good.output.join("recording.avi")),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "recording.avi",
        ],
    )?;

    let record = json!({"duration":4.0, "events":[], "presentation":{
        "window":[160,128], "viewport":[160,120], "content":[0,4,160,120],
    }});
    let cancelled = AtomicBool::new(false);
    encode(
        &ffmpeg,
        &good,
        &mut normal,
        &record,
        Some(30),
        &cancelled,
        &|_| {},
    )?;
    assert_eq!(normal.evidence.len(), 1);
    assert!(!good.output.join("recording.avi").exists());
    assert_eq!(
        encode(
            &ffmpeg,
            &bad,
            &mut truncated,
            &record,
            Some(30),
            &cancelled,
            &|_| {}
        )
        .unwrap_err()
        .to_string(),
        "Encoded video is truncated or its timeline is inconsistent"
    );
    assert!(truncated.evidence.is_empty());
    assert!(bad.output.join("recording.avi").is_file());
    let progress = fs::read_to_string(bad.output.join("encoding.log"))?;
    let Some([Some(9), Some(mux_end), Some(0), Some(0)]) = final_video_progress(&progress) else {
        anyhow::bail!("Fixture did not encode exactly nine intact frames");
    };
    assert!(
        (mux_end as f64 / 1_000_000.0 - 4.0).abs() <= 1.0,
        "{mux_end}"
    );
    Ok(())
}

#[test]
fn picture_coverage_only_uses_attested_fixed_capture() {
    let short = "frame=9\nout_time_us=4033333\nprogress=end\n";
    assert!(!recording_timeline_matches(
        4.0,
        4.033333,
        30,
        Some(30),
        short
    ));
    assert!(recording_timeline_matches(4.0, 4.033333, 30, None, short));
    assert!(recording_timeline_matches(
        4.0,
        4.033333,
        30,
        Some(24),
        short
    ));
    for (frames, expected) in [(0, false), (89, false), (90, true), (121, true)] {
        let progress = format!("frame={frames}\nprogress=end\n");
        assert_eq!(
            recording_timeline_matches(4.0, 4.0, 30, Some(30), &progress),
            expected
        );
    }
    for progress in [
        "progress=end\n",
        "frame=9\nframe=121\nprogress=end\n",
        "frame=121\nprogress=continue\nprogress=end\n",
    ] {
        assert!(!recording_timeline_matches(
            4.0,
            4.0,
            30,
            Some(30),
            progress
        ));
    }
    assert!(recording_timeline_matches(
        6.0,
        8.0,
        1,
        Some(1),
        SLOW_PROGRESS
    ));
    assert!(!recording_timeline_matches(
        6.0,
        8.0,
        1,
        Some(1),
        &SLOW_PROGRESS.replace("frame=8", "frame=7")
    ));
}

const SLOW_PROGRESS: &str =
    "frame=8\nout_time_us=8000000\ndup_frames=0\ndrop_frames=0\nprogress=end\n";

#[test]
fn one_fps_timeline_allows_only_exact_movie_maker_boundaries() {
    assert!(recording_timeline_matches(6.0, 8.0, 1, None, SLOW_PROGRESS));
    assert!(recording_timeline_matches(
        6.0,
        8.0,
        1,
        None,
        &format!(
            "frame=2\nout_time_us=2000000\ndup_frames=0\ndrop_frames=0\nprogress=continue\n\
             frame=    8 fps=0.0 Lsize=5KiB\n{SLOW_PROGRESS}"
        )
    ));
    for progress in [
        SLOW_PROGRESS.replace("frame=8", "frame=7"),
        SLOW_PROGRESS.replace("frame=8", "frame=9"),
        SLOW_PROGRESS.replace("dup_frames=0", "dup_frames=1"),
        SLOW_PROGRESS.replace("drop_frames=0", "drop_frames=1"),
        SLOW_PROGRESS.replace("out_time_us=8000000", "out_time_us=7999999"),
        SLOW_PROGRESS.replace("drop_frames=0\n", ""),
        SLOW_PROGRESS.replace("frame=8", "frame=not-a-number"),
        SLOW_PROGRESS.replace("frame=8", "frame=8\nframe=8"),
        SLOW_PROGRESS.replace("progress=end", "progress=continue"),
        format!("{SLOW_PROGRESS}frame=8\nprogress=continue\n"),
        format!("{SLOW_PROGRESS}frame=8\nout_time_us=8000000\nprogress=end\n"),
    ] {
        assert!(
            !recording_timeline_matches(6.0, 8.0, 1, None, &progress),
            "{progress:?}"
        );
    }
    assert!(!recording_timeline_matches(
        6.0,
        8.001,
        1,
        None,
        SLOW_PROGRESS
    ));
    assert!(!recording_timeline_matches(
        6.0,
        9.0,
        1,
        None,
        SLOW_PROGRESS
    ));
    assert!(!recording_timeline_matches(
        6.25,
        8.25,
        1,
        None,
        SLOW_PROGRESS
    ));
    assert!(!recording_timeline_matches(
        0.0,
        2.0,
        1,
        None,
        SLOW_PROGRESS
    ));
}

#[test]
fn regular_fps_and_negative_timeline_tolerances_remain_unchanged() {
    for fps in [2, 3, 4, 24, 30, 60] {
        assert!(recording_timeline_matches(6.0, 7.0, fps, None, ""));
        assert!(recording_timeline_matches(6.0, 5.0, fps, None, ""));
        assert!(!recording_timeline_matches(
            6.0,
            8.0,
            fps,
            None,
            SLOW_PROGRESS
        ));
        assert!(!recording_timeline_matches(6.0, 4.999, fps, None, ""));
    }
    assert!(recording_timeline_matches(6.0, 7.0, 1, None, ""));
    assert!(recording_timeline_matches(6.0, 5.0, 1, None, ""));
    assert!(!recording_timeline_matches(
        6.0,
        4.999,
        1,
        None,
        SLOW_PROGRESS
    ));
}
