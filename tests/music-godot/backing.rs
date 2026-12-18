//! Exercise the model's actual guide operation and the editor against the
//! same bytes, then hand the result to both installed hosts.
use super::tracks::render;
use anyhow::{ensure, Result};
use beaver_core::{edit_music_source, media::Media};
use beaver_music::{Song, State};
use serde_json::{json, Value};
use std::{fs, path::Path};

pub const PATH: &str = "music/backing.bmus";

fn compare(original: &str, edited: &str) -> Result<Value> {
    let full = edit_music_source(
        original,
        json!([{"addBacking":{
            "explore":{"pad":100,"bass":100,"pluck":100},
            "tension":{"pad":100,"bass":100,"pluck":100,"drums":100}
        }}]),
    )?;
    let mut quiet: Value = serde_json::from_str(edited)?;
    quiet["performance"]["backing"]["tension"] = json!({"pad":0,"bass":0,"pluck":0,"drums":0});
    let mut sparse = quiet.clone();
    sparse["performance"]["tracks"] = json!([]);
    let mut bed = sparse.clone();
    bed["studio"]["rain"] = json!(0);
    bed["studio"]["wind"] = json!(0);
    let mut rest = bed.clone();
    rest["bars"][0]["melody"] = json!([]);
    let mut rows = vec![];
    for mode in [State::Explore, State::Tension] {
        let digest = |src: &str, block| -> Result<Value> {
            let song = Song::compile(src)?;
            let row = render(&mut song.player(0, mode), song.bar_frames(0), block)?;
            Ok(row["sha256"].clone())
        };
        let old = digest(original, 733)?;
        let explicit = digest(&full, 1024)?;
        let current = digest(edited, 4800)?;
        let muted = digest(&quiet.to_string(), 733)?;
        let no_tracks = digest(&sparse.to_string(), 1024)?;
        let melody = digest(&bed.to_string(), 1024)?;
        let silent = digest(&rest.to_string(), 733)?;
        ensure!(old == explicit && old != current);
        ensure!((current == muted) == (mode == State::Explore));
        ensure!(muted != no_tracks && no_tracks != melody && melody != silent);
        let song = Song::compile(&rest.to_string())?;
        let mut out = vec![[1.; 2]; song.bar_frames(0)];
        song.player(0, mode).render(&mut out);
        ensure!(out.iter().all(|f| *f == [0.; 2]));
        rows.push(
            json!({"mode":mode,"old":old,"full":explicit,"authored":current,
            "muted":muted,"noTracks":no_tracks,"leadOnly":melody,"silence":silent}),
        );
    }
    Ok(json!(rows))
}

pub async fn edit(media: &Media, root: &Path, output: &Path) -> Result<()> {
    let path = root.join(PATH);
    let original = fs::read_to_string(&path)?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let edits = guide["backingExample"]["edits"].clone();
    let draft = edit_music_source(&original, edits.clone())?;
    let start: Value = serde_json::from_str(
        &media
            .call("beaver_music_score", json!({"path":PATH}))
            .await?,
    )?;
    let patch = json!({"path":PATH,"patch":{"revision":start["revision"],"edits":edits}});
    let receipt: Value = serde_json::from_str(&media.call("beaver_music_score", patch).await?)?;
    ensure!(
        receipt["before"] == start["revision"]
            && receipt["updated"] == json!(["/performance/backing"])
    );
    ensure!(fs::read_to_string(path)? == draft);
    ensure!(edit_music_source(&draft, json!([{"removeBacking":true}]))? == original);
    let proof = json!({"receipt":receipt,"firstBar":compare(&original,&draft)?});
    fs::write(
        output.join("backing-comparison.json"),
        serde_json::to_vec_pretty(&proof)?,
    )?;
    Ok(())
}
