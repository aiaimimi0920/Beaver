//! Compare only the validated rules actually in the PCK. Neither the file
//! name nor a match is evidence of authorship, licensing or right to publish.
use super::digest;
use anyhow::{ensure, Context, Result};
use beaver_music::Song;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::BTreeMap;

const NOTES: &str = include_str!("../../../resources/music/SOURCES.txt");
const PRESETS: [(&str, &str); 2] = [
    (
        "harbor",
        include_str!("../../../resources/music/harbor.bmus"),
    ),
    ("rain", include_str!("../../../resources/music/rain.bmus")),
];

pub(super) fn check_notes(text: &str) -> Result<()> {
    ensure!(text.contains(NOTES), "发行声明缺少匹配的音乐来源说明");
    for (name, data) in [
        ("player.gd", super::super::SCRIPT),
        ("beaver_music.gdextension", super::super::MANIFEST),
    ] {
        let line = format!("{}  resources/music/godot/{name}", digest(data));
        ensure!(
            text.lines().any(|entry| entry == line),
            "发行声明与 {name} 不匹配"
        );
    }
    Ok(())
}

pub(super) struct Catalog {
    presets: BTreeMap<&'static str, Value>,
}

fn same_melody(score: &Value, other: &Value) -> bool {
    let bars = |v: &Value| v["bars"].as_array().expect("compiled score").len();
    score["tonic"] == other["tonic"]
        && score["scale"] == other["scale"]
        && bars(score) == bars(other)
        && (0..bars(score)).all(|i| score["bars"][i]["melody"] == other["bars"][i]["melody"])
}

fn instruments(score: &Value) -> impl Iterator<Item = &Value> {
    score["studio"]["instruments"]
        .as_array()
        .into_iter()
        .flatten()
}

impl Catalog {
    pub fn load() -> Result<Self> {
        let mut presets = BTreeMap::new();
        for (id, source) in PRESETS {
            let line = format!("{}  resources/music/{id}.bmus", digest(source.as_bytes()));
            ensure!(NOTES.lines().any(|s| s == line), "未复核的内置乐谱：{id}");
            Song::compile(source).with_context(|| format!("内置乐谱无效：{id}"))?;
            presets.insert(id, serde_json::from_str(source)?);
        }
        Ok(Self { presets })
    }

    // Take files have already passed Session::replay, including validation of
    // the embedded source and revision. Never resolve a later project revision.
    pub fn compare(&self, text: &str, take: bool) -> Result<Value> {
        #[derive(Deserialize)]
        struct Embedded {
            source: String,
        }
        let embedded;
        let source = if take {
            embedded = serde_json::from_str::<Embedded>(text)?;
            embedded.source.as_str()
        } else {
            text
        };
        let score: Value = serde_json::from_str(source)?;
        let mut entire = Vec::new();
        let mut melody = Vec::new();
        let mut patches = Vec::new();
        for (&name, preset) in &self.presets {
            if &score == preset {
                entire.push(name);
            }
            if same_melody(&score, preset) {
                melody.push(name);
            }
            for voice in instruments(&score) {
                let fields = voice.as_object().expect("compiled instrument");
                for other in instruments(preset) {
                    if fields
                        .iter()
                        .all(|(k, v)| k == "id" || other.get(k) == Some(v))
                    {
                        patches.push(json!({
                            "id":voice["id"], "preset":name, "instrument":other["id"]
                        }));
                    }
                }
            }
        }
        Ok(json!({
            "scoreSha256":digest(source.as_bytes()), "scoreFormat":score["format"],
            "sameScoreAs":entire, "sameMelodyGridAs":melody, "instrumentMatches":patches
        }))
    }
}
