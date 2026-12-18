use crate::{documents, files::list_files, media::Media, music_score::NAME};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

const SCORE: &str = include_str!("../../../resources/music/rain.bmus");
const PATH: &str = "雨亭.bmus";

#[path = "music_instrument_tests.rs"]
mod instruments;
#[path = "music_interaction_tests.rs"]
mod interactions;
#[path = "music_section_tests.rs"]
mod sections;
#[path = "music_track_tests.rs"]
mod tracks;

fn request(revision: &Value, edits: Value) -> Value {
    json!({"path":PATH, "patch":{"revision":revision, "edits":edits}})
}

#[tokio::test]
async fn backing_is_local_revision_bound_and_reversible() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let media = Media::new(root.to_owned(), "{}")?;
    let original = SCORE.replace('\n', "\r\n");
    let file = root.join(PATH);
    fs::write(&file, &original)?;
    let initial = invoke(&media, json!({"path":PATH})).await?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let edit = &guide["backingExample"]["edits"];
    let first = request(&initial["revision"], edit.clone());
    let receipt = invoke(&media, first.clone()).await?;
    assert_eq!(receipt["updated"], json!(["/performance/backing"]));
    let added = fs::read_to_string(&file)?;
    assert_eq!(added, super::edit_music_source(&original, edit.clone())?);
    assert!(invoke(&media, first).await.is_err());
    for bad in [
        edit.clone(),
        json!([{"removeBacking":false}]),
        json!([{"removeBacking":true},{"removeCue":"step"}]),
        json!([{"target":"/performance/backing/tension/drums","value":0},
            {"target":"/performance/backing/explore/bass","value":101}]),
    ] {
        assert!(invoke(&media, request(&receipt["revision"], bad))
            .await
            .is_err());
        assert_eq!(fs::read_to_string(&file)?, added);
    }
    let adjusted = invoke(
        &media,
        request(
            &receipt["revision"],
            json!([
                {"target":"/performance/backing/tension/drums","value":0}
            ]),
        ),
    )
    .await?;
    let muted = fs::read_to_string(&file)?;
    assert_eq!(muted, added.replacen("\"drums\":65", "\"drums\":0", 1));
    let remove = json!([{"removeBacking":true}]);
    let restored = invoke(&media, request(&adjusted["revision"], remove.clone())).await?;
    assert_eq!(restored["revision"], initial["revision"]);
    assert_eq!(fs::read_to_string(file)?, original);
    let mut plain: Value = serde_json::from_str(SCORE)?;
    plain.as_object_mut().unwrap().remove("performance");
    let new = super::edit_music_source(&plain.to_string(), edit.clone())?;
    let mut decoded: Value = serde_json::from_str(&new)?;
    let section = decoded
        .as_object_mut()
        .unwrap()
        .remove("performance")
        .unwrap();
    assert_eq!(decoded, plain);
    assert_eq!(section["sections"], json!([{"name":"main","bars":8}]));
    assert_eq!(section["backing"], edit[0]["addBacking"]);
    let last = original.replace(
        "\"intensity\": 62",
        &format!("\"intensity\": 62, \"backing\": {}", section["backing"]),
    );
    assert_eq!(super::edit_music_source(&last, remove)?, original);
    Ok(())
}

async fn invoke(media: &Media, raw: Value) -> Result<Value> {
    Ok(serde_json::from_str(&media.call(NAME, raw).await?)?)
}

#[tokio::test]
async fn second_section_patch_preserves_every_other_byte_and_can_be_rechecked() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let media = Media::new(root.to_owned(), "{}")?;
    let original = SCORE
        .replace('\n', "\r\n")
        .replace("k.h.s..h..k.s.h.", "k...s.h.k.h.s.hh");
    let file = root.join(PATH);
    fs::write(&file, &original)?;
    let read = invoke(&media, json!({"path":PATH})).await?;
    let first = &read["revision"];
    assert_eq!(*first, documents::read_document(root, PATH)?["revision"]);
    let edit = request(
        first,
        json!([
            {"target":"/bars/3/drums","value":"k.h.s.h.k.h.s.h."},
            {"target":"/bars/2/drums","value":"k...s...k...s..."}
        ]),
    );
    let receipt = invoke(&media, edit.clone()).await?;
    assert_eq!(receipt["before"], *first);
    assert_eq!(
        receipt["updated"],
        json!(["/bars/2/drums", "/bars/3/drums"])
    );
    assert_ne!(receipt["revision"], *first);
    let actual = fs::read_to_string(&file)?;
    let mut expected = original.clone();
    let mut patterns = original.match_indices("\"drums\": \"").skip(2);
    for replacement in ["k...s...k...s...", "k.h.s.h.k.h.s.h."] {
        let (index, key) = patterns.next().unwrap();
        let at = index + key.len();
        expected.replace_range(at..at + 16, replacement);
    }
    assert_eq!(actual, expected);
    assert!(media
        .call(NAME, edit)
        .await
        .unwrap_err()
        .to_string()
        .contains("版本冲突"));
    let reopened = Media::new(root.to_owned(), "{}")?;
    let reply = invoke(&reopened, json!({"path":PATH})).await?;
    assert_eq!(reply["revision"], receipt["revision"]);
    assert_eq!(list_files(root)?, [PATH]);
    Ok(())
}

