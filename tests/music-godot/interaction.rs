//! Build the binding probe with the same draft and tool operations as the editor.
use anyhow::{ensure, Context, Result};
use beaver_core::{edit_music_source, media::Media};
use serde_json::{json, Value};
use std::{fs, path::Path};

pub fn edits() -> Value {
    json!([
        {"addCue":{"event":"spark","voice":"jade","grid":"beat",
            "degrees":[0,2,1],"register":1,"gap":35,"level":68}},
        {"addBinding":{"signal":"danger","state":"tension","section":"clouds","range":[20,90],"cue":"spark"}},
        {"addBinding":{"signal":"safe","state":"explore","section":"porch","range":[35,35],"cue":"pickup"}},
        {"addBinding":{"signal":"health","range":[100,0]}}
    ])
}

pub async fn edit(media: &Media, root: &Path, path: &str, created: &str) -> Result<()> {
    const TOOL: &str = "beaver_music_score";
    let file = root.join(path);
    let draft = edit_music_source(&fs::read_to_string(&file)?, edits())?;
    let initial: Value = serde_json::from_str(created)?;
    let update = json!({"path":path,"patch":{"revision":initial["revision"],"edits":edits()}});
    let receipt: Value = serde_json::from_str(&media.call(TOOL, update).await?)?;
    let before = fs::read_to_string(&file)?;
    ensure!(
        before == draft
            && receipt["before"] == initial["revision"]
            && receipt["revision"] != initial["revision"],
        "draft and task patch differ"
    );
    let patch = |value: Value| {
        json!({"path":path,"patch":{"revision":receipt["revision"],"edits":[
            {"target":"/performance/bindings/0/range/1","value":100},
            {"target":"/performance/bindings/0/cue","value":value}
        ]}})
    };
    ensure!(
        media.call(TOOL, patch(json!("missing"))).await.is_err()
            && fs::read_to_string(&file)? == before,
        "invalid binding was partially written"
    );
    media.call(TOOL, patch(json!("spark"))).await?;
    let after = fs::read_to_string(file)?;
    ensure!(
        after != before && after == before.replacen("[20,90]", "[20,100]", 1),
        "binding patch rewrote the rest of the score"
    );
    Ok(())
}

// Compare the take against public return values, not the diagnostic clock
// sampled before each call. The impact fixture stalls before health on purpose.
fn verify_dispatches(result: &Value, impacts: bool) -> Result<()> {
    let rows: [[u64; 4]; 5] = serde_json::from_value(result["dispatches"].clone())?;
    let slots = if impacts {
        [1, 3, 4, 5, 6]
    } else {
        [0, 1, 2, 3, 4]
    };
    let names = ["danger", "health", "safe", "danger", "safe"];
    let mut prior = 0;
    for (i, [slot, before, actual, after]) in rows.into_iter().enumerate() {
        let input = &result["bindingInputs"][slots[i]];
        // GDScript parses JSON numbers as doubles. This short run is exact.
        let frame = input[0].as_f64().context("missing recorded frame")?;
        ensure!(
            slot == slots[i] as u64
                && input[1]["binding"]["signal"] == names[i]
                && prior <= before
                && frame.fract() == 0.0
                && (before as f64..=after as f64).contains(&frame),
            "invalid input observation: {input} {:?}",
            rows[i]
        );
        let valid = match i {
            0 => actual == 53333 && frame > 26666.0 && frame <= 53333.0,
            3 => actual == 160000 && frame > 133333.0 && frame <= 160000.0,
            _ => frame == actual as f64 && (!impacts || i != 1 || actual > before),
        };
        ensure!(valid, "wrong dispatch frame: {input} {:?}", rows[i]);
        prior = after;
    }
    Ok(())
}

pub fn verify(path: &str, report: &Value, editor: &Value, game: &Value) -> Result<()> {
    let (bar, section) = if path == super::sections::PATH {
        (6, "storm")
    } else {
        (4, "clouds")
    };
    ensure!(
        report[0]["cue"] == "spark"
            && report[0]["intensity"] == json!([20, 100])
            && report[0]["scoreBar"] == bar
            && report[1]["scoreBar"] == 0
            && report[2]["scoreBar"] == 1
            && report[0]["attackFrame"] == 106666
            && report[1]["attackFrame"] == 101866
            && report[2]["intensity"] == json!([100, 0]),
        "incorrect binding rehearsal: {report}"
    );
    let impacts = path == super::impact::PATH;
    for result in [editor, game] {
        verify_dispatches(result, impacts)?;
        if impacts {
            let inputs = &result["bindingInputs"];
            ensure!(
                result["engine"] == "beaver.clock/4"
                    && inputs[0][1]["strike"] == json!({"event":"step","force":0.25,"pan":-0.75})
                    && inputs[2][1]["strike"] == json!({"event":"step","force":1.0,"pan":0.75}),
                "missing per-hit controls: {inputs}"
            );
        }
        ensure!(
            result["quantized"] == json!([53333, 160000])
                && result["bars"]
                    == json!([
                        [0, 0, 0, "porch"],
                        [106666, 1, bar, section],
                        [213333, 2, 0, "porch"]
                    ])
                && result["recordedEvents"] == (if impacts { 7 } else { 5 })
                && result["output"]["rejected"] == (if impacts { 7 } else { 3 })
                && result["replayOutput"]["rejected"] == (if impacts { 2 } else { 1 }),
            "incomplete binding exercise: {result}"
        );
    }
    Ok(())
}
