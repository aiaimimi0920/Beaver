use super::{invoke, request, PATH, SCORE};
use crate::{
    documents, edit_music_source as edit, files::Files, media::Media, store::Store, task_actions,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

fn original() -> Value {
    serde_json::from_str(SCORE).unwrap()
}

fn drop_track(index: usize, expected: &Value, allow: bool) -> Value {
    json!({"removeTrack":{"index":index,"expected":expected,"allowReseed":allow}})
}

#[test]
fn track_numbers_are_not_voice_ids_and_shifting_variations_needs_confirmation() -> Result<()> {
    let text = SCORE
        .replace('\n', "\r\n")
        .replace("\"tracks\"", r#""tr\u0061cks""#);
    let first = original()["performance"]["tracks"][0].clone();
    let added = edit(&text, json!([{"addTrack":first}]))?;
    assert_eq!(edit(&added, json!([drop_track(3, &first, false)]))?, text);
    for i in [0, 1, 2] {
        let mut expected = original();
        let tracks = expected["performance"]["tracks"].as_array_mut().unwrap();
        let row = tracks.remove(i);
        tracks.push(first.clone());
        if i < 2 {
            let err = edit(&added, json!([drop_track(i, &row, false)])).unwrap_err();
            assert!(err.to_string().contains("allowReseed"));
        }
        let deleted = edit(&added, json!([drop_track(i, &row, i < 2)]))?;
        assert_eq!(serde_json::from_str::<Value>(&deleted)?, expected);
        assert_eq!(
            deleted.split_once("\"cues\"").unwrap().1,
            text.split_once("\"cues\"").unwrap().1
        );
    }
    Ok(())
}

#[test]
fn first_track_creates_main_and_six_tracks_with_sixteen_degrees_are_legal() -> Result<()> {
    let mut score = original();
    let mut entry = score["performance"]["tracks"][0].clone();
    entry["degrees"] = json!([0, 2, 1, 2, 1, 1, 2, 0, 2, 0, 1, 1, 0, 2, 0, 1]);
    entry["section"] = json!("main");
    score.as_object_mut().unwrap().remove("performance");
    let mut draft = score.to_string();
    for _ in 0..6 {
        draft = edit(&draft, json!([{"addTrack":entry}]))?;
    }
    let full: Value = serde_json::from_str(&draft)?;
    assert_eq!(
        full["performance"]["sections"],
        json!([{"name":"main","bars":8}])
    );
    assert_eq!(full["performance"]["tracks"].as_array().unwrap().len(), 6);
    assert_eq!(full["bars"], score["bars"]);
    assert!(edit(&draft, json!([{"addTrack":entry}])).is_err());
    for _ in 0..6 {
        draft = edit(&draft, json!([drop_track(0, &entry, false)]))?;
    }
    assert_eq!(
        serde_json::from_str::<Value>(&draft)?["performance"]["tracks"],
        json!([])
    );
    Ok(())
}

#[tokio::test]
async fn guide_track_matches_document_reopen_and_rollback_and_is_byte_reversible() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().join("project");
    let data = tmp.path().join("data");
    fs::create_dir(&root)?;
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    store.put("project", "p", &json!({"path":root}))?;
    fs::write(root.join(PATH), SCORE)?;
    let media = Media::new(root.clone(), "{}")?;
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let ops = &guide["trackExample"]["edits"];
    let before = documents::read_document(&root, PATH)?;
    let draft = edit(SCORE, ops.clone())?;
    let saved = documents::save_document(
        &mut store,
        &files,
        "p",
        PATH,
        &draft,
        before["revision"].as_str(),
    )?;
    assert_eq!(documents::read_document(&root, PATH)?["text"], draft);
    task_actions::rollback(&mut store, &files, saved["id"].as_str().unwrap(), vec![])?;
    assert_eq!(documents::read_document(&root, PATH)?, before);
    let req = request(&before["revision"], ops.clone());
    let added = invoke(&media, req.clone()).await?;
    assert_eq!(fs::read_to_string(root.join(PATH))?, draft);
    assert_eq!(added["updated"], json!(["/performance/tracks"]));
    assert!(invoke(&media, req).await.is_err());
    let tuned = invoke(
        &media,
        request(
            &added["revision"],
            json!([
                {"target":"/performance/tracks/3/degrees","value":[2,0]},
                {"target":"/performance/tracks/3/level","value":35}
            ]),
        ),
    )
    .await?;
    let mut item = ops[0]["addTrack"].clone();
    item["degrees"] = json!([2, 0]);
    item["level"] = json!(35);
    let removed = invoke(
        &media,
        request(&tuned["revision"], json!([drop_track(3, &item, false)])),
    )
    .await?;
    assert_eq!(removed["revision"], before["revision"]);
    assert_eq!(fs::read_to_string(root.join(PATH))?, SCORE);
    Ok(())
}

#[tokio::test]
async fn no_partial_write_on_stale_mixed_or_over_budget_track_requests() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let media = Media::new(tmp.path().to_owned(), "{}")?;
    let file = tmp.path().join(PATH);
    fs::write(&file, SCORE)?;
    let read = invoke(&media, json!({"path":PATH})).await?;
    let first = original()["performance"]["tracks"][0].clone();
    let mut bad = vec![
        json!([drop_track(1, &first, true)]),
        json!([drop_track(0, &first, false)]),
        json!([drop_track(3, &first, true)]),
        json!([{"removeTrack":{"index":0}}]),
        json!([{"removeTrack":{"index":0,"expected":first,"allowReseed":"yes"}}]),
        json!([{"removeTrack":[0,first,true]}]),
        json!([{"addTrack":[first]}]),
        json!([{"addTrack":first},{"addTrack":first}]),
        json!([{"assignVoice":{"slot":"track:0","from":"mist","to":"jade"}},drop_track(0,&first,true)]),
        json!([drop_track(0,&first,true),{"target":"/performance/tracks/0/level","value":92}]),
    ];
    for (field, v) in [
        ("length", json!(15)),
        ("section", json!("unknown")),
        ("voice", json!("absent")),
        ("degrees", json!([1, 2, 3])),
        ("sample", json!("clip.wav")),
    ] {
        let mut item = first.clone();
        item["pulses"] = json!(4);
        item[field] = v;
        bad.push(json!([{"addTrack":item}]));
    }
    for ops in bad {
        assert!(
            invoke(&media, request(&read["revision"], ops.clone()))
                .await
                .is_err(),
            "{ops}"
        );
        assert_eq!(fs::read_to_string(&file)?, SCORE);
    }
    Ok(())
}
