use super::{invoke, request, PATH, SCORE};
use crate::{documents, edit_music_source, files::Files, media::Media, store::Store, task_actions};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

fn example() -> Result<Value> {
    let text = crate::music_score::guide::call(json!({}))?;
    Ok(serde_json::from_str::<Value>(&text)?["interactionExample"]["edits"].take())
}

#[tokio::test]
async fn contact_conversion_preserves_names_order_and_bindings_and_rejects_mixed_rows() -> Result<()>
{
    let temp = tempfile::tempdir()?;
    let media = Media::new(temp.path().to_owned(), "{}")?;
    let file = temp.path().join(PATH);
    let input = edit_music_source(
        &SCORE.replace('\n', "\r\n"),
        json!([{"addBinding":{"signal":"tap","cue":"step","state":"tension"}}]),
    )?;
    fs::write(&file, &input)?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let edits = &guide["impactExample"]["edits"];
    let hit = &edits[0]["replaceCue"];
    let old = invoke(&media, json!({"path":PATH})).await?;
    let patch = request(&old["revision"], edits.clone());
    let changed = invoke(&media, patch.clone()).await?;
    let after = fs::read_to_string(&file)?;
    let start = input.find("{ \"event\": \"step\"").unwrap();
    let end = start + input[start..].find('}').unwrap() + 1;
    assert_eq!(
        after,
        format!("{}{}{}", &input[..start], hit, &input[end..])
    );
    assert_eq!(changed["updated"], json!(["/performance/cues/0"]));
    assert_eq!(after, edit_music_source(&input, edits.clone())?);
    assert!(invoke(&media, patch).await.is_err());
    let mut mixed = hit.clone();
    mixed["gap"] = json!(0);
    let mut unknown = hit.clone();
    unknown["event"] = json!("unknown");
    let mut other = hit.clone();
    other["event"] = json!("cup");
    for invalid in [
        edits.clone(),
        json!([{"replaceCue":mixed}]),
        json!([{"replaceCue":unknown}]),
        json!([{"addCue":other},{"replaceCue":hit}]),
        json!([{"assignVoice":{"slot":"cue:step","from":"silk","to":"jade"}}]),
        json!([{"target":"/performance/cues/0/position","value":44},
            {"target":"/performance/cues/0/hz","value":2401}]),
    ] {
        assert!(invoke(&media, request(&changed["revision"], invalid))
            .await
            .is_err());
        assert_eq!(after, fs::read_to_string(&file)?);
    }
    let added = edit_music_source(
        &after,
        json!([
        {"addCue":other},{"addBinding":{"signal":"clink","cue":"cup"}}]),
    )?;
    let removed = edit_music_source(
        &added,
        json!([
        {"removeBinding":"clink"},{"removeCue":"cup"}]),
    )?;
    assert_eq!(removed, after);
    let retuned = edit_music_source(
        &after,
        json!([{"target":"/performance/cues/0/impact","value":"ceramic"}]),
    )?;
    assert_eq!(retuned, after.replacen("\"wood\"", "\"ceramic\"", 1));
    let parsed: Value = serde_json::from_str(&input)?;
    let restored = edit_music_source(
        &retuned,
        json!([{"replaceCue":parsed["performance"]["cues"][0]}]),
    )?;
    assert_eq!(serde_json::from_str::<Value>(&restored)?, parsed);
    Ok(())
}

