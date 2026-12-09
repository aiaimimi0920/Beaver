use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_task_planning as planning,
    object_task_planning_executor as executor, object_task_planning_fixture as fixture,
    object_task_planning_round as round, object_task_planning_rpc_fixture as fake,
    object_task_planning_store as store, object_tasks,
};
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
