//! Author a new jump layout via the actual score tool, not a hand-written
//! destination score. Compare old, re-scored and renamed input streams.
use super::tracks::render;
use anyhow::{ensure, Result};
use beaver_core::{edit_music_source, media::Media};
use beaver_music::{Action, Dispatch, Session, Song, State};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

pub const PATH: &str = "music/sections.bmus";

fn replay(raw: &str, bar: u32, name: &str) -> Result<Value> {
    let mut session = Session::replay(raw)?;
    let mut hash = Sha256::new();
    let mut timeline = Vec::new();
    for chunk in vec![[0.; 2]; 230501].chunks_mut(997) {
        let written = session.render(chunk, |b| {
            if b.beat == 0 {
                timeline.push((b.frame, b.score_bar))
            }
        });
        ensure!(written == chunk.len());
        for sample in chunk.as_flattened() {
            hash.update(sample.to_le_bytes());
        }
    }
    ensure!(timeline == [(0, 0), (106666, bar), (213333, 0)] && session.section(bar) == Some(name));
    Ok(json!({"section":name,"timeline":timeline,"sha256":format!("{:x}",hash.finalize())}))
}

fn rehearse(base: &str, moved: &str, final_score: &str) -> Result<Value> {
    let mut session = Session::live(base)?;
    let mut data = vec![[0.; 2]; 230501];
    session.render(&mut data[..33777], |_| {});
    let send = |signal: &str| {
        Action::Binding(Dispatch {
            signal: signal.to_owned(),
            value: 0.75,
        })
    };
    ensure!(session.input(send("danger")) == Some(53333));
    session.render(&mut data[33777..150017], |_| {});
    ensure!(session.input(send("safe")) == Some(150017));
    session.render(&mut data[150017..], |_| {});
    let raw = session.snapshot()?;
    let changed = replay(&Session::rescore(&raw, moved)?, 6, "clouds")?;
    let renamed = replay(&Session::rescore(&raw, final_score)?, 6, "storm")?;
    let old = replay(&raw, 4, "clouds")?;
    let mut hash = Sha256::new();
    for sample in data.as_flattened() {
        hash.update(sample.to_le_bytes());
    }
    ensure!(old["sha256"] == format!("{:x}", hash.finalize()));
    ensure!(changed["sha256"] != old["sha256"] && changed["sha256"] == renamed["sha256"]);
    Ok(json!({"original":old,"moved":changed,"renamed":renamed}))
}

fn layer(text: &str) -> Result<Value> {
    let mut data: Value = serde_json::from_str(text)?;
    let program = &mut data["performance"];
    ensure!(
        program["bindings"][0]["section"] == "storm" && program["tracks"][3]["section"] == "storm"
    );
    program["tracks"].as_array_mut().unwrap().pop();
    let full = Song::compile(text)?;
    let rest = Song::compile(&data.to_string())?;
    let mut differences = Vec::new();
    for state in [State::Explore, State::Tension] {
        let mut a = full.player(0, state);
        let mut b = rest.player(0, state);
        for i in 0..8 {
            let frames = full.bar_frames(i);
            let row = render(&mut a, frames, 733)?;
            let other = render(&mut b, frames, 1024)?;
            let changed = row["sha256"] != other["sha256"];
            ensure!(changed == (state == State::Tension && i >= 6));
            if changed {
                differences.push(row);
            }
        }
    }
    Ok(json!(differences))
}

pub async fn edit(media: &Media, root: &Path, output: &Path) -> Result<()> {
    let file = root.join(PATH);
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let call = |args| media.call("beaver_music_score", args);
    let mut head: Value = serde_json::from_str(&call(json!({"path":PATH})).await?)?;
    let mut versions = vec![];
    let mut receipts = vec![];
    for edits in [
        guide["trackExample"]["edits"].clone(),
        json!([{"splitSection":{"name":"clouds","firstBars":2,"newName":"outro","allowChange":true}}]),
        json!([{"mergeSections":{"left":"clouds","right":"outro","allowChange":true}}]),
        json!([{"resizeSections":{"left":"courtyard","right":"clouds","firstBars":4,"allowChange":true}}]),
        guide["sectionExample"]["edits"].clone(),
    ] {
        let draft = edit_music_source(&fs::read_to_string(&file)?, edits.clone())?;
        let patch = json!({"path":PATH,"patch":{"revision":head["revision"],"edits":edits}});
        let receipt: Value = serde_json::from_str(&call(patch).await?)?;
        ensure!(receipt["before"] == head["revision"] && receipt["revision"] != head["revision"]);
        ensure!(fs::read_to_string(&file)? == draft);
        receipts.push(receipt.clone());
        versions.push(draft);
        head = receipt;
    }
    ensure!(versions[0] == versions[2]);
    let proof = json!({"receipts":receipts,"replay":rehearse(&versions[0],&versions[3],&versions[4])?,
        "trackDiff":layer(&versions[4])?});
    fs::write(
        output.join("section-comparison.json"),
        serde_json::to_vec_pretty(&proof)?,
    )?;
    Ok(())
}