#[tokio::test]
async fn named_pair_uses_the_same_exact_edits_in_mcp_and_in_memory() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let file = temp.path().join(PATH);
    let media = Media::new(temp.path().to_owned(), "{}")?;
    let source = SCORE
        .replace('\n', "\r\n")
        .replace("\"cues\"", r#""cu\u0065s""#);
    fs::write(&file, &source)?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let edits = &guide["interactionExample"]["edits"];
    let old = invoke(&media, json!({"path":PATH})).await?;
    let update = request(&old["revision"], edits.clone());
    let reply = invoke(&media, update.clone()).await?;
    let after = fs::read_to_string(&file)?;
    assert_eq!(after, edit_music_source(&source, edits.clone())?);
    assert_eq!(
        reply["updated"],
        json!(["/performance/bindings", "/performance/cues"])
    );
    let score: Value = serde_json::from_str(&after)?;
    assert_eq!(score["performance"]["cues"][3], edits[0]["addCue"]);
    assert_eq!(score["performance"]["bindings"][0], edits[1]["addBinding"]);
    assert!(invoke(&media, update)
        .await
        .unwrap_err()
        .to_string()
        .contains("版本冲突"));
    let remove = json!({"removeCue":"spark"});
    let rev = &reply["revision"];
    let err = invoke(&media, request(rev, json!([remove])))
        .await
        .unwrap_err();
    assert!(format!("{err:#}").contains("绑定 reward 的音效 spark 不存在"));
    for invalid in [
        json!([edits[0]]),
        json!([{"removeBinding":"reward"},{"removeBinding":"reward"}]),
        json!([remove, {"target":"/bars/0/root","value":2}]),
        json!([{"removeCue":"spark","removeBinding":"reward"}]),
        json!([{"removeBinding":"reward"},{"removeCue":"missing"}]),
        json!([{"addBinding":{"signal":"notify","cue":"missing"}}]),
    ] {
        assert!(invoke(&media, request(rev, invalid)).await.is_err());
    }
    assert_eq!(fs::read_to_string(&file)?, after);
    invoke(
        &media,
        request(rev, json!([remove,{"removeBinding":"reward"}])),
    )
    .await?;
    let restored = fs::read_to_string(file)?;
    assert_eq!(restored.replacen("\"bindings\":[],", "", 1), source);
    Ok(())
}

#[test]
fn first_cue_creates_one_section_and_is_undoable_through_documents() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().join("project");
    fs::create_dir(&root)?;
    let data = tmp.path().join("data");
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    store.put("project", "p", &json!({"path":root}))?;
    let mut base: Value = serde_json::from_str(SCORE)?;
    base.as_object_mut().unwrap().remove("performance");
    let text = format!(" \r\n{base}\r\n");
    fs::write(root.join(PATH), &text)?;
    let original = documents::read_document(&root, PATH)?;
    let mut edits = example()?;
    edits.as_array_mut().unwrap().reverse();
    let draft = edit_music_source(&text, edits)?;
    assert_eq!(documents::read_document(&root, PATH)?, original);
    let parsed: Value = serde_json::from_str(&draft)?;
    assert_eq!(
        parsed["performance"]["sections"],
        json!([{"name":"main","bars":8}])
    );
    assert_eq!(parsed["bars"], base["bars"]);
    let task = documents::save_document(
        &mut store,
        &files,
        "p",
        PATH,
        &draft,
        original["revision"].as_str(),
    )?;
    assert_eq!(documents::read_document(&root, PATH)?["text"], draft);
    task_actions::rollback(&mut store, &files, task["id"].as_str().unwrap(), vec![])?;
    assert_eq!(documents::read_document(&root, PATH)?, original);
    Ok(())
}

#[test]
fn invalid_or_excessive_cues_never_produce_a_draft() -> Result<()> {
    let edits = example()?;
    let harbor = include_str!("../../../resources/music/harbor.bmus");
    assert!(edit_music_source(harbor, edits.clone()).is_err());
    assert!(edit_music_source(&format!("{SCORE: <32768}"), edits.clone()).is_err());
    for (key, value) in [
        ("event", json!("pickup")),
        ("event", json!("bad-name")),
        ("degrees", json!([0, 1, 3])),
        ("gap", json!(121)),
        ("register", json!(3)),
        ("level", json!(0)),
        ("voice", json!("missing")),
        ("grid", json!("slow")),
        ("clip", json!({"path":"recording.ogg"})),
        ("voice", json!("a".repeat(32768))),
    ] {
        let mut item = edits[0].clone();
        item["addCue"][key] = value;
        assert!(edit_music_source(SCORE, json!([item])).is_err(), "{key}");
    }
    let mut batch = vec![edits[0].clone(); 6];
    for (i, edit) in batch.iter_mut().enumerate() {
        edit["addCue"]["event"] = json!(format!("chime{i}"));
    }
    assert!(edit_music_source(SCORE, json!(batch)).is_err());
    batch.pop();
    let full = edit_music_source(SCORE, json!(batch))?;
    let fewer = edit_music_source(&full, json!([{"removeCue":"step"},{"removeCue":"chime1"}]))?;
    let score: Value = serde_json::from_str(&fewer)?;
    assert_eq!(score["performance"]["cues"][0]["event"], "combo");
    assert_eq!(score["performance"]["cues"][3]["event"], "chime2");
    Ok(())
}
