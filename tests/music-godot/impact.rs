//! Change two existing events without rewriting gameplay bindings. Trigger
//! the quantized contact in the autoload, the immediate one in both digests.
use anyhow::{ensure, Result};
use beaver_core::{edit_music_source, media::Media};
use beaver_music::{Song, PICKUP_FRAMES};
use serde_json::{json, Value};
use std::{fs, path::Path};

pub const PATH: &str = "music/impact.bmus";

fn compare(first: &str, last: &str) -> Result<Value> {
    let original = super::instruments::inspect(first)?;
    let changed = super::instruments::inspect(last)?;
    for name in ["explore", "tension", "pickup", "combo", "arrival"] {
        ensure!(
            original[name] == changed[name],
            "unrelated output changed: {name}"
        );
    }
    let song = Song::compile(last)?;
    let before = Song::compile(first)?;
    let mut cup = vec![[0.; 2]; PICKUP_FRAMES];
    let mut old = cup.clone();
    let mut reference = None;
    for bar in 0..8 {
        let a = &original["step"][bar];
        let b = &changed["step"][bar];
        ensure!(a["wait"] == 0 && b["wait"] == 0 && a["sha256"] != b["sha256"]);
        ensure!(b["sha256"] == changed["step"][0]["sha256"]);
        let onset = song.render_effect("spark", bar as u32, 1200, &mut cup);
        ensure!(
            onset.is_some() && onset == before.render_effect("spark", bar as u32, 1200, &mut old)
        );
        ensure!(old != cup && cup[1..48].iter().flatten().any(|v| v.abs() > 0.0001));
        ensure!(reference.get_or_insert_with(|| cup.clone()) == &cup);
    }
    let prior: Value = serde_json::from_str(first)?;
    let after: Value = serde_json::from_str(last)?;
    ensure!(prior["performance"]["bindings"] == after["performance"]["bindings"]);
    Ok(json!({"before":original,"after":changed,"fixedContactBars":8}))
}

pub async fn edit(media: &Media, root: &Path, output: &Path) -> Result<()> {
    let file = root.join(PATH);
    let first = fs::read_to_string(&file)?;
    fs::write(output.join("before.bmus"), &first)?;
    let guide = media.call("beaver_music_guide", json!({})).await?;
    let edits = serde_json::from_str::<Value>(&guide)?["impactExample"]["edits"].take();
    let call = |args| media.call("beaver_music_score", args);
    let mut head: Value = serde_json::from_str(&call(json!({"path":PATH})).await?)?;
    let mut receipts = vec![];
    let mut current = first.clone();
    for actions in [
        edits,
        json!([{"target":"/performance/cues/0/impact","value":"metal"}]),
        json!([{"replaceCue":{"event":"spark","grid":"beat","level":68,"impact":"ceramic",
            "hz":420,"hardness":65,"position":23,"decay":115,"pan":0}}]),
    ] {
        let draft = edit_music_source(&current, actions.clone())?;
        let request = json!({"path":PATH,"patch":{"revision":head["revision"],"edits":actions}});
        let receipt: Value = serde_json::from_str(&call(request).await?)?;
        current = fs::read_to_string(&file)?;
        ensure!(
            current == draft
                && head["revision"] == receipt["before"]
                && head["revision"] != receipt["revision"]
        );
        receipts.push(receipt.clone());
        head = receipt;
    }
    let proof = json!({"guideBytes":guide.len(),"receipts":receipts,"comparison":compare(&first,&current)?});
    fs::write(
        output.join("impact-comparison.json"),
        serde_json::to_vec_pretty(&proof)?,
    )?;
    Ok(())
}
