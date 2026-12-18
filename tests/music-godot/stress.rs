//! Same full-load score for the core timer and the two real Godot hosts.
use anyhow::Result;
use beaver_music::MAX_CUES;
use serde_json::{json, Value};

pub fn use_impacts(score: &mut Value) {
    for i in 0..MAX_CUES {
        let event = if i == 0 {
            "step".into()
        } else {
            format!("tone{i}")
        };
        score["performance"]["cues"][i] = json!({
            "event":event,"impact":"metal","grid":"now","hz":300+211*i,
            "hardness":100,"position":17,"decay":500,"pan":0,"level":80
        });
    }
}

pub fn score(timbres: bool) -> Result<Value> {
    let mut score: Value = serde_json::from_str(include_str!("../../resources/music/rain.bmus"))?;
    let track = json!({"voice":"silk","section":"all","layer":"both","variation":"stream",
        "pulses":8,"rotation":0,"length":4,"degrees":[0,1,2],"register":0,"level":20});
    score["performance"]["tracks"] = json!(vec![track; 6]);
    score["performance"]["intensity"] = json!(100);
    let mut step = score["performance"]["cues"][0].clone();
    step["gap"] = json!(0);
    let cues: Vec<_> = (0..MAX_CUES)
        .map(|i| {
            let mut effect = step.clone();
            if i > 0 {
                effect["event"] = json!(format!("tone{i}"));
                effect["gap"] = json!(i * 3);
                effect["register"] = json!(i % 3);
                effect["degrees"] = json!([i % 3, (i + 1) % 3, (i + 2) % 3]);
            }
            effect
        })
        .collect();
    score["performance"]["cues"] = json!(cues);
    if timbres {
        // Different dispersions and damping. No two cues reuse the same
        // physical instrument, even where notes and attacks coincide.
        for i in 0..MAX_CUES {
            let mut voice = score["studio"]["instruments"][i % 2].clone();
            let id = format!("body{i}");
            voice["id"] = json!(id);
            voice["position"] = json!(9 + i * 11);
            voice["material"] = json!(i * 13);
            voice["decay"] = json!(240 + i * 90);
            score["studio"]["instruments"]
                .as_array_mut()
                .unwrap()
                .push(voice);
            score["performance"]["cues"][i]["voice"] = json!(id);
            if i < 6 {
                score["performance"]["tracks"][i]["voice"] = json!(id);
            }
        }
    }
    score["studio"]["wind"] = json!(100);
    score["studio"]["rain"] = json!(100);
    score["studio"]["room"] = json!({"size":1,"mix":100,"damping":40});
    Ok(score)
}
