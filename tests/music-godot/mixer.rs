//! A measured transition from a dry score to wind/rain, then a quantized
//! alert, overlapping feedback, release, and a muted final pickup.
use anyhow::{ensure, Context, Result};
use beaver_core::media::Media;
use serde_json::{json, Value};
use std::{fs, path::Path};

pub fn score() -> Result<Value> {
    let mut score: Value = serde_json::from_str(include_str!("../../resources/music/rain.bmus"))?;
    score["performance"]["mixer"] =
        json!({"music":80,"ambience":0,"effects":75,"duck":30,"recover":200});
    score["performance"]["bindings"] = json!([
        {"signal":"shelter","range":[0,100],"target":"ambience"},
        {"signal":"feedback","range":[100,0],"target":"effects"}
    ]);
    Ok(score)
}

pub async fn edit(media: &Media, root: &Path, path: &str, created: &str) -> Result<()> {
    let before = fs::read_to_string(root.join(path))?;
    let revision = &serde_json::from_str::<Value>(created)?["revision"];
    let patch = |recover| {
        json!({"path":path,"patch":{"revision":revision,"edits":[
            {"target":"/performance/mixer/duck","value":60},
            {"target":"/performance/mixer/recover","value":recover}
        ]}})
    };
    ensure!(
        media.call("beaver_music_score", patch(49)).await.is_err()
            && fs::read_to_string(root.join(path))? == before,
        "invalid mixer patch partially applied"
    );
    media.call("beaver_music_score", patch(200)).await?;
    let after = fs::read_to_string(root.join(path))?;
    ensure!(
        after != before && after == before.replacen(r#""duck":30"#, r#""duck":60"#, 1),
        "unrelated score edits"
    );
    Ok(())
}

pub fn verify(report: &Value, host: &Value) -> Result<()> {
    let targets = &report["bindings"];
    let cues = report["cues"].as_array().context("missing cue report")?;
    ensure!(
        targets[0]["target"] == "ambience"
            && targets[0]["intensity"] == json!([0, 100])
            && targets[1]["target"] == "effects"
            && targets[1]["intensity"] == json!([100, 0])
            && report["mix"]["ambience"].as_f64() == Some(0.0)
            && cues.len() == 4
            && cues.iter().all(|c| {
                c["effectsResponseFrame"]
                    .as_u64()
                    .zip(c["attackFrame"].as_u64())
                    .is_some_and(|(at, attack)| at > attack)
                    && c["effectsRms"].as_f64().is_some_and(|v| v > 0.0)
            }),
        "incomplete mixer rehearsal: {report}"
    );
    let mix = &host["output"]["mix"];
    ensure!(
        host["levels"].as_array().is_some_and(|v| v.len() == 9)
            && host["quantized"] == json!([106666])
            && host["recordedEvents"] == 8
            && host["output"]["rejected"] == 3
            && host["replayOutput"]["rejected"] == 1
            && &host["replayOutput"]["mix"] == mix
            && mix["maxDuck"]
                .as_f64()
                .is_some_and(|v| (v - 0.45).abs() < 1e-6)
            && mix["currentDuck"].as_f64() == Some(0.0)
            && ["music", "ambience", "effects"]
                .iter()
                .all(|&key| mix[key].as_f64().is_some_and(|n| n > 0.0)),
        "incomplete mixer host: {host}"
    );
    Ok(())
}
