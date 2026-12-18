//! A developer replay of the two approved text-task outputs, never a new
//! model request. The only external inputs are two pinned, bounded texts.
use anyhow::{ensure, Context, Result};
use beaver_core::{
    documents, files::Files, media::Media, store::Store, task_actions, task_resources,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, io::Read, path::Path};

pub const START: &str = "music/passage.bmus";
const BEFORE: &str = "118f184e1ba3349043cdbf3272baafa3391923570f4bb8d17e876ab74d2367cf";
const AFTER: &str = "161bef6acb2b0505c7b4b2dfe17c857710bcc554f576700816ec620d38a3b166";

fn snapshot(blobs: &Path, revision: &str) -> Result<String> {
    let path = blobs.join(revision);
    ensure!(
        fs::symlink_metadata(&path)?.is_file(),
        "not a regular score"
    );
    let mut bytes = vec![];
    fs::File::open(path)?.take(1824).read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() == 1823 && format!("{:x}", Sha256::digest(&bytes)) == revision,
        "wrong task snapshot: {revision}"
    );
    let text = String::from_utf8(bytes)?;
    beaver_music::Song::compile(&text)?;
    Ok(text)
}

pub async fn restore(
    store: &mut Store,
    files: &Files,
    project: &Value,
    output: &Path,
    blobs: &Path,
    media: &Media,
) -> Result<Vec<u8>> {
    let id = project["id"].as_str().context("missing project")?;
    let before = snapshot(blobs, BEFORE)?;
    let after = snapshot(blobs, AFTER)?;
    // Reconstruct just a document change in a new contract project. Do not
    // open the historical database or merge a task from another project.
    documents::save_document(store, files, id, START, &before, None)?;
    let edit = documents::save_document(store, files, id, START, &after, Some(BEFORE))?;
    let task_id = edit["id"].as_str().context("missing edit")?;
    task_actions::rollback(store, files, task_id, vec![])?;
    let task: Value = store.get("task", task_id)?.context("missing rollback")?;
    ensure!(task["status"] == "rolledBack");
    let pair = task_resources::music_comparison(files, &task, START)?;
    ensure!(pair["before"]["text"] == before && pair["after"]["text"] == after);
    let copy = pair["after"]["text"]
        .as_str()
        .context("missing task result")?;
    let other = super::delivery::OTHER;
    let saved = documents::save_document(store, files, id, other, copy, None)?;
    ensure!(saved["changes"][0]["after"] == AFTER);
    let report: Value = serde_json::from_str(
        &media
            .call("beaver_music_check", json!({"path":other}))
            .await?,
    )?;
    ensure!(report["revision"] == AFTER && report["report"]["warnings"] == json!([]));
    fs::write(
        output.join("comparison.json"),
        serde_json::to_vec_pretty(&pair)?,
    )?;
    fs::write(
        output.join("second-quality.json"),
        serde_json::to_vec_pretty(&report)?,
    )?;
    Ok(after.into_bytes())
}

pub fn verify(host: &Value, quality: &Value) -> Result<()> {
    ensure!(quality["revision"] == BEFORE && host["secondSha256"] == AFTER);
    for (run, path, revision) in [
        (host, "res://music/passage.bmus", BEFORE),
        (&host["second"], "res://music/second.bmus", AFTER),
    ] {
        let output = &run["output"];
        let replay = &run["replayOutput"];
        ensure!(
            run["score"] == path
                && run["sha256"] == revision
                && output["loadedPath"] == path
                && output["loadedSha256"] == revision
        );
        ensure!(
            run["states"] == json!([["explore", 0], ["tension", 548571], ["explore", 685714]])
                && run["sections"] == json!([["Harbor", 0], ["OpenSea", 548571]])
                && run["beats"] == host["beats"]
                && run["bars"] == host["bars"]
                && run["recordedEvents"] == 3
                && run["replayedBeats"] == 21
        );
        for pass in [output, replay] {
            ensure!(
                pass["driver"] == "Dummy"
                    && pass["skips"] == 0
                    && pass["rejected"] == 0
                    && pass["peak"].as_f64().is_some_and(|p| p > 0.01 && p < 1.0),
                "invalid generator output for {path}: {pass}"
            );
        }
        // MixLevels reports post-fader signal peaks, not the fader gains.
        ensure!(
            ["music", "ambience", "effects"]
                .iter()
                .all(|&bus| output["mix"][bus].as_f64().is_some_and(|p| p > 0.0))
                && replay["takeFrames"] == output["frames"]
                && replay["peak"] == output["peak"]
                && replay["mix"] == output["mix"],
            "missing bus signal or different replay for {path}: {output} / {replay}"
        );
    }
    Ok(())
}
