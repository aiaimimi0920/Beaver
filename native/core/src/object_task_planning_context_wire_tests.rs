use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_task_planning as planning,
    object_task_planning_executor as executor, object_task_planning_fixture as fixture,
    object_task_planning_round as round, object_task_planning_rpc_fixture as fake,
    object_task_planning_store as store, object_tasks,
};
use serde_json::json;
use sha2::{Digest, Sha256};
use tokio::sync::watch;

fn object(
    f: &Fixture,
    id: &str,
    version_count: usize,
    shared: usize,
    changed: usize,
) -> Result<()> {
    let paths = (0..shared + changed)
        .map(|index| format!("models/角色/asset-{index:02}.bin"))
        .collect::<Vec<_>>();
    let versions: Vec<_> = (0..version_count)
        .map(|revision| {
            let version_id = format!("{id}-r{revision}");
            let mut rows: Vec<_> = paths
                .iter()
                .enumerate()
                .map(|(index, path)| {
                    let revision_for_hash = if index < shared { 0 } else { revision };
                    let hash = Sha256::digest(format!("{id}:{path}:{revision_for_hash}"));
                    json!({"path":path,"role":"source","bytes":1000+index,"sha256":format!("{hash:x}")})
                })
                .collect();
            if revision == 1 {
                rows.rotate_right(1);
            }
            json!({"versionId":version_id,"manifest":{
                "schemaVersion":1,"projectId":"project-1","objectId":id,"versionId":version_id,
                "status":if revision == 2 {"captured"} else {"accepted"},
                "name":"Character model","category":"character","components":[],
                "files":rows,"references":[]
            }})
        })
        .collect();
    let current: Vec<_> = paths
        .iter()
        .map(|path| json!({"path":path,"role":"source"}))
        .collect();
    f.runtime.store().lock().unwrap().put(
        "object",
        id,
        &json!({"id":id,"projectId":"project-1","name":"Character model","category":"character",
            "components":[],"files":current,"references":[],"versions":versions}),
    )
}

fn canonical(f: &Fixture, key: &planning::RoundKey) -> Result<Value> {
    store::transact(&f.runtime, &key.project_id, |db| {
        let record = store::active(db, &key.project_id, &key.session_id, &key.round_id)?;
        Ok(json!({
            "goal":record.session.input.goal,"acceptance":record.session.input.acceptance,
            "askRatio":record.session.input.ask_ratio,"draft":record.baseline,
            "project":record.context,"decisions":record.session.decisions
        }))
    })
}

fn expand(mut encoded: Value) -> Value {
    encoded.as_object_mut().unwrap().remove(FORMAT);
    for object in encoded["project"]["objects"].as_array_mut().unwrap() {
        let versions = object["versions"].as_array_mut().unwrap();
        let Some((newest, history)) = versions.split_last_mut() else {
            continue;
        };
        let base = newest.pointer(FILES).unwrap().as_array().unwrap();
        for version in history {
            for entry in version.pointer_mut(FILES).unwrap().as_array_mut().unwrap() {
                if let Some(path) = entry[REFERENCE].as_str() {
                    *entry = base.iter().find(|row| row["path"] == path).unwrap().clone();
                }
            }
        }
    }
    encoded
}

