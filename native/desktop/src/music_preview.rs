//! A transient, path-free preview bridge. PCM must never enter the business call log.
use beaver_music::{Song, State, PICKUP_FRAMES};
use serde::Deserialize;
use tokio::sync::Semaphore;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Part {
    Explore,
    Tension,
    Pickup,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Example {
    Harbor,
    Rain,
}

#[tauri::command]
pub(crate) fn beaver_music_example(example: Example) -> &'static str {
    match example {
        Example::Harbor => include_str!("../../../resources/music/harbor.bmus"),
        Example::Rain => include_str!("../../../resources/music/rain.bmus"),
    }
}

#[tauri::command]
pub(crate) async fn beaver_music_check(
    source: String,
    replay: bool,
) -> Result<beaver_core::music_quality::Inspection, String> {
    beaver_core::music_quality::check_source(source, replay)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub(crate) async fn beaver_music_edit(
    source: String,
    edits: serde_json::Value,
) -> Result<tauri::ipc::Response, String> {
    preview(move || Ok(beaver_core::edit_music_source(&source, edits)?.into_bytes())).await
}

#[tauri::command]
pub(crate) async fn beaver_music_rescore(
    take: String,
    source: String,
) -> Result<tauri::ipc::Response, String> {
    // No session slot, playback mutex, project access or persistence.
    preview(move || Ok(beaver_music::Session::rescore(&take, &source)?.into_bytes())).await
}

#[tauri::command]
pub(crate) async fn beaver_music_render(
    source: String,
    bar: u32,
    part: Part,
) -> Result<tauri::ipc::Response, String> {
    preview(move || render(&source, bar, part)).await
}

#[tauri::command]
pub(crate) async fn beaver_music_event(
    source: String,
    bar: u32,
    offset: u32,
    name: String,
) -> Result<tauri::ipc::Response, String> {
    preview(move || event(&source, bar, offset as usize, &name)).await
}

pub(super) async fn preview(
    work: impl FnOnce() -> anyhow::Result<Vec<u8>> + Send + 'static,
) -> Result<tauri::ipc::Response, String> {
    static SLOTS: Semaphore = Semaphore::const_new(4);
    let permit = SLOTS.try_acquire().map_err(|_| "同时试听数量过多")?;
    tauri::async_runtime::spawn_blocking(move || {
        let _permit = permit;
        work()
            .map(tauri::ipc::Response::new)
            .map_err(|e| e.to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

fn event(source: &str, bar: u32, offset: usize, name: &str) -> anyhow::Result<Vec<u8>> {
    anyhow::ensure!((1..=24).contains(&name.len()), "事件名称无效");
    let song = Song::compile(source)?;
    let mut frames = vec![[0.0; 2]; PICKUP_FRAMES];
    let wait = song
        .render_effect(name, bar, offset, &mut frames)
        .ok_or_else(|| anyhow::anyhow!("事件未定义或时间超出小节"))?;
    Ok(encode(frames, &(wait as u32).to_le_bytes()))
}

fn render(source: &str, bar: u32, part: Part) -> anyhow::Result<Vec<u8>> {
    let song = Song::compile(source)?;
    let mut frames = match part {
        Part::Pickup => vec![[0.0; 2]; PICKUP_FRAMES],
        _ => vec![[0.0; 2]; song.bar_frames(bar)],
    };
    match part {
        Part::Pickup => song.render_pickup(bar, 0, &mut frames),
        Part::Explore => song.player(bar, State::Explore).render(&mut frames),
        Part::Tension => song.player(bar, State::Tension).render(&mut frames),
    }
    Ok(encode(frames, &[]))
}

pub(super) fn encode(frames: Vec<[f32; 2]>, prefix: &[u8]) -> Vec<u8> {
    // One bounded stereo block, 48 kHz signed 16-bit little endian. No file header.
    let mut bytes = Vec::with_capacity(prefix.len() + frames.len() * 4);
    bytes.extend_from_slice(prefix);
    for frame in frames {
        for sample in frame {
            bytes.extend_from_slice(&((sample * i16::MAX as f32).round() as i16).to_le_bytes());
        }
    }
    bytes
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn newly_designed_cue_can_be_auditioned_before_saving() -> anyhow::Result<()> {
        let source = beaver_music_example(Example::Rain);
        assert!(event(source, 0, 100, "spark").is_err());
        let draft = beaver_core::edit_music_source(
            source,
            serde_json::json!([
                {"addCue":{"event":"spark","voice":"jade","degrees":[0,2,1],
                    "grid":"now","gap":35,"register":1,"level":68}},
                {"addBinding":{"signal":"reward","cue":"spark"}}
            ]),
        )?;
        let played = event(&draft, 0, 100, "spark")?;
        assert_eq!(played[..4], [0; 4]);
        assert!(played[4..].iter().any(|b| *b != 0));
        let later = beaver_core::edit_music_source(
            &draft,
            serde_json::json!([
                {"target":"/performance/cues/3/grid","value":"beat"}
            ]),
        )?;
        let quantized = event(&later, 0, 100, "spark")?;
        assert_eq!(quantized[..4], 26566_u32.to_le_bytes());
        assert_eq!(quantized[4..], played[4..]);
        Ok(())
    }

    #[test]
    fn named_effect_has_bounded_delay_and_uses_attack_chord() -> anyhow::Result<()> {
        let score = beaver_music_example(Example::Rain);
        let next = event(score, 0, 90000, "arrival")?;
        assert_eq!(next.len(), 4 + 4 * PICKUP_FRAMES);
        assert_eq!(&next[..4], &16666_u32.to_le_bytes());
        assert_eq!(next[4..], event(score, 1, 0, "arrival")?[4..]);
        assert_ne!(next[4..], event(score, 0, 0, "arrival")?[4..]);
        assert_eq!(event(score, 0, 123, "step")?[..4], [0; 4]);
        assert!(event(score, 0, 106666, "arrival").is_err());
        assert!(event(score, 0, 7, "unknown").is_err());
        Ok(())
    }

    #[test]
    fn preview_uses_the_same_signal_as_streaming_and_rejects_bad_scores() -> anyhow::Result<()> {
        let source = beaver_music_example(Example::Harbor);
        let song = Song::compile(source)?;
        let mut player = song.player(0, State::Explore);
        let mut block = vec![[0.0; 2]; song.bar_frames(0)];
        player.render(&mut block);
        player.request(State::Tension);
        block.resize(song.bar_frames(1), [0.0; 2]);
        player.render(&mut block);
        let bytes = render(source, 1, Part::Tension)?;
        assert_eq!(bytes.len(), block.len() * 4);
        for (pair, value) in bytes.chunks_exact(2).zip(block.into_iter().flatten()) {
            assert!(
                (i16::from_le_bytes([pair[0], pair[1]]) as f32 / 32767.0 - value).abs()
                    <= 1.0 / 32767.0
            );
        }
        assert_eq!(render(source, 1, Part::Pickup)?.len(), PICKUP_FRAMES * 4);
        assert!(render("RIFF", 0, Part::Explore).is_err());
        Ok(())
    }

    #[test]
    fn studio_preview_preserves_weather_across_independent_bar_requests() -> anyhow::Result<()> {
        let source = beaver_music_example(Example::Rain);
        let song = Song::compile(source)?;
        let mut player = song.player(0, State::Explore);
        let mut first = vec![[0.0; 2]; song.bar_frames(0)];
        player.render(&mut first);
        let mut next = vec![[0.0; 2]; 1024];
        player.render(&mut next);
        let bytes = render(source, 1, Part::Explore)?;
        for (pair, value) in bytes.chunks_exact(2).zip(next.into_iter().flatten()) {
            assert_eq!(
                i16::from_le_bytes([pair[0], pair[1]]),
                (value * 32767.0).round() as i16
            );
        }
        Ok(())
    }
}
