use super::*;
use crate::{
    object_attempt, object_attempt_callback, object_catalog_test_fixture::Fixture,
    object_run_preparation, object_task_planning as planning,
    object_task_planning_executor as executor, object_task_planning_fixture as fixture,
    object_task_planning_rpc_fixture as fake, object_tasks,
};
use tokio::sync::watch;

fn adopt_current(f: &Fixture) -> Result<object_tasks::Draft> {
    let proposed = fixture::session(&f.runtime)?;
    let adopted = planning::adopt(&f.runtime, &fixture::command(&proposed, "adopt-plan"))?;
    Ok(adopted.adopted_draft.unwrap())
}

fn commit(f: &Fixture, draft: &object_tasks::Draft) -> Result<()> {
    object_tasks::commit(
        &f.runtime,
        &object_tasks::CommitRequest {
            project_id: draft.project_id.clone(),
            request_id: "commit-plan".into(),
            draft_id: draft.id.clone(),
            expected_draft_revision: draft.revision,
            expected_plan_revision: draft.plan_revision,
        },
    )?;
    Ok(())
}

#[tokio::test]
async fn blank_fine_criterion_is_corrected_in_one_turn_and_reaches_the_claimed_worker() -> Result<()>
{
    let f = Fixture::new()?;
    let mut input = fixture::input();
    input.goal = "只修左眼，禁止修改头发、材质或导入外部素材。".into();
    input.acceptance = "对比五视角，其他部分与原版一致。".into();
    let started = planning::start(&f.runtime, &input)?.session;
    let key = RoundKey::from(&started);
    let output = tempfile::tempdir()?;
    let launch = fake::launch(
        output.path(),
        "fix-fine-criterion",
        context(&f.runtime, &key)?,
    )?;
    let (_stop, stopped) = watch::channel(false);
    executor::run(&f.runtime, &key, launch, stopped, &fake::notify())
        .await
        .map_err(anyhow::Error::msg)?;
    fake::assert_closed(output.path())?;
    let transcript = fake::transcript(output.path())?;
    assert_eq!(
        transcript
            .iter()
            .filter(|frame| frame["method"] == "turn/start")
            .count(),
        1
    );
    let rejection = transcript.iter().find(|frame| frame["id"] == 100).unwrap();
    assert_eq!(rejection["result"]["success"], false);
    let reason = rejection["result"]["contentItems"][0]["text"]
        .as_str()
        .unwrap();
    assert!(reason.contains("OBJECT_PLANNING_FINE_ACCEPTANCE_REQUIRED"));
    assert!(reason.contains("refine-left-eye"));
    assert!(reason.contains("Correct the proposal in this same round"));

    let proposed = fixture::session(&f.runtime)?;
    assert_eq!(proposed.status, Status::Proposed);
    assert_eq!(proposed.round, started.round);
    // Two RPC identity binds and the corrected proposal are the only writes.
    assert_eq!(proposed.revision, started.revision + 3);
    assert_eq!(f.count("object_task")?, 0);
    assert!(object_tasks::get_draft(&f.runtime, "project-1", "main")?.is_none());
    let draft = adopt_current(&f)?;
    commit(&f, &draft)?;

    object_tasks::enqueue(&f.runtime, "project-1", &["make-hero".into()])?;
    let claim = object_run_preparation::claim_next(&f.runtime, "project-1", "criterion-fixture")?
        .expect("committed medium is claimable");
    let lease = object_attempt::start(&f.runtime, claim)?.expect("fine stage is executable");
    let actual = object_attempt_callback::context(&f.runtime, &lease)?;
    assert_eq!(actual["fine"]["id"], "refine-left-eye");
    assert_eq!(
        actual["fine"]["acceptance"],
        "An editable mesh with two complete left-eyelid loops"
    );
    assert_eq!(actual["fine"]["prompt"], "Refine the left eye geometry");
    let medium = actual["medium"]["prompt"].as_str().unwrap();
    assert!(medium.contains(&input.goal));
    assert!(medium.contains(&input.acceptance));
    Ok(())
}

#[test]
fn existing_manual_draft_with_a_blank_fine_criterion_is_preserved() -> Result<()> {
    let f = Fixture::new()?;
    let baseline: PlanProposal = serde_json::from_value(json!({
        "objects":[{"id":"existing-model","name":"Earlier model"}],
        "tasks":[{
            "id":"manual-medium","granularity":"medium","objectId":"existing-model",
            "title":"Earlier scope","prompt":"Keep existing modeling instructions",
            "acceptance":"","baseline":{"basePolicy":"empty"}
        },{
            "id":"manual-fine","granularity":"fine","objectId":"existing-model",
            "parentTaskId":"manual-medium","stageId":"preserve",
            "title":"Earlier stage","prompt":"Preserve source model","acceptance":"　\n"
        }]
    }))?;
    let saved = object_tasks::save_draft(
        &f.runtime,
        &object_tasks::SaveDraftRequest {
            project_id: "project-1".into(),
            draft_id: "main".into(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: baseline.clone(),
        },
    )?;
    let mut input = fixture::input();
    input.expected_draft_revision = saved.revision;
    let started = planning::start(&f.runtime, &input)?.session;
    propose(&f.runtime, &RoundKey::from(&started), fixture::proposal())?;
    let adopted = adopt_current(&f)?;
    assert!(adopted.plan.tasks.starts_with(&baseline.tasks));
    commit(&f, &adopted)?;
    let stored = object_tasks::get_task(&f.runtime, "project-1", "manual-fine")?.unwrap();
    assert_eq!(stored.acceptance, baseline.tasks[1].acceptance);
    Ok(())
}
