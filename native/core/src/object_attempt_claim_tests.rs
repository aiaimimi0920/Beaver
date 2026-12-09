use super::{
    attempt_fixture::*,
    commit::{commit, save, task},
    queue_fixture,
};
use crate::{
    object_attempt,
    object_catalog_test_fixture::Fixture,
    object_framework::Baseline,
    object_run_preparation, object_task_queue,
    object_task_types::{Granularity, ObjectProposal, PlanProposal},
    scheduler::ParallelLimit,
    scheduler_runtime::TaskRuntime,
    scheduler_runtime_ops::ActiveSlot,
    scheduler_work::{self, Batch, Work},
};
use anyhow::Result;
use serde_json::json;
use std::sync::Arc;

fn claim(runtimes: &[TaskRuntime], active: &[ActiveSlot<'_>], limit: usize) -> Result<Batch> {
    let limit: ParallelLimit = Arc::new(move || Ok(limit));
    scheduler_work::claim(runtimes, active, &limit, true, "scheduler", false)
        .map_err(anyhow::Error::msg)
}

#[test]
fn later_claim_failure_preserves_the_earlier_preparation_capability() -> Result<()> {
    let fixture = fixture()?;
    queue_fixture::enqueue(&fixture, &["head", "independent"])?;
    let run_id = task_record(&fixture, "independent")?.run_id.unwrap();
    mutate(
        &fixture,
        "object_run",
        &run_id,
        "/mediumTaskId",
        json!("wrong"),
    )?;
    let mut batch = claim(
        &[TaskRuntime::from_project(fixture.runtime.clone())],
        &[],
        2,
    )?;
    assert!(batch
        .failure
        .unwrap()
        .contains("OBJECT_TASK_MEDIUM_RUN_MISMATCH"));
    assert_eq!(batch.claimed.len(), 1);
    let Work::Object(preparation) = batch.claimed.remove(0).work else {
        panic!("object work routed to legacy execution");
    };
    assert_eq!(preparation.record().medium.id, "head");
    let lease = object_attempt::start(&fixture.runtime, preparation)?.unwrap();
    assert_eq!(lease.record().fine.id, "fine-a");
    assert_eq!(task_record(&fixture, "head")?.status, "running");
    assert_eq!(task_record(&fixture, "independent")?.status, "planned");
    Ok(())
}

#[test]
fn duplicate_project_runtimes_count_one_running_object_and_claim_once() -> Result<()> {
    let fixture = fixture()?;
    let lease = start(&fixture)?;
    queue_fixture::enqueue(&fixture, &["independent"])?;
    let runtime = TaskRuntime::from_project(fixture.runtime.clone());
    let slot = ActiveSlot::object(&runtime, &lease.record().preparation);
    let batch = claim(&[runtime.clone(), runtime.clone()], &[slot], 2)?;
    assert!(batch.failure.is_none());
    assert_eq!(batch.claimed.len(), 1);
    assert_eq!(
        batch.claimed[0].work.id(),
        scheduler_work::object_key("project-1", "independent")
    );
    assert_eq!(task_record(&fixture, "next")?.status, "planned");
    assert_eq!(fixture.count("object_run_preparation")?, 2);
    Ok(())
}

#[test]
fn legacy_running_work_and_active_workers_share_the_object_slot_limit() -> Result<()> {
    let fixture = fixture()?;
    let lease = start(&fixture)?;
    queue_fixture::enqueue(&fixture, &["independent"])?;
    fixture.runtime.store().lock().unwrap().put(
        "task",
        "legacy",
        &json!({"id":"legacy","projectId":"project-1","status":"running"}),
    )?;
    let runtimes = [TaskRuntime::from_project(fixture.runtime.clone())];
    assert!(claim(&runtimes, &[], 2)?.claimed.is_empty());
    let legacy = ActiveSlot::legacy(&runtimes[0], "legacy");
    let object = ActiveSlot::object(&runtimes[0], &lease.record().preparation);
    let not_in_store = ActiveSlot::legacy(&runtimes[0], "closing-worker");
    assert!(claim(&runtimes, &[legacy, object, not_in_store], 3)?
        .claimed
        .is_empty());
    let batch = claim(&runtimes, &[legacy, object], 3)?;
    assert!(batch.failure.is_none());
    assert_eq!(batch.claimed.len(), 1);
    assert_eq!(
        batch.claimed[0].work.id(),
        scheduler_work::object_key("project-1", "independent")
    );
    Ok(())
}

#[test]
fn disjoint_durable_and_preparing_object_writers_reserve_two_slots() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut plan = PlanProposal::default();
    for (index, (object_id, medium_id, fine_id)) in [
        ("model-a", "detached", "mesh-a"),
        ("model-b", "preparing", "mesh-b"),
        ("model-c", "candidate", "mesh-c"),
    ]
    .into_iter()
    .enumerate()
    {
        plan.objects.push(ObjectProposal {
            id: object_id.into(),
            name: object_id.into(),
            category: "character".into(),
        });
        let mut medium = task(medium_id, Granularity::Medium, Some(object_id), None, None);
        medium.baseline = Some(Baseline::Empty {});
        medium.position = (index * 2) as u64;
        let mut fine = task(
            fine_id,
            Granularity::Fine,
            Some(object_id),
            Some(medium_id),
            Some("mesh"),
        );
        fine.position = medium.position + 1;
        plan.tasks.extend([medium, fine]);
    }
    save(&fixture, "mixed-slots", 0, plan)?;
    commit(&fixture, "commit-mixed-slots", "mixed-slots", 0)?;
    queue_fixture::enqueue(&fixture, &["detached", "preparing", "candidate"])?;
    let detached =
        object_run_preparation::claim_next(&fixture.runtime, "project-1", "old-scheduler")?
            .unwrap();
    assert_eq!(detached.record().medium.id, "detached");
    drop(object_attempt::start(&fixture.runtime, detached)?.unwrap());
    let runtime = TaskRuntime::from_project(fixture.runtime.clone());
    // The first claim pass leaves a real claimed preparation capability in
    // memory; its worker has not yet reached the claimed -> running write.
    let preparing = claim(std::slice::from_ref(&runtime), &[], 2)?;
    assert!(preparing.failure.is_none());
    assert_eq!(preparing.claimed.len(), 1);
    assert_eq!(
        preparing.claimed[0].work.id(),
        scheduler_work::object_key("project-1", "preparing")
    );
    let queue = object_task_queue::list(&fixture.runtime, "project-1")?;
    assert_eq!(
        queue
            .iter()
            .map(|entry| entry.state.as_str())
            .collect::<Vec<_>>(),
        ["running", "claimed", "queued"]
    );

    let Work::Object(writer) = &preparing.claimed[0].work else {
        panic!("fixture must own a preparation claim")
    };
    let slot = ActiveSlot::object(&preparing.claimed[0].runtime, writer.record());
    let late = claim(&[runtime], &[slot], 2)?;
    assert!(late.failure.is_none());
    assert_eq!(
        late.claimed.len(),
        0,
        "the durable detached writer and preparing worker together fill capacity"
    );
    assert_eq!(
        object_task_queue::list(&fixture.runtime, "project-1")?,
        queue
    );
    Ok(())
}