#[tokio::test]
async fn provider_turn_uses_smaller_wire_but_literal_current_pins_and_equal_evidence() -> Result<()>
{
    let f = Fixture::new()?;
    for index in 0..6 {
        object(&f, &format!("figure-{index}"), 5, 16, 2)?;
    }
    let baseline: object_tasks::PlanProposal = serde_json::from_value(json!({"tasks":[{
        "id":"manual-pinned","granularity":"medium","objectId":"figure-0","title":"Pinned scope",
        "prompt":"Preserve known reference","acceptance":"Keep the accepted silhouette",
        "baseline":{"basePolicy":"pinnedVersion","selectedVersionId":"figure-0-r0"}
    }]}))?;
    let saved = object_tasks::save_draft(
        &f.runtime,
        &object_tasks::SaveDraftRequest {
            project_id: "project-1".into(),
            draft_id: "main".into(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: baseline,
        },
    )?;
    let mut input = fixture::input();
    input.goal = "保持角色发型外轮廓，不修改贴图或材质。".into();
    input.acceptance = "对比五面，保留原始头发轮廓。".into();
    input.expected_draft_revision = saved.revision;
    let started = planning::start(&f.runtime, &input)?.session;
    round::questions(
        &f.runtime,
        &planning::RoundKey::from(&started),
        &json!({"questions":[fixture::question("style", 90)]}),
    )?;
    let waiting = fixture::session(&f.runtime)?;
    let resumed = planning::answer(
        &f.runtime,
        &planning::AnswerRequest {
            project_id: waiting.project_id,
            session_id: waiting.id,
            request_id: "wire-owner-answer".into(),
            expected_revision: waiting.revision,
            answers: [("style".into(), "只调整左眼窝。".into())].into(),
        },
    )?
    .session;
    let key = planning::RoundKey::from(&resumed);
    let original = canonical(&f, &key)?;
    let planned = round::context(&f.runtime, &key)?;
    let output = tempfile::tempdir()?;
    let launch = fake::launch(output.path(), "proposal", planned.clone())?;
    let (_sender, stop) = watch::channel(false);
    executor::run(&f.runtime, &key, launch, stop, &fake::notify())
        .await
        .map_err(anyhow::Error::msg)?;
    fake::assert_closed(output.path())?;
    let transcript = fake::transcript(output.path())?;
    let request = transcript
        .iter()
        .find(|m| m["method"] == "turn/start")
        .unwrap();
    let wire = request["params"]["input"][0]["text"].as_str().unwrap();
    let sent: Value = serde_json::from_str(wire)?;
    assert_eq!(sent, planned);
    assert_eq!(wire.as_bytes(), serde_json::to_vec(&planned)?);
    let original_bytes = serde_json::to_vec(&original)?.len();
    eprintln!(
        "Planning provider fixture: {original_bytes} -> {} UTF-8 bytes",
        wire.len()
    );
    assert!(wire.len() * 100 < original_bytes * 65);
    assert!(sent[FORMAT]
        .as_str()
        .unwrap()
        .contains("same object's last listed version"));
    let active = rows(&sent["project"]["objects"])
        .iter()
        .position(|object| object["id"] == "figure-0")
        .unwrap();
    let after = &sent["project"]["objects"][active]["versions"];
    let before = &original["project"]["objects"][active]["versions"];
    assert_eq!(after[0], before[0], "pinned baseline must stay literal");
    assert_eq!(after[4], before[4], "newest manifest must stay literal");
    assert_eq!(
        after[1]["manifest"]["files"][1][REFERENCE],
        "models/角色/asset-00.bin"
    );
    assert_eq!(
        after[1]["manifest"]["files"][0], before[1]["manifest"]["files"][0],
        "the same path with changed evidence must stay literal even when reordered"
    );
    assert_eq!(expand(sent), original);

    let frozen = store::transact(&f.runtime, &key.project_id, |db| {
        Ok(store::read(db, &key.project_id, &key.session_id)?.context)
    })?;
    assert_eq!(frozen, original["project"]);
    assert_eq!(
        fixture::session(&f.runtime)?.status,
        planning::Status::Proposed
    );
    Ok(())
}

#[test]
fn unhelpful_history_uses_the_original_provider_shape() -> Result<()> {
    let f = Fixture::new()?;
    object(&f, "unique-rows", 5, 0, 18)?;
    object(&f, "small-savings", 2, 1, 0)?;
    let key = planning::RoundKey::from(&planning::start(&f.runtime, &fixture::input())?.session);
    let original = canonical(&f, &key)?;
    assert_eq!(round::context(&f.runtime, &key)?, original);
    assert!(original.get(FORMAT).is_none());
    Ok(())
}

fn history_pair(id: &str, row: &Value, latest_status: &str) -> Value {
    json!({
        "id": id,
        "versions": [
            {"versionId":format!("{id}-v1"),"manifest":{"schemaVersion":1,"status":"accepted","files":[row]}},
            {"versionId":format!("{id}-v2"),"manifest":{"schemaVersion":1,"status":latest_status,"files":[row]}}
        ]
    })
}

const WIRE_ENCODING: &str = concat!(
    "An older manifest file entry with sameFileAsNewest is the exact full file row ",
    "with that path in the same object's last listed version. Use literal rows as-is. ",
    "This does not change version IDs, order, or acceptance.",
);

#[test]
fn history_alias_uses_exact_escape_and_marker_overhead_at_inclusive_threshold() -> Result<()> {
    let path = "角色/\"模型\"\\组件/🦝\n\u{1}.glb";
    for marker in [None, Some(json!({"备注":"旧标记🦝\n"})), Some(Value::Null)] {
        for target in [0, 1023, 1024, 1025] {
            let row = json!({"path":path,"role":"材质\n\"source\"","bytes":0,"sha256":"00"});
            let mut original = json!({
                "project":{"objects":[history_pair("test", &row, "accepted")]},
                "untouched":"中文 \"数据\" 字段\n"
            });
            if let Some(marker) = &marker {
                original["historyFileEncoding"] = marker.clone();
            }
            let mut aliased = original.clone();
            aliased["project"]["objects"][0]["versions"][0]["manifest"]["files"][0] =
                json!({"sameFileAsNewest":path});
            aliased["historyFileEncoding"] = json!(WIRE_ENCODING);
            let difference = serde_json::to_vec(&original)?.len() as i128
                - serde_json::to_vec(&aliased)?.len() as i128;
            let padding = usize::try_from(target - difference)?;
            // The same role appears twice unencoded and once when the old
            // row is aliased, so ASCII padding adds that many saved bytes.
            let role = format!("材质\n\"source\"{}", "x".repeat(padding));
            for version in 0..2 {
                original["project"]["objects"][0]["versions"][version]["manifest"]["files"][0]
                    ["role"] = json!(role);
            }
            aliased["project"]["objects"][0]["versions"][1]["manifest"]["files"][0]["role"] =
                json!(role);
            let literal = serde_json::to_vec(&original)?;
            let aliased = serde_json::to_vec(&aliased)?;
            assert_eq!(literal.len() as i128 - aliased.len() as i128, target);
            assert_eq!(
                serde_json::to_vec(&compact(original)?)?,
                if target >= 1024 { aliased } else { literal },
                "wrong wire shape at {target} B with existing marker={}",
                marker.is_some()
            );
        }
    }
    Ok(())
}

#[test]
fn history_alias_preserves_bad_and_pinned_peers_without_losing_valid_overlap() -> Result<()> {
    let path = "assets/街景/角色.glb";
    let row = json!({"path":path,"role":"s".repeat(4000),"bytes":11,"sha256":"00"});
    let mut duplicate = history_pair("bad-duplicate", &row, "accepted");
    duplicate["versions"][0]["manifest"]["files"] = json!([row, row]);
    let mut schema = history_pair("bad-schema", &row, "accepted");
    schema["versions"][0]["manifest"]["schemaVersion"] = json!(2);
    let mut missing = history_pair("bad-fields", &row, "accepted");
    missing["versions"][0]["manifest"]["files"][0]
        .as_object_mut()
        .unwrap()
        .remove("sha256");

    let original = json!({
        "draft":{"tasks":[{"baseline":{"selectedVersionId":"draft-v1"}}]},
        "project":{
            "tasks":[{"identity":{"baseline":{"selectedVersionId":"task-v1"}}}],
            "runs":[
                {"status":"running","baselineVersionId":"active-v1"},
                {"status":"accepted","baselineVersionId":"settled-v1"}
            ],
            "objects":[
                duplicate,schema,missing,history_pair("sole", &row, "captured"),
                history_pair("draft", &row, "accepted"),history_pair("task", &row, "accepted"),
                history_pair("active", &row, "accepted"),history_pair("settled", &row, "accepted")
            ]
        }
    });
    let mut expected = original.clone();
    expected["project"]["objects"][7]["versions"][0]["manifest"]["files"][0] =
        json!({"sameFileAsNewest":path});
    expected["historyFileEncoding"] = json!(WIRE_ENCODING);
    assert_eq!(
        serde_json::to_vec(&compact(original.clone())?)?,
        serde_json::to_vec(&expected)?
    );

    let mut rejected_only = original;
    rejected_only["historyFileEncoding"] = Value::Null;
    rejected_only["project"]["objects"]
        .as_array_mut()
        .unwrap()
        .pop();
    assert_eq!(compact(rejected_only.clone())?, rejected_only);
    Ok(())
}
