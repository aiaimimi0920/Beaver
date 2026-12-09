use super::{encode, recording_timeline_matches};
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

const SLOW_PROGRESS: &str =
    "frame=8\nout_time_us=8000000\ndup_frames=0\ndrop_frames=0\nprogress=end\n";

#[test]
fn one_fps_timeline_allows_only_exact_movie_maker_boundaries() {
    assert!(recording_timeline_matches(6.0, 8.0, 1, SLOW_PROGRESS));
    assert!(recording_timeline_matches(
        6.0,
        8.0,
        1,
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
            !recording_timeline_matches(6.0, 8.0, 1, &progress),
            "{progress:?}"
        );
    }
    assert!(!recording_timeline_matches(6.0, 8.001, 1, SLOW_PROGRESS));
    assert!(!recording_timeline_matches(6.0, 9.0, 1, SLOW_PROGRESS));
    assert!(!recording_timeline_matches(6.25, 8.25, 1, SLOW_PROGRESS));
    assert!(!recording_timeline_matches(0.0, 2.0, 1, SLOW_PROGRESS));
}

#[test]
fn regular_fps_and_negative_timeline_tolerances_remain_unchanged() {
    for fps in [2, 3, 4, 24, 30, 60] {
        assert!(recording_timeline_matches(6.0, 7.0, fps, ""));
        assert!(recording_timeline_matches(6.0, 5.0, fps, ""));
        assert!(!recording_timeline_matches(6.0, 8.0, fps, SLOW_PROGRESS));
        assert!(!recording_timeline_matches(6.0, 4.999, fps, ""));
    }
    assert!(recording_timeline_matches(6.0, 7.0, 1, ""));
    assert!(recording_timeline_matches(6.0, 5.0, 1, ""));
    assert!(!recording_timeline_matches(6.0, 4.999, 1, SLOW_PROGRESS));
}
