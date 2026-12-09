use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_task_planning as planning,
    object_task_planning_executor as executor, object_task_planning_fixture as fixture,
    object_task_planning_round as round, object_task_planning_rpc_fixture as fake,
    object_task_planning_store as repository, object_tasks,
};
use anyhow::{ensure, Context};
use tokio::sync::watch;

fn inverse(mut wire: Value) -> Result<Value> {
    let mode = wire
        .as_object_mut()
        .context("wire envelope")?
        .remove(FORMAT);
    let rows = wire["project"]["tasks"].as_array().context("task rows")?;
    let mut tasks = BTreeMap::new();
    let mut indexed = BTreeMap::new();
    for (index, task) in rows.iter().enumerate() {
        let id = item_id(task, "id").context("task id")?;
        ensure!(tasks.insert(id, task).is_none(), "duplicate task id");
        indexed.insert(id, index);
    }
    let refs: Vec<_> = rows
        .iter()
        .enumerate()
        .filter_map(|(index, task)| {
            task.get(REFERENCE)
                .map(|reference| (index, task, reference))
        })
        .collect();
    if refs.is_empty() {
        ensure!(mode.is_none(), "unexpected owner-brief encoding");
        return Ok(wire);
    }
    ensure!(mode == Some(format()), "unsupported owner-brief encoding");
    let draft =
        index(wire["draft"]["tasks"].as_array().context("draft rows")?).context("draft shape")?;
    let runs =
        index(wire["project"]["runs"].as_array().context("run rows")?).context("run shape")?;
    let protected = protected_ids(&draft, &tasks, &runs).context("unsupported task scope")?;
    let mut restore = Vec::new();
    for (offset, task, reference) in refs {
        let task_id = item_id(task, "id").context("target id")?;
        let anchor_id = reference.as_str().context("anchor id")?;
        let anchor = tasks.get(anchor_id).context("missing anchor")?;
        ensure!(indexed[anchor_id] < offset, "anchor must precede target");
        ensure!(
            task["granularity"] == "medium"
                && anchor["granularity"] == "medium"
                && !protected.contains(task_id)
                && !protected.contains(anchor_id)
                && closed(task, &tasks, &runs)
                && closed(anchor, &tasks, &runs)
                && anchor.get(REFERENCE).is_none(),
            "invalid historical owner-brief anchor or target"
        );
        let local = task["prompt"].as_str().context("missing local prompt")?;
        ensure!(
            !local.is_empty() && !local.contains(MARKER),
            "invalid local prompt"
        );
        let (_, suffix) = split(anchor["prompt"].as_str().context("missing anchor prompt")?)
            .context("invalid canonical owner-brief suffix")?;
        restore.push((offset, format!("{local}{suffix}")));
    }
    for (offset, prompt) in restore {
        let task = wire["project"]["tasks"][offset].as_object_mut().unwrap();
        task.remove(REFERENCE);
        task.insert("prompt".into(), json!(prompt));
    }
    Ok(wire)
}

fn history(count: usize, active: usize) -> (Vec<Value>, Vec<Value>) {
    let mut tasks = Vec::new();
    let mut runs = Vec::new();
    let suffix = String::from(OWNER_BRIEF_HEADER)
        + "在项目中补齐可编辑主角形状，只做列明的网格，不修改骨骼、材质或导入新素材。 Keep topology editable; unchanged poses, texture paths and rig relationships are required.\n\nOverall acceptance:\n正侧背五视角，保留原UV和闭眼轮廓，保持可编辑性。 Compare the exact original; no asset swap.\n\nClarification:\n先改哪些动作？\nOwner answer:\n优先修闭眼，保留原材质 \"cloth\" 及其路径 assets\\cloth；不改头发。\n\nClarification:\n可调整骨骼吗？\nOwner answer:\nNo, use the same source mesh and rig, every unrelated joint unchanged.";
    for n in 0..count {
        let id = format!("stage-{n:02}");
        let object = format!("hero-{n:02}");
        let run = format!("run-{n:02}");
        let status = if n < count - active {
            "accepted"
        } else {
            "planned"
        };
        tasks.push(json!({
            "id":id,"position":n,"projectId":"project-1","granularity":"medium","title":"角色建模",
            "prompt":format!("Build editable mesh stage {n:02}.{suffix}"),
            "acceptance":"Only edit the relevant stage","objectId":object,
            "parentTaskId":null,"dependsOn":[],"runId":run,"stageId":null,
            "identity":{"schemaVersion":1,"layer":"medium","objectId":object,"baseline":{"basePolicy":"empty"}},
            "status":status,"revision":5
        }));
        runs.push(json!({
            "id":run,"projectId":"project-1","objectId":object,"mediumTaskId":id,
            "baselineVersionId":null,"status":status,"revision":5
        }));
    }
    (tasks, runs)
}

