//! Shared bounded offline inspection for task copies and in-memory UI drafts.
use crate::documents;
use anyhow::{ensure, Context, Result};
use beaver_music::{quality::Report, Session, Song, TakeReport};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    path::Path,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};
use tokio::sync::Semaphore;

pub const NAME: &str = "beaver_music_check";

pub fn definition() -> Value {
    json!({
        "name": NAME,
        "description":concat!(
            "Locally inspect a .bmus score or .btake performance. No audio files or network. Scores: full explore and tension loops, live changes and all cues individually vs the same backing in tension. ",
            "Read cues[].requestFrame, attackFrame and responseFrame (first mix difference >= 0.0001, not hardware latency), deltaRms vs backingRms for the first 100 ms. ",
            "With mixer, check effectsResponseFrame and effectsRms separately: ducking alone can change the mix. mix shows pre-limiter peaks and ducking for live changes or a replay. ",
            "bindings[] tests both endpoints across the second bar downbeat: intensity (group gain if target specified), cue attackFrame and deltaPeak vs unchanged mix. ",
            "Takes: replay exact recorded inputs; unplayed lists events scheduled beyond the end. Optional scorePath: check those same timed inputs with a different score, without editing the take. Compare with the path-only report. Use scoreRevision, not revision, for edits to scorePath. ",
            "Both: peak, RMS, DC, clipping, band RMS, gated LUFS, seams, quiet duration and warnings. Review and repair, not a listening or game test."
        ),
        "inputSchema":{"type":"object","additionalProperties":false,"required":["path"],
            "properties":{
                "path":{"type":"string","maxLength":512,"description":"Project-relative .bmus score or .btake recording of controls"},
                "scorePath":{"type":"string","maxLength":512,"description":"Optional project-relative replacement .bmus, only when path is a .btake. Input frames and total duration do not move."}
            }}
    })
}

struct Job(Arc<AtomicBool>);

impl Drop for Job {
    fn drop(&mut self) {
        self.0.store(true, Ordering::Relaxed);
    }
}

#[derive(Serialize)]
#[serde(untagged)]
pub enum Inspection {
    Score(Box<Report>),
    Replay(Box<TakeReport>),
}

pub async fn check_source(source: String, replay: bool) -> Result<Inspection> {
    static SLOT: Semaphore = Semaphore::const_new(1);
    let slot = SLOT
        .try_acquire()
        .context("正在检查另一份乐谱或演奏记录，请稍后重试")?;
    let job = Job(Arc::new(AtomicBool::new(false)));
    let flag = job.0.clone();
    tokio::task::spawn_blocking(move || {
        let _slot = slot;
        let cancelled = || flag.load(Ordering::Relaxed);
        if replay {
            Ok(Inspection::Replay(Box::new(Session::inspect_take(
                &source, cancelled,
            )?)))
        } else {
            Ok(Inspection::Score(Box::new(
                Song::compile(&source)?.inspect(cancelled)?,
            )))
        }
    })
    .await?
}

