use super::*;
use crate::{
    object_attempt,
    object_catalog_test_fixture::Fixture,
    object_run_preparation, object_task_planning as planning,
    object_task_planning_executor as executor, object_task_planning_fixture as fixture,
    object_task_planning_round::{context, propose},
    object_task_planning_rpc_fixture as fake,
    object_task_planning_types::{RoundKey, Status},
    object_tasks,
};
use tokio::sync::watch;

fn saved(f: &Fixture, plan: &PlanProposal) -> Result<object_tasks::Draft> {
    object_tasks::save_draft(
        &f.runtime,
        &object_tasks::SaveDraftRequest {
            project_id: "project-1".into(),
            draft_id: "main".into(),
            expected_revision: 0,
            expected_plan_revision: 0,
            plan: plan.clone(),
        },
    )
}

fn adopt(f: &Fixture) -> Result<object_tasks::Draft> {
    let proposed = fixture::session(&f.runtime)?;
    let adopted = planning::adopt(&f.runtime, &fixture::command(&proposed, "adopt-plan"))?;
    Ok(adopted.adopted_draft.unwrap())
}

fn commit(f: &Fixture, draft: &object_tasks::Draft) -> Result<object_tasks::CommitReceipt> {
    object_tasks::commit(
        &f.runtime,
        &object_tasks::CommitRequest {
            project_id: draft.project_id.clone(),
            request_id: "commit-plan".into(),
            draft_id: draft.id.clone(),
            expected_draft_revision: draft.revision,
            expected_plan_revision: draft.plan_revision,
        },
    )
}

#[tokio::test]
async fn model_corrects_deadlocking_stage_edges_in_the_same_round_and_first_worker_can_start(
) -> Result<()> {
    let f = Fixture::new()?;
    let started = planning::start(&f.runtime, &fixture::input())?.session;
    let key = RoundKey::from(&started);
    let output = tempfile::tempdir()?;
    let launch = fake::launch(
        output.path(),
        "stage-order-correction",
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
        1,
    );
    for (id, code, target) in [
        (100, "OBJECT_PLANNING_FINE_ORDER", "hero-mesh"),
        (101, "OBJECT_PLANNING_FINE_PARENT_DEPENDENCY", "make-hero"),
    ] {
        let reply = transcript.iter().find(|frame| frame["id"] == id).unwrap();
        assert_eq!(reply["result"]["success"], false);
        let reason = reply["result"]["contentItems"][0]["text"].as_str().unwrap();
        assert!(reason.contains(code), "{reason}");
        assert!(reason.contains("hero-polish"), "{reason}");
        assert!(reason.contains(target), "{reason}");
        assert!(reason.contains("this same round"), "{reason}");
    }

    let proposed = fixture::session(&f.runtime)?;
    assert_eq!(proposed.status, Status::Proposed);
    assert_eq!(proposed.round, started.round);
    // Two RPC identity binds and the corrected proposal; no rejected writes.
    assert_eq!(proposed.revision, started.revision + 3);
    assert_eq!(f.count("object_task")?, 0);
    assert!(object_tasks::get_draft(&f.runtime, "project-1", "main")?.is_none());
    let draft = adopt(&f)?;
    commit(&f, &draft)?;

    object_tasks::enqueue(&f.runtime, "project-1", &["make-hero".into()])?;
    let claim = object_run_preparation::claim_next(&f.runtime, "project-1", "order-fixture")?
        .expect("committed medium is claimable");
    let lease = object_attempt::start(&f.runtime, claim)?.expect("earliest fine can start");
    assert_eq!(lease.record().fine.id, "hero-mesh");
    let polish = object_tasks::get_task(&f.runtime, "project-1", "hero-polish")?.unwrap();
    assert_eq!(polish.position, 20);
    assert_eq!(polish.depends_on, ["hero-mesh"]);
    Ok(())
}

#[test]
fn existing_committed_siblings_use_id_ties_but_cross_medium_edges_keep_their_own_order(
) -> Result<()> {
    let f = Fixture::new()?;
    let plan = fixture::stage_order_proposal();
    let committed = commit(&f, &saved(&f, &plan)?)?;
    let mut input = fixture::input();
    input.draft_id = "next".into();
    input.expected_plan_revision = committed.plan_revision;
    let started = planning::start(&f.runtime, &input)?.session;
    let key = RoundKey::from(&started);
    let mut next = plan.tasks[2].clone();
    next.id = "aaa-followup".into();
    next.stage_id = Some("followup".into());
    next.position = 10;
    let mut proposed = PlanProposal {
        tasks: vec![next],
        ..Default::default()
    };
    let err = propose(&f.runtime, &key, proposed.clone())
        .unwrap_err()
        .to_string();
    assert!(err.contains("OBJECT_PLANNING_FINE_ORDER"), "{err}");
    assert!(err.contains("aaa-followup"), "{err}");

    proposed.tasks[0].id = "hero-next".into();
    let mut other = other_medium();
    let mut fine = plan.tasks[2].clone();
    fine.id = "other-fine".into();
    fine.object_id = Some("other".into());
    fine.parent_task_id = Some("make-other".into());
    fine.position = 0;
    fine.depends_on = vec!["hero-polish".into()];
    other.tasks.push(fine);
    proposed.objects.extend(other.objects);
    proposed.tasks.extend(other.tasks);
    propose(&f.runtime, &key, proposed)?;
    let proposed = planning::get(&f.runtime, "project-1", "next")?.unwrap();
    assert_eq!(proposed.status, Status::Proposed);
    assert_eq!(proposed.proposal.unwrap().tasks[0].position, 10);
    Ok(())
}

#[test]
fn unrelated_planner_addition_does_not_reclassify_a_legacy_manual_order() -> Result<()> {
    let f = Fixture::new()?;
    let mut manual = fixture::stage_order_proposal();
    manual.tasks[1].position = 30;
    let draft = saved(&f, &manual)?;
    let mut input = fixture::input();
    input.expected_draft_revision = draft.revision;
    let started = planning::start(&f.runtime, &input)?.session;
    propose(&f.runtime, &RoundKey::from(&started), other_medium())?;
    let adopted = adopt(&f)?;
    assert!(adopted.plan.tasks.starts_with(&manual.tasks));
    commit(&f, &adopted)?;
    Ok(())
}

fn other_medium() -> PlanProposal {
    let mut plan = fixture::stage_order_proposal();
    plan.objects[0].id = "other".into();
    plan.tasks.truncate(1);
    plan.tasks[0].id = "make-other".into();
    plan.tasks[0].object_id = Some("other".into());
    plan.assumptions.clear();
    plan
}
