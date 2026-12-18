//! Compare the actual rendered music. The new layer must be audible only at
//! the intersection of its score section and the active arrangement.
use anyhow::{ensure, Result};
use beaver_core::{edit_music_source, media::Media};
use beaver_music::{Dispatch, Player, Song, State};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

pub const PATH: &str = "music/tracks.bmus";

pub(super) fn render(player: &mut Player, frames: usize, block: usize) -> Result<Value> {
    let mut hash = Sha256::new();
    let mut beats = vec![];
    let mut data = vec![[0.0; 2]; block];
    for offset in (0..frames).step_by(block) {
        let out = &mut data[..block.min(frames - offset)];
        player.render_events(out, |b| beats.push(b));
        for sample in out.as_flattened() {
            ensure!(
                sample.is_finite() && sample.abs() < 1.0,
                "non-finite or clipped"
            );
            hash.update(sample.to_le_bytes());
        }
    }
    ensure!(beats.len() == 4 && beats[0].beat == 0);
    let beat = beats[0];
    ensure!(beats
        .iter()
        .all(|b| b.score_bar == beat.score_bar && b.state == beat.state));
    Ok(
        json!({"bar":beat.bar,"frame":beat.frame,"scoreBar":beat.score_bar,
        "state":beat.state,"section":player.section(beat.score_bar),"frames":frames,
        "sha256":format!("{:x}",hash.finalize())}),
    )
}

fn compare(before: &str, after: &str, jump: bool) -> Result<Value> {
    let (a, b) = (Song::compile(before)?, Song::compile(after)?);
    let (mut original, mut new) = (a.player(0, State::Explore), b.player(0, State::Explore));
    let mut rows = vec![];
    let mut changed = vec![];
    for i in 0..if jump { 3 } else { 17 } {
        if jump && i > 0 {
            let input = Dispatch {
                signal: if i == 1 { "danger" } else { "safe" }.to_owned(),
                value: 0.75,
            };
            ensure!(original.dispatch(&input).is_some() && new.dispatch(&input).is_some());
        }
        if !jump && (i == 8 || i == 16) {
            let state = if i == 8 {
                State::Tension
            } else {
                State::Explore
            };
            original.request(state);
            new.request(state);
        }
        let frames = a.bar_frames(i);
        let left = render(&mut original, frames, 733)?;
        let mut right = render(&mut new, frames, 1024)?;
        let old = &left["sha256"];
        let enabled = right["section"] == "clouds" && right["state"] == "tension";
        ensure!(
            left["frame"] == right["frame"]
                && left["state"] == right["state"]
                && left["scoreBar"] == right["scoreBar"]
                && left["section"] == right["section"]
                && (old != &right["sha256"]) == enabled,
            "unexpected track change at {i}"
        );
        if enabled {
            changed.push(i);
        }
        right["before"] = old.clone();
        rows.push(right);
    }
    if jump {
        ensure!(changed == [1] && rows[1]["scoreBar"] == 4 && rows[2]["scoreBar"] == 0);
    } else {
        ensure!(changed == [12, 13, 14, 15]);
    }
    Ok(json!({"changedZeroBased":changed,"bars":rows}))
}

pub async fn edit(media: &Media, root: &Path, output: &Path) -> Result<()> {
    let call = |args| media.call("beaver_music_score", args);
    let file = root.join(PATH);
    let base = fs::read_to_string(&file)?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let edits = &guide["trackExample"]["edits"];
    let original: Value = serde_json::from_str(&call(json!({"path":PATH})).await?)?;
    let draft = edit_music_source(&base, edits.clone())?;
    let task: Value = serde_json::from_str(
        &call(json!({
            "path":PATH,"patch":{"revision":original["revision"],"edits":edits}
        }))
        .await?,
    )?;
    ensure!(
        fs::read_to_string(&file)? == draft
            && task["before"] == original["revision"]
            && task["updated"] == json!(["/performance/tracks"])
    );
    let restored = edit_music_source(
        &draft,
        json!([{"removeTrack":{"index":3,"expected":edits[0]["addTrack"]}}]),
    )?;
    ensure!(restored == base);
    let proof = json!({"receipt":task,"cycles":compare(&base,&draft,false)?,
        "dispatch":compare(&base,&draft,true)?});
    fs::write(
        output.join("track-comparison.json"),
        serde_json::to_vec_pretty(&proof)?,
    )?;
    Ok(())
}