#[tokio::test]
async fn resumed_planning_sends_smaller_history_and_identical_current_evidence_and_reply(
) -> Result<()> {
    let f = Fixture::new()?;
    let (mut tasks, mut runs) = history(16, 4);
    tasks[0]["dependsOn"] = json!(["stage-01"]);
    tasks[1]["dependsOn"] = json!(["stage-02"]);
    runs[11]["status"] = json!("awaitingGate");
    // An old completed child does not make its closed medium active, and is always literal.
    let mut fine = tasks[7].clone();
    fine["id"] = json!("finished-fine");
    fine["granularity"] = json!("fine");
    fine["parentTaskId"] = json!("stage-07");
    fine["stageId"] = json!("mesh");
    fine["identity"] = json!({"schemaVersion":1,"layer":"fine","objectId":"hero-07",
        "mediumTaskId":"stage-07","runId":"run-07","stageId":"mesh"});
    tasks.push(fine);
    {
        let store = f.runtime.store();
        let store = store.lock().unwrap();
        for task in &tasks {
            store.put("object_task", task["id"].as_str().unwrap(), task)?;
        }
        for run in &runs {
            store.put("object_run", run["id"].as_str().unwrap(), run)?;
        }
    }
    let baseline = serde_json::from_value(json!({"tasks":[{
        "id":"current-scope","granularity":"coarse","title":"只修眼睛",
        "prompt":"Use the original cloth material; never change hair or import new assets.",
        "acceptance":"其他轮廓保持原样","dependsOn":["stage-00"]
    }]}))?;
    let draft = object_tasks::save_draft(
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
    input.expected_draft_revision = draft.revision;
    input.goal = "只修左眼，优先闭眼，禁止修改头发、材质或导入外部素材。".into();
    input.acceptance = "Compare all five views; keep the original materials.".into();
    let opened = planning::start(&f.runtime, &input)?.session;
    round::questions(
        &f.runtime,
        &planning::RoundKey::from(&opened),
        &json!({"questions":[fixture::question("style", 90)]}),
    )?;
    let waiting = fixture::session(&f.runtime)?;
    let answered = planning::answer(
        &f.runtime,
        &planning::AnswerRequest {
            project_id: "project-1".into(),
            session_id: waiting.id,
            request_id: "confirmed".into(),
            expected_revision: waiting.revision,
            answers: [("style".into(), "保持原材质，并优先处理左眼".into())].into(),
        },
    )?
    .session;
    round::finish(
        &f.runtime,
        &planning::RoundKey::from(&answered),
        planning::Status::Interrupted,
        "fixture",
    )?;
    let previous = fixture::session(&f.runtime)?;
    let resumed = planning::resume(&f.runtime, &fixture::command(&previous, "resume"))?.session;
    let key = planning::RoundKey::from(&resumed);
    let record = repository::transact(&f.runtime, &key.project_id, |db| {
        repository::active(db, &key.project_id, &key.session_id, &key.round_id)
    })?;
    let canonical = json!({"goal":record.session.input.goal,
        "acceptance":record.session.input.acceptance,"askRatio":record.session.input.ask_ratio,
        "draft":record.baseline,"project":record.context,"decisions":record.session.decisions});
    let sent = round::context(&f.runtime, &key)?;
    let output = tempfile::tempdir()?;
    let launch = fake::launch(output.path(), "repeat-question", sent.clone())?;
    let (_stop, stopped) = watch::channel(false);
    executor::run(&f.runtime, &key, launch, stopped, &fake::notify())
        .await
        .map_err(anyhow::Error::msg)?;
    fake::assert_closed(output.path())?;
    let transcript = fake::transcript(output.path())?;
    let mut frames = transcript
        .iter()
        .filter(|frame| frame["method"] == "turn/start");
    let text = frames.next().unwrap()["params"]["input"][0]["text"]
        .as_str()
        .unwrap();
    assert!(frames.next().is_none());
    let transmitted: Value = serde_json::from_str(text)?;
    assert_eq!(transmitted, sent);
    assert_eq!(transmitted[FORMAT]["version"], 1);
    for key in ["goal", "acceptance", "askRatio", "draft", "decisions"] {
        assert_eq!(transmitted[key], canonical[key]);
    }
    let old = canonical["project"]["tasks"].as_array().unwrap();
    let candidates = transmitted["project"]["tasks"].as_array().unwrap();
    for (literal, after) in old.iter().zip(candidates) {
        if matches!(
            literal["id"].as_str().unwrap(),
            "stage-00"
                | "stage-01"
                | "stage-02"
                | "stage-11"
                | "stage-12"
                | "stage-13"
                | "stage-14"
                | "stage-15"
                | "finished-fine"
        ) {
            assert_eq!(*literal, *after);
        }
    }
    assert!(candidates
        .iter()
        .any(|row| row["id"] == "stage-07" && row[REFERENCE] == "stage-03"));
    let original_bytes = serde_json::to_vec(&canonical)?;
    eprintln!(
        "Planning historical owner brief wire: {} -> {} bytes",
        original_bytes.len(),
        text.len()
    );
    assert!(text.len() + 4000 < original_bytes.len());
    assert_eq!(serde_json::to_vec(&inverse(transmitted)?)?, original_bytes);
    let reply = transcript.iter().find(|f| f["id"] == 100).unwrap();
    assert_eq!(reply["result"]["success"], true);
    let reply: Value =
        serde_json::from_str(reply["result"]["contentItems"][0]["text"].as_str().unwrap())?;
    assert_eq!(
        reply,
        json!({"answers":{"style":"保持原材质，并优先处理左眼"},"source":"user",
        "sources":{"style":"user"},"replayedQuestionIds":["style"]})
    );
    let frozen = repository::transact(&f.runtime, &key.project_id, |db| {
        Ok(repository::read(db, &key.project_id, &key.session_id)?.context)
    })?;
    assert_eq!(frozen, canonical["project"]);
    Ok(())
}

fn prompt(count: usize) -> Value {
    let (tasks, runs) = history(count, 0);
    json!({"draft":{"tasks":[]},"project":{"tasks":tasks,"runs":runs},"goal":"Current owner"})
}

#[test]
fn reserved_shape_and_small_gain_are_no_ops_even_with_repeated_suffixes() -> Result<()> {
    let mut small = prompt(2);
    for task in small["project"]["tasks"].as_array_mut().unwrap() {
        task["prompt"] = json!(format!("Local {OWNER_BRIEF_HEADER}Short goal"));
    }
    assert_eq!(compact(small.clone())?, small);
    let mut reserved = prompt(10);
    reserved["project"]["tasks"][3][REFERENCE] = json!("opaque-future-anchor");
    assert_eq!(compact(reserved.clone())?, reserved);
    let mut malformed = prompt(10);
    malformed["project"]["tasks"][3]["dependsOn"] = json!("future relationship shape");
    assert_eq!(compact(malformed.clone())?, malformed);
    Ok(())
}

#[test]
fn differing_or_ambiguous_suffixes_stay_literal_and_inverse_rejects_unknown_links() -> Result<()> {
    let mut old = prompt(10);
    old["project"]["tasks"][4]["prompt"] = json!(format!(
        "{}\nDetails differ",
        old["project"]["tasks"][4]["prompt"].as_str().unwrap()
    ));
    old["project"]["tasks"][5]["prompt"] = json!(format!(
        "{}{OWNER_BRIEF_HEADER}nested marker",
        old["project"]["tasks"][5]["prompt"].as_str().unwrap()
    ));
    old["project"]["tasks"][6]["identity"]["schemaVersion"] = json!(2);
    let encoded = compact(old.clone())?;
    for index in [4, 5, 6] {
        assert_eq!(
            encoded["project"]["tasks"][index],
            old["project"]["tasks"][index]
        );
    }
    assert_eq!(inverse(encoded.clone())?, old);
    let mut unknown = encoded.clone();
    unknown[FORMAT]["version"] = json!(2);
    assert!(inverse(unknown).is_err());
    let mut invalid = encoded;
    let rows = invalid["project"]["tasks"].as_array_mut().unwrap();
    let encoded = rows
        .iter_mut()
        .find(|row| row.get(REFERENCE).is_some())
        .unwrap();
    encoded[REFERENCE] = json!("does-not-exist");
    assert!(inverse(invalid).is_err());
    Ok(())
}
