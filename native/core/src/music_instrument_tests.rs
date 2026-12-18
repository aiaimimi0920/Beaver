use super::{invoke, request, PATH, SCORE};
use crate::{
    documents, edit_music_source as edit, files::Files, media::Media, store::Store, task_actions,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

fn split(slot: &str, from: &str) -> Value {
    json!([
        {"cloneInstrument":{"from":from,"id":"foot"}},
        {"assignVoice":{"from":from,"slot":slot,"to":"foot"}}
    ])
}

#[test]
fn each_role_can_be_split_and_returned_without_changing_other_bytes() -> Result<()> {
    let text = SCORE
        .replace('\n', "\r\n")
        .replace("\"instruments\"", r#""instr\u0075ments""#)
        .replace("\"voice\"", r#""voic\u0065""#);
    for (slot, source, path) in [
        ("lead", "silk", "/lead"),
        ("pickup", "jade", "/studio/pickup/instrument"),
        ("track:2", "silk", "/performance/tracks/2/voice"),
        ("cue:step", "silk", "/performance/cues/0/voice"),
    ] {
        let draft = edit(&text, split(slot, source))?;
        let mut expected: Value = serde_json::from_str(&text)?;
        let items = expected["studio"]["instruments"].as_array_mut().unwrap();
        let mut item = items.iter().find(|i| i["id"] == source).unwrap().clone();
        item["id"] = json!("foot");
        items.push(item);
        *expected.pointer_mut(path).unwrap() = json!("foot");
        assert_eq!(serde_json::from_str::<Value>(&draft)?, expected);
        assert!(edit(&draft, json!([{"removeInstrument":"foot"}])).is_err());
        let restore = json!([
            {"removeInstrument":"foot"},
            {"assignVoice":{"slot":slot,"from":"foot","to":source}}
        ]);
        assert_eq!(edit(&draft, restore)?, text);
    }
    Ok(())
}

#[test]
fn copy_bowed_on_a_score_without_performance_retains_vibrato_and_model_version() -> Result<()> {
    let mut base: Value = serde_json::from_str(SCORE)?;
    base.as_object_mut().unwrap().remove("performance");
    let entry = &mut base["studio"]["instruments"][0];
    entry["model"] = json!("bowed");
    entry["vibrato"] = json!(0);
    let draft = edit(&base.to_string(), split("lead", "silk"))?;
    let parsed: Value = serde_json::from_str(&draft)?;
    assert!(parsed.get("performance").is_none());
    assert_eq!(parsed["studio"]["instruments"][3]["vibrato"], 0);
    let mut live = beaver_music::Session::live(&draft)?;
    live.render(&mut [[0.0; 2]; 16], |_| {});
    let take = live.snapshot()?;
    assert_eq!(
        serde_json::from_str::<Value>(&take)?["models"],
        "beaver.voices/2"
    );
    beaver_music::Session::replay(&take)?;
    Ok(())
}

#[test]
fn add_instrument_cue_and_binding_together_and_target_by_name_after_index_shift() -> Result<()> {
    let mut item = serde_json::from_str::<Value>(SCORE)?["studio"]["instruments"][1].clone();
    item["id"] = json!("solo");
    item["material"] = json!(65);
    let edits = json!([
        {"assignVoice":{"from":"mist","to":"solo","slot":"cue:arrival"}},
        {"removeCue":"step"},
        {"addCue":{"event":"flourish","voice":"solo","grid":"now","degrees":[1,1,2],"register":0,"gap":20,"level":65}},
        {"addBinding":{"signal":"reward","cue":"flourish"}},
        {"addInstrument":item}
    ]);
    let draft = edit(SCORE, edits)?;
    let score: Value = serde_json::from_str(&draft)?;
    let cues = &score["performance"]["cues"];
    assert_eq!(cues[0]["event"], "combo");
    assert_eq!(cues[1]["event"], "arrival");
    assert_eq!(cues[1]["voice"], "solo");
    assert_eq!(cues[2]["event"], "flourish");
    assert_eq!(score["studio"]["instruments"][3], item);
    Ok(())
}

#[tokio::test]
async fn guide_split_document_save_reopen_and_rollback_preserve_the_original_patch() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().join("project");
    fs::create_dir(&root)?;
    let data = tmp.path().join("data");
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    store.put("project", "p", &json!({"path":root}))?;
    let file = root.join(PATH);
    fs::write(&file, SCORE)?;
    let media = Media::new(root.clone(), "{}")?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let edits = &guide["instrumentExample"]["edits"];
    assert_eq!(*edits, split("cue:step", "silk"));
    let before = documents::read_document(&root, PATH)?;
    let draft = edit(SCORE, edits.clone())?;
    let saved = documents::save_document(
        &mut store,
        &files,
        "p",
        PATH,
        &draft,
        before["revision"].as_str(),
    )?;
    let reopened = documents::read_document(&root, PATH)?;
    assert_eq!(reopened["text"], draft);
    task_actions::rollback(&mut store, &files, saved["id"].as_str().unwrap(), vec![])?;
    assert_eq!(documents::read_document(&root, PATH)?, before);
    let req = request(&before["revision"], edits.clone());
    let reply = invoke(&media, req.clone()).await?;
    assert_eq!(
        reply["updated"],
        json!(["/performance/cues/0/voice", "/studio/instruments"])
    );
    assert_eq!(reply["revision"], reopened["revision"]);
    assert!(invoke(&media, req)
        .await
        .unwrap_err()
        .to_string()
        .contains("版本冲突"));
    assert_eq!(fs::read_to_string(&file)?, draft);
    Ok(())
}

#[tokio::test]
async fn rejected_instrument_edits_never_leave_an_unassigned_copy_on_disk() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let media = Media::new(tmp.path().to_owned(), "{}")?;
    let file = tmp.path().join(PATH);
    fs::write(&file, SCORE)?;
    let doc = invoke(&media, json!({"path":PATH})).await?;
    let valid = split("cue:step", "silk");
    let mut item = serde_json::from_str::<Value>(SCORE)?["studio"]["instruments"][1].clone();
    item["id"] = json!("fake");
    item["sample"] = json!("clip.wav");
    for bad in [
        json!({"removeInstrument":"silk"}),
        json!({"addInstrument":item}),
        json!({"cloneInstrument":{"from":"missing","id":"other"}}),
        json!({"cloneInstrument":{"from":"silk","id":"jade"}}),
        json!({"cloneInstrument":{"from":"silk","id":"other","gain":0}}),
        json!({"cloneInstrument":["silk","other"]}),
        json!({"assignVoice":["lead","silk","foot"]}),
        json!({"assignVoice":{"slot":"cue:step","from":"jade","to":"foot"}}),
        json!({"assignVoice":{"slot":"cue:gone","from":"jade","to":"foot"}}),
        json!({"assignVoice":{"slot":"lead","from":"silk","to":"missing"}}),
        json!({"assignVoice":{"slot":"track:02","from":"silk","to":"foot"}}),
        json!({"assignVoice":{"slot":"/lead","from":"silk","to":"foot"}}),
        json!({"target":"/lead","value":"foot"}),
        valid[0].clone(),
    ] {
        let failed = request(&doc["revision"], json!([valid[0], bad]));
        assert!(invoke(&media, failed).await.is_err(), "{bad}");
        assert_eq!(fs::read_to_string(&file)?, SCORE);
    }
    assert!(edit(SCORE, json!([valid[0], valid[1], valid[1]])).is_err());
    let mut batch: Vec<_> = (0..10)
        .map(|i| json!({"cloneInstrument":{"from":"jade","id":format!("voice{i}")}}))
        .collect();
    assert!(edit(SCORE, json!(batch)).is_err());
    batch.pop();
    edit(SCORE, json!(batch))?;
    Ok(())
}