#[test]
fn writer_identity_and_store_must_match_before_counting_overlap() -> Result<()> {
    let fixture = fixture()?;
    let lease = start(&fixture)?;
    queue_fixture::enqueue(&fixture, &["independent"])?;
    let runtime = TaskRuntime::from_project(fixture.runtime.clone());
    let runtimes = std::slice::from_ref(&runtime);
    let replacement = Fixture::new()?;
    let other_store = TaskRuntime::from_project(replacement.runtime.clone()).draining();
    let writer = &lease.record().preparation;
    let mut wrong_generation = writer.clone();
    wrong_generation.generation += 1;
    let mut wrong_claim = writer.clone();
    wrong_claim.claim_token = "previous-token".into();
    let mut wrong_owner = writer.clone();
    wrong_owner.owner = "previous-owner".into();
    for (case, slot) in [
        ("another Store", ActiveSlot::object(&other_store, writer)),
        (
            "generation",
            ActiveSlot::object(&runtime, &wrong_generation),
        ),
        ("claim token", ActiveSlot::object(&runtime, &wrong_claim)),
        ("owner", ActiveSlot::object(&runtime, &wrong_owner)),
        ("role", ActiveSlot::legacy(&runtime, &writer.medium.id)),
    ] {
        let batch = claim(runtimes, &[slot], 2)?;
        assert!(batch.failure.is_none());
        assert!(batch.claimed.is_empty(), "{case} is not one writer");
    }
    let matching = ActiveSlot::object(&runtime, writer);
    let batch = claim(runtimes, &[matching], 2)?;
    assert_eq!(batch.claimed.len(), 1);
    assert_eq!(
        batch.claimed[0].work.id(),
        scheduler_work::object_key("project-1", "independent")
    );
    Ok(())
}

#[test]
fn duplicate_physical_handle_does_not_double_count_legacy_running_row() -> Result<()> {
    let fixture = fixture()?;
    queue_fixture::enqueue(&fixture, &["independent"])?;
    fixture.runtime.store().lock().unwrap().put(
        "task",
        "legacy",
        &json!({"id":"legacy","projectId":"project-1","status":"running"}),
    )?;
    let runtime = TaskRuntime::from_project(fixture.runtime.clone());
    let batch = claim(&[runtime.clone(), runtime], &[], 2)?;
    assert!(batch.failure.is_none());
    assert_eq!(batch.claimed.len(), 1);
    assert_eq!(
        batch.claimed[0].work.id(),
        scheduler_work::object_key("project-1", "independent")
    );
    Ok(())
}