pub(crate) async fn call(root: &Path, input: Value) -> Result<String> {
    #[derive(Deserialize)]
    #[serde(untagged, deny_unknown_fields)]
    enum Input {
        Original {
            path: String,
        },
        Variant {
            path: String,
            #[serde(rename = "scorePath")]
            score: String,
        },
    }
    ensure!(input.is_object(), "缺少乐谱参数");
    let (path, candidate) = match serde_json::from_value(input)? {
        Input::Original { path } => (path, None),
        Input::Variant { path, score } => (path, Some(score)),
    };
    let replay = path.ends_with(".btake");
    ensure!(
        (replay || path.ends_with(".bmus")) && path.len() <= 512,
        "需要 .bmus 或 .btake 项目路径"
    );
    let mut document = documents::read_document(root, &path)?;
    let Value::String(source) = document["text"].take() else {
        anyhow::bail!("乐谱内容无效")
    };
    if let Some(score) = candidate {
        ensure!(
            replay && score.len() <= 512 && score.ends_with(".bmus"),
            "scorePath 只能用于 .btake 的对照重放，需指定项目内的 .bmus"
        );
        let next = documents::read_document(root, &score)?;
        let variant =
            Session::rescore(&source, next["text"].as_str().context("候选乐谱内容无效")?)?;
        let report = check_source(variant, true).await?;
        return Ok(
            json!({"ok":true,"path":path,"revision":document["revision"],
            "scorePath":score,"scoreRevision":next["revision"],"derived":true,
            "report":report})
            .to_string(),
        );
    }
    let report = check_source(source, replay).await?;
    Ok(json!({"ok":true,"path":path,"revision":document["revision"],"report":report}).to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{files::list_files, media::Media};

    #[tokio::test]
    async fn report_refers_to_the_read_revision_and_leaves_no_audio() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        let media = Media::new(root.to_owned(), "{}")?;
        let path = "music.bmus";
        for bad in [
            json!({"path":"../music.bmus"}),
            json!({"path":"a.mp3"}),
            json!({"path":path,"output":"a.wav"}),
        ] {
            assert!(media.call(NAME, bad).await.is_err());
        }
        std::fs::write(root.join(path), "OggS")?;
        let input = json!({"path":path});
        assert!(media.call(NAME, input.clone()).await.is_err());
        let mut score: Value =
            serde_json::from_str(include_str!("../../../resources/music/harbor.bmus"))?;
        score["bars"].as_array_mut().unwrap().truncate(1);
        std::fs::write(root.join(path), score.to_string())?;
        let doc = documents::read_document(root, path)?;
        let reply: Value = serde_json::from_str(&media.call(NAME, input).await?)?;
        assert_eq!(doc["revision"], reply["revision"]);
        assert_eq!(reply["report"]["bars"], 1);
        assert!(reply["report"]["explore"]["left"]["peak"].as_f64().unwrap() > 0.01);
        assert_eq!(reply["report"]["live"]["frames"], 320000);
        assert_eq!(reply["report"]["cues"][0]["event"], "pickup");
        assert_eq!(list_files(root)?, [path]);
        assert_eq!(documents::read_document(root, path)?, doc);
        let mut live = Session::live(doc["text"].as_str().unwrap())?;
        live.render(&mut [[0.0; 2]; 741], |_| {});
        let take = "flight.btake";
        std::fs::write(root.join(take), live.snapshot()?)?;
        let reply: Value = serde_json::from_str(&media.call(NAME, json!({"path":take})).await?)?;
        assert_eq!(reply["report"]["revision"], doc["revision"]);
        assert_eq!(
            reply["revision"],
            documents::read_document(root, take)?["revision"]
        );
        assert_eq!(reply["report"]["replay"]["frames"], 741);
        let before = documents::read_document(root, take)?;
        for bad in [
            json!({"path":path,"scorePath":path}),
            json!({"path":take,"scorePath":take}),
            json!({"path":take,"scorePath":null}),
            json!({"path":take,"scorePath":"../music.bmus"}),
            json!({"path":take,"scorePath":path,"output":"new.btake"}),
        ] {
            assert!(media.call(NAME, bad).await.is_err());
        }
        score["tonic"] = json!(55);
        std::fs::write(root.join(path), score.to_string())?;
        let candidate = documents::read_document(root, path)?;
        let derived: Value = serde_json::from_str(
            &media
                .call(NAME, json!({"path":take,"scorePath":path}))
                .await?,
        )?;
        assert_eq!(derived["derived"], true);
        assert_eq!(derived["revision"], before["revision"]);
        assert_eq!(derived["scorePath"], path);
        assert_eq!(derived["scoreRevision"], candidate["revision"]);
        assert_eq!(derived["report"]["revision"], candidate["revision"]);
        assert_eq!(derived["report"]["replay"]["frames"], 741);
        assert_ne!(
            derived["report"]["replay"]["left"]["rms"],
            reply["report"]["replay"]["left"]["rms"]
        );
        assert_eq!(documents::read_document(root, take)?, before);
        assert_eq!(documents::read_document(root, path)?, candidate);
        assert_eq!(list_files(root)?.len(), 2);
        std::fs::write(root.join(take), score.to_string())?;
        assert!(media.call(NAME, json!({"path":take})).await.is_err());
        Ok(())
    }
}
