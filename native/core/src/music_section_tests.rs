use super::{invoke, request, PATH, SCORE};
use crate::{
    documents, edit_music_source as edit, files::Files, media::Media, store::Store, task_actions,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

fn bound() -> Result<String> {
    edit(
        SCORE,
        json!([
            {"addBinding":{"signal":"courtyard","section":"courtyard","cue":"step"}},
            {"addBinding":{"signal":"enter","section":"courtyard","state":"tension"}},
            {"addBinding":{"signal":"leave","section":"clouds"}}
        ]),
    )
}

#[test]
fn rename_targets_only_matching_references_including_escaped_names() -> Result<()> {
    let src = bound()?
        .replace('\n', "\r\n")
        .replace("\"sections\"", r#""se\u0063tions""#)
        .replace("\"courtyard\"", r#""court\u0079ard""#);
    let actual = edit(
        &src,
        json!([{"renameSection":{"from":"courtyard","to":"yard"}}]),
    )?;
    let expected = src
        .replace(r#""court\u0079ard""#, "\"yard\"")
        .replace(r#""signal":"yard""#, r#""signal":"court\u0079ard""#);
    assert_eq!(actual, expected);
    let score: Value = serde_json::from_str(&actual)?;
    assert_eq!(score["performance"]["bindings"][0]["signal"], "courtyard");
    assert_eq!(score["performance"]["tracks"][1]["section"], "yard");
    Ok(())
}

#[test]
fn split_merge_and_resize_do_not_discard_or_duplicate_layered_tracks() -> Result<()> {
    let original = bound()?.replace('\n', "\r\n");
    let split = edit(
        &original,
        json!([{"splitSection":{"name":"courtyard","newName":"off","firstBars":1,"allowChange":true}}]),
    )?;
    let check: Value = serde_json::from_str(&split)?;
    assert_eq!(check["performance"]["tracks"].as_array().unwrap().len(), 3);
    assert_eq!(check["performance"]["tracks"][1]["section"], "courtyard");
    assert_eq!(
        check["performance"]["sections"][2],
        json!({"name":"off","bars":1})
    );
    let join = json!([{"mergeSections":{"left":"courtyard","right":"off"}}]);
    assert!(edit(&split, join).is_err());
    assert_eq!(
        edit(
            &split,
            json!([{"mergeSections":{"left":"courtyard","right":"off","allowChange":true}}])
        )?,
        original
    );
    let resize = |n| json!([{"resizeSections":{"left":"courtyard","right":"clouds","firstBars":n,"allowChange":true}}]);
    let moved = edit(&original, resize(4))?;
    assert_eq!(edit(&moved, resize(2))?, original);
    let merged = edit(
        &original,
        json!([{"mergeSections":{"left":"porch","right":"courtyard","allowChange":true}}]),
    )?;
    let check: Value = serde_json::from_str(&merged)?;
    let program = &check["performance"];
    assert_eq!(
        program["sections"],
        json!([{"name":"porch","bars":4},{"name":"clouds","bars":4}])
    );
    assert_eq!(program["tracks"][1]["section"], "porch");
    assert_eq!(program["bindings"][0]["section"], "porch");
    assert_eq!(program["bindings"][1]["section"], "porch");
    assert_eq!(program["bindings"][2]["section"], "clouds");
    Ok(())
}

#[test]
fn neutral_layout_and_affected_signals_without_tracks() -> Result<()> {
    let mut bare: Value = serde_json::from_str(SCORE)?;
    bare.as_object_mut().unwrap().remove("performance");
    let src = bare.to_string();
    let split = json!([{"splitSection":{"name":"main","firstBars":3,"newName":"end"}}]);
    let first = edit(&src, split.clone())?;
    let named = edit(
        &src,
        json!([{"renameSection":{"from":"main","to":"start"}}]),
    )?;
    let renamed: Value = serde_json::from_str(&named)?;
    assert_eq!(
        renamed["performance"]["sections"],
        json!([{"name":"start","bars":8}])
    );
    let bound = edit(
        &first,
        json!([{"addBinding":{"signal":"go","section":"end"}}]),
    )?;
    for op in [
        json!({"mergeSections":{"left":"main","right":"end"}}),
        json!({"resizeSections":{"left":"main","right":"end","firstBars":5}}),
    ] {
        assert!(edit(&first, json!([op])).is_ok());
        let msg = edit(&bound, json!([op])).unwrap_err().to_string();
        assert!(msg.contains("go") && msg.contains("allowChange"));
    }
    let mut full: Value = serde_json::from_str(&first)?;
    full["bars"] = json!(vec![bare["bars"][0].clone(); 32]);
    full["performance"]["sections"] = json!((0..16)
        .map(|i| json!({"name":format!("s{i}"),"bars":2}))
        .collect::<Vec<_>>());
    assert!(edit(
        &full.to_string(),
        json!([{"splitSection":{"name":"s0","firstBars":1,"newName":"more"}}])
    )
    .unwrap_err()
    .to_string()
    .contains("16"));
    assert!(edit(include_str!("../../../resources/music/harbor.bmus"), split).is_err());
    Ok(())
}

#[tokio::test]
async fn task_revisions_save_reopen_rollback_and_invalid_edits_are_atomic() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().join("project");
    fs::create_dir(&root)?;
    let data = tmp.path().join("data");
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    store.put("project", "p", &json!({"path":root}))?;
    let file = root.join(PATH);
    let src = bound()?;
    fs::write(&file, &src)?;
    let media = Media::new(root.clone(), "{}")?;
    let before = documents::read_document(&root, PATH)?;
    for op in [
        json!({"renameSection":{"from":"porch","to":"all"}}),
        json!({"renameSection":{"from":"porch","to":"clouds"}}),
        json!({"renameSection":{"from":"absent","to":"exit"}}),
        json!({"renameSection":{"from":"porch","to":"!"}}),
        json!({"mergeSections":{"left":"porch","right":"clouds","allowChange":true}}),
        json!({"splitSection":{"name":"courtyard","newName":"off","firstBars":1}}),
        json!({"splitSection":{"name":"porch","newName":"off","firstBars":2}}),
        json!({"splitSection":{"name":"porch","newName":"off","firstBars":0}}),
        json!({"resizeSections":{"left":"courtyard","right":"clouds","firstBars":4}}),
        json!({"mergeSections":{"left":"porch","right":"courtyard","allowChange":"true"}}),
        json!({"renameSection":{"from":"porch","to":"go","extra":1}}),
        json!({"renameSection":["porch","go"]}),
        json!({"target":"/performance/sections/0/name","value":"other"}),
    ] {
        assert!(
            invoke(&media, request(&before["revision"], json!([op])))
                .await
                .is_err(),
            "{op}"
        );
    }
    let guide: Value = serde_json::from_str(&media.call("beaver_music_guide", json!({})).await?)?;
    let ops = &guide["sectionExample"]["edits"];
    assert!(edit(&src, json!([ops[0],{"removeBinding":"leave"}])).is_err());
    assert_eq!(fs::read_to_string(&file)?, src);
    let draft = edit(&src, ops.clone())?;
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
    let receipt = invoke(&media, req.clone()).await?;
    assert!(receipt["updated"]
        .as_array()
        .unwrap()
        .contains(&json!("/performance/bindings/2/section")));
    assert!(invoke(&media, req).await.is_err());
    assert_eq!(fs::read_to_string(file)?, draft);
    Ok(())
}
