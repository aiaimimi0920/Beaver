use super::{
    call, claim, commit_input, dispatch, draft_input, owned_input, read, run, task, Fixture,
};
use crate::business_effects::data_effects;
use anyhow::Result;
use beaver_core::{scheduler::Scheduler, scheduler_runtime::TaskRuntime};
use serde_json::json;
use std::{sync::Arc, time::Duration};
use tokio::sync::mpsc;

fn fixture() -> Result<Fixture> {
    let f = Fixture::new()?;
    let mut draft = draft_input();
    let plan = &mut draft["plan"];
    plan["objects"]
        .as_array_mut()
        .unwrap()
        .push(json!({"id":"rival","name":"Rival"}));
    let tasks = plan["tasks"].as_array_mut().unwrap();
    for (index, task) in tasks.iter_mut().enumerate() {
        task["position"] = json!(index * 10);
    }
    tasks.extend([
        json!({
            "id":"dependent","granularity":"medium","position":30,"title":"Dependent",
            "prompt":"Use accepted hero work","acceptance":"Hero ready","objectId":"rival",
            "dependsOn":["medium"],"baseline":{"basePolicy":"empty"}
        }),
        json!({
            "id":"dependent-fine","granularity":"fine","position":31,"title":"Attach",
            "prompt":"Attach hero","acceptance":"Attached","objectId":"rival",
            "parentTaskId":"dependent","stageId":"attach"
        }),
        json!({
            "id":"followup","granularity":"medium","position":40,"title":"Follow up",
            "prompt":"Improve hero","acceptance":"Improved","objectId":"hero",
            "baseline":{"basePolicy":"empty"}
        }),
        json!({
            "id":"followup-fine","granularity":"fine","position":41,"title":"Polish",
            "prompt":"Polish hero","acceptance":"Polished","objectId":"hero",
            "parentTaskId":"followup","stageId":"polish"
        }),
    ]);
    call(&f, "objectTask.saveDraft", &draft)?;
    call(&f, "objectTask.commit", &commit_input())?;
    call(
        &f,
        "objectTask.enqueue",
        &json!({"projectId":"p","taskIds":["medium","dependent","followup"]}),
    )?;
    Ok(f)
}

#[tokio::test]
async fn committed_queue_cancellation_wakes_the_unblocked_successor() -> Result<()> {
    for mode in ["planned", "claim"] {
        let f = fixture()?;
        let (method, input, invalid) = if mode == "planned" {
            let before = read(&f, "objectTask.snapshot")?;
            let medium = task(&before, "medium");
            call(
                &f,
                "objectTask.setPaused",
                &json!({
                    "projectId":"p","taskId":"medium","objectId":"hero",
                    "runId":run(&before,"medium")["id"],"requestId":"pause-head",
                    "expectedTaskRevision":medium["revision"],"expectedControlRevision":0,
                    "paused":true
                }),
            )?;
            let input = json!({
                "projectId":"p","taskId":"medium","requestId":"cancel-head",
                "expectedTaskRevision":medium["revision"],
                "expectedPlanRevision":before["planRevision"]
            });
            let mut invalid = input.clone();
            invalid["expectedPlanRevision"] = json!(0);
            ("objectTask.cancelPlanned", input, invalid)
        } else {
            let owned = claim(&f)?;
            assert_eq!(owned["task"]["id"], "medium");
            let input = owned_input(&owned);
            let mut invalid = input.clone();
            invalid["claimToken"] = json!("stale");
            ("objectTask.cancelClaim", input, invalid)
        };

        let runtime = TaskRuntime::from_project(f.router.runtime_for_project("p")?);
        let (started, mut observed) = mpsc::unbounded_channel::<String>();
        let scheduler = Scheduler::start_with_objects(
            Arc::new(move || Ok(vec![runtime.clone()])),
            Arc::new(|_, _| panic!("the fixture has no legacy tasks")),
            Arc::new(move |attempt, _| {
                let _ = started.send(attempt.preparation.medium.id.clone());
                Err("fixture does not start a provider".into())
            }),
            Arc::new(|| {}),
            Arc::new(|| Ok(1)),
        );
        scheduler
            .synchronize("idle-barrier".into())
            .await
            .map_err(anyhow::Error::msg)?;
        assert!(observed.try_recv().is_err(), "head must initially block");

        let effects = data_effects(method);
        let failed = dispatch(&f.router, method, Some(&invalid)).expect("cancellation method");
        assert!(failed.is_err(), "stale cancellation must fail");
        effects
            .wake_after_success(&failed, || panic!("failed cancellation must not wake"))
            .map_err(anyhow::Error::msg)?;

        let committed = dispatch(&f.router, method, Some(&input)).expect("cancellation method");
        effects
            .wake_after_success(&committed, || scheduler.wake())
            .map_err(anyhow::Error::msg)?;
        committed.map_err(anyhow::Error::msg)?;
        // Do not poll via Scheduler methods; that would itself trigger a claim
        // pass and hide a missing wake. Only observe the mock and query storage.
        let launched = tokio::time::timeout(Duration::from_secs(5), observed.recv()).await;
        scheduler.shutdown().await.map_err(anyhow::Error::msg)?;
        assert_eq!(launched?.as_deref(), Some("followup"), "{mode}");
        assert!(observed.try_recv().is_err(), "no additional launches");
        let snapshot = read(&f, "objectTask.snapshot")?;
        assert_eq!(task(&snapshot, "medium")["status"], "cancelled");
        assert_eq!(task(&snapshot, "dependent")["status"], "planned");
        let queue = read(&f, "objectTask.queue")?;
        assert!(queue
            .as_array()
            .unwrap()
            .iter()
            .any(|entry| { entry["taskId"] == "dependent" && entry["state"] == "queued" }));
    }
    Ok(())
}
