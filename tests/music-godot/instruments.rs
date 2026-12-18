//! A single reassigned role must change independently, not merely get a new ID.
use anyhow::{ensure, Context, Result};
use beaver_core::{edit_music_source, media::Media};
use beaver_music::{Song, State, PICKUP_FRAMES};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

pub const PATH: &str = "music/split.bmus";

async fn patch(
    media: &Media,
    file: &Path,
    receipt: &Value,
    edits: Value,
) -> Result<(Value, String)> {
    let before = fs::read_to_string(file)?;
    let draft = edit_music_source(&before, edits.clone())?;
    let args = json!({"path":PATH,"patch":{"revision":receipt["revision"],"edits":edits}});
    let reply: Value = serde_json::from_str(&media.call("beaver_music_score", args).await?)?;
    ensure!(
        reply["before"] == receipt["revision"]
            && draft == fs::read_to_string(file)?
            && draft != before,
        "task and draft voice edits differ"
    );
    Ok((reply, draft))
}

fn update(hash: &mut Sha256, block: &[[f32; 2]]) -> Result<()> {
    for sample in block.as_flattened() {
        ensure!(sample.is_finite() && sample.abs() < 1.0, "invalid sample");
        hash.update(sample.to_le_bytes());
    }
    Ok(())
}

pub(super) fn inspect(text: &str) -> Result<Value> {
    let song = Song::compile(text)?;
    let mut report = json!({});
    // Both full arrangements without cues, including the shared tension layer.
    for (name, mode) in [("explore", State::Explore), ("tension", State::Tension)] {
        let mut player = song.player(0, mode);
        let mut hash = Sha256::new();
        let mut samples = [[0.0; 2]; 1024];
        let frames: usize = (0..song.bar_count())
            .map(|i| song.bar_frames(i as u32))
            .sum();
        for at in (0..frames).step_by(samples.len()) {
            let n = (frames - at).min(samples.len());
            player.render(&mut samples[..n]);
            update(&mut hash, &samples[..n])?;
        }
        report[name] = json!({"frames":frames,"sha256":format!("{:x}",hash.finalize())});
    }
    let mut block = vec![[0.0; 2]; PICKUP_FRAMES];
    for event in ["pickup", "step", "combo", "arrival"] {
        let mut bars = vec![];
        for bar in 0..song.bar_count() {
            let wait = song
                .render_effect(event, bar as u32, 1200, &mut block)
                .context("missing cue")?;
            let mut hash = Sha256::new();
            update(&mut hash, &block)?;
            let peak = block
                .as_flattened()
                .iter()
                .map(|s| s.abs())
                .fold(0.0_f32, f32::max);
            ensure!(peak > 0.001, "silent {event}");
            bars.push(json!({"wait":wait,"peak":peak,"sha256":format!("{:x}",hash.finalize())}));
        }
        report[event] = Value::Array(bars);
    }
    Ok(report)
}

pub async fn edit(media: &Media, root: &Path, created: &str, output: &Path) -> Result<()> {
    let file = root.join(PATH);
    let before = fs::read_to_string(&file)?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let (receipt, split) = patch(
        media,
        &file,
        &serde_json::from_str(created)?,
        guide["instrumentExample"]["edits"].clone(),
    )
    .await?;
    let (final_receipt, edited) = patch(
        media,
        &file,
        &receipt,
        json!([
            {"target":"/studio/instruments/3/model","value":"bell"},
            {"target":"/studio/instruments/3/decay","value":160},
            {"target":"/studio/instruments/3/pan","value":35}
        ]),
    )
    .await?;
    let original = inspect(&before)?;
    let isolated = inspect(&split)?;
    let modified = inspect(&edited)?;
    ensure!(original == isolated, "copy changed the sound");
    for name in ["explore", "tension", "pickup", "combo", "arrival"] {
        ensure!(
            original[name] == modified[name],
            "unrelated voice changed: {name}"
        );
    }
    for i in 0..8 {
        let a = &original["step"][i];
        let b = &modified["step"][i];
        ensure!(
            a["wait"] == 0 && b["wait"] == 0 && a["sha256"] != b["sha256"],
            "step did not change"
        );
    }
    fs::write(
        output.join("voice-comparison.json"),
        serde_json::to_vec_pretty(&json!({
            "split":receipt,"tuned":final_receipt,"original":original,"separated":isolated,"modified":modified
        }))?,
    )?;
    Ok(())
}