#[tokio::test]
async fn melody_instrument_and_cue_can_change_together_but_not_partially() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let media = Media::new(temp.path().to_owned(), "{}")?;
    let score: Value = serde_json::from_str(SCORE)?;
    let initial = invoke(&media, json!({"path":PATH,"score":score})).await?;
    let edits = json!([
        {"target":"/performance/cues/1/grid","value":"now"},
        {"target":"/studio/instruments/0/attack","value":35},
        {"target":"/bars/1/melody","value":[[0,4,2],[6,7,5]]},
        {"target":"/bars/0/melody/1/1","value":5},
        {"target":"/studio/pickup/tones","value":[1,2,0]},
        {"target":"/performance/tracks/1/degrees","value":[0,1,1,2]},
        {"target":"/studio/instruments/1/pan","value":-77}
    ]);
    let receipt = invoke(&media, request(&initial["revision"], edits.clone())).await?;
    let mut expected = score;
    for edit in edits.as_array().unwrap() {
        *expected
            .pointer_mut(edit["target"].as_str().unwrap())
            .unwrap() = edit["value"].clone();
    }
    let after = fs::read_to_string(temp.path().join(PATH))?;
    assert_eq!(serde_json::from_str::<Value>(&after)?, expected);
    let again = invoke(&media, request(&receipt["revision"], edits)).await?;
    assert_eq!(again["updated"], json!([]));
    assert_eq!(again["revision"], receipt["revision"]);
    let valid = json!({"target":"/bars/1/melody/0/1","value":3});
    for invalid in [
        json!({"target":"/format","value":"beaver.music/1"}),
        json!({"target":"/bars/1/melody","value":[[5,3,1]]}),
        json!({"target":"/bars/1/drums","value":"audio.ogg"}),
        json!({"target":"/bars/01/root","value":1}),
        json!({"target":"/bars/12/root","value":1}),
        json!({"target":"/bars/1","value":expected["bars"][2]}),
        json!({"target":"/performance/cues/0/voice","value":"unknown"}),
        json!({"target":"/performance/cues","value":[]}),
        json!({"target":"/studio/seed","value":1.5}),
        json!({"target":"/studio/wind","value":900}),
        json!({"target":"/bpm","value":110,"other":2}),
        json!(["/bpm", 110]),
        valid.clone(),
    ] {
        let args = request(&receipt["revision"], json!([valid, invalid]));
        assert!(invoke(&media, args).await.is_err(), "{invalid}");
    }
    for invalid in [
        json!({"path":PATH,"patch":null}),
        json!({"path":PATH,"patch":[receipt["revision"],[valid]]}),
        json!({"path":PATH,"patch":{},"score":expected}),
        request(&receipt["revision"], json!([])),
        request(&receipt["revision"], json!(vec![valid; 33])),
    ] {
        assert!(invoke(&media, invalid).await.is_err());
    }
    assert_eq!(fs::read_to_string(temp.path().join(PATH))?, after);
    Ok(())
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn competing_tool_calls_cannot_commit_the_same_revision_twice() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let media = std::sync::Arc::new(Media::new(temp.path().to_owned(), "{}")?);
    fs::write(temp.path().join(PATH), SCORE)?;
    let read = invoke(&media, json!({"path":PATH})).await?;
    let edit = |bpm| {
        let media = media.clone();
        let request = request(&read["revision"], json!([{"target":"/bpm","value":bpm}]));
        tokio::spawn(async move { invoke(&media, request).await })
    };
    let results = tokio::join!(edit(121), edit(130));
    let (a, b) = (results.0?, results.1?);
    assert_ne!(a.is_ok(), b.is_ok());
    let final_read = invoke(&media, json!({"path":PATH})).await?;
    assert_eq!(final_read["revision"], a.or(b)?["revision"]);
    Ok(())
}
