use super::super::commit::{commit, save, task};
use super::{
    attempts, object_task_queue, queue_fixture, scheduler, scheduler_work, task_record, workspace,
};
use crate::{
    object_attempt::{self, State},
    object_attempt_launch::Factory,
    object_catalog_test_fixture::Fixture,
    object_framework::Baseline,
    object_run_preparation,
    object_run_recovery::{self as recovery, resume, VerifyRequest},
    object_task_types::{Granularity, ObjectProposal, PlanProposal},
    project_work_gate::ProjectWorkGate,
    scheduler::Scheduler,
    scheduler_runtime::TaskRuntime,
    store::Store,
};
use anyhow::Result;
use std::{
    fs,
    future::{poll_fn, Future},
    sync::{atomic::AtomicBool, Arc, Mutex},
    task::Poll,
    time::Duration,
};

fn fixture() -> Result<Fixture> {
    let fixture = Fixture::new()?;
    let mut plan = PlanProposal::default();
    for (index, (object, medium, fine)) in [
        ("obj-a", "first-resume", "fine-a"),
        ("obj-b", "second-resume", "fine-b"),
        ("obj-c", "ordinary-first", "fine-c"),
        ("obj-d", "ordinary-second", "fine-d"),
    ]
    .into_iter()
    .enumerate()
    {
        plan.objects.push(ObjectProposal {
            id: object.into(),
            name: object.into(),
            category: "character".into(),
        });
        let mut medium_task = task(medium, Granularity::Medium, Some(object), None, None);
        medium_task.baseline = Some(Baseline::Empty {});
        medium_task.position = (index * 2) as u64;
        let mut fine_task = task(
            fine,
            Granularity::Fine,
            Some(object),
            Some(medium),
            Some("mesh"),
        );
        fine_task.position = medium_task.position + 1;
        plan.tasks.extend([medium_task, fine_task]);
    }
    save(&fixture, "resume-capacity", 0, plan)?;
    commit(&fixture, "commit-resume-capacity", "resume-capacity", 0)?;
    Ok(fixture)
}

fn stop_and_authorize(fixture: &Fixture, medium: &str) -> Result<resume::Request> {
    let prepared =
        object_run_preparation::claim_next(&fixture.runtime, "project-1", "prior")?.unwrap();
    assert_eq!(prepared.record().medium.id, medium);
    let lease = object_attempt::start(&fixture.runtime, prepared)?.unwrap();
    fs::write(
        workspace(fixture, lease.record())?.join("partial.txt"),
        medium,
    )?;
    object_attempt::finish(
        &fixture.runtime,
        lease,
        State::Interrupted,
        None,
        &AtomicBool::new(false),
    )?;
    let lookup = || recovery::get(&fixture.runtime, "project-1", medium);
    let input = VerifyRequest {
        project_id: "project-1".into(),
        request_id: format!("verify-{medium}"),
        target: lookup()?.unwrap().target,
    };
    recovery::verify(&fixture.runtime, &input, false)?;
    let view = lookup()?.unwrap();
    assert!(view.can_resume);
    Ok(resume::Request {
        project_id: input.project_id,
        request_id: format!("retry-{medium}"),
        target: view.target,
        verification_request_id: input.request_id,
        advance: None,
        rework: None,
    })
}

#[tokio::test]
async fn two_resumes_share_one_slot_and_release_the_ordinary_fifo_on_finish() -> Result<()> {
    let f = fixture()?;
    queue_fixture::enqueue(&f, &["first-resume", "second-resume"])?;
    let first = stop_and_authorize(&f, "first-resume")?;
    let second = stop_and_authorize(&f, "second-resume")?;
    let (started, mut observed) = tokio::sync::mpsc::unbounded_channel::<String>();
    let (finish, finish_requested) = std::sync::mpsc::channel::<()>();
    let finish_requested = Mutex::new(finish_requested);
    let factory: Factory = Arc::new(move |attempt, _| {
        let medium = &attempt.preparation.medium.id;
        let _ = started.send(medium.clone());
        if medium == "first-resume" {
            let _ = finish_requested
                .lock()
                .unwrap()
                .recv_timeout(Duration::from_secs(10));
        }
        Err("fixture starts no model process".into())
    });
    let scheduler = scheduler(&f, factory, 1, Arc::default());
    scheduler
        .synchronize("idle-barrier".into())
        .await
        .map_err(anyhow::Error::msg)?;

    // Enqueue both commands without yielding the current-thread executor.
    // Ordinary work then becomes visible to this same pass. It may not take
    // the first resume's capacity or change its own relative order.
    let mut first_reply = Box::pin(scheduler.resume_object_recovery(f.runtime.clone(), first));
    let mut second_reply =
        Box::pin(scheduler.resume_object_recovery(f.runtime.clone(), second.clone()));
    poll_fn(|cx| {
        assert!(first_reply.as_mut().poll(cx).is_pending());
        assert!(second_reply.as_mut().poll(cx).is_pending());
        Poll::Ready(())
    })
    .await;
    queue_fixture::enqueue(&f, &["ordinary-second", "ordinary-first"])?;
    scheduler.wake().map_err(anyhow::Error::msg)?;

    let reply = tokio::time::timeout(Duration::from_secs(8), first_reply)
        .await?
        .map_err(anyhow::Error::msg)?;
    assert!(matches!(
        reply.result,
        Some(resume::Outcome::Started { .. })
    ));
    let error = tokio::time::timeout(Duration::from_secs(8), second_reply)
        .await?
        .unwrap_err();
    assert_eq!(error, "OBJECT_RECOVERY_CAPACITY_UNAVAILABLE");
    assert!(resume::replay(&f.runtime, &second)?.is_none());
    assert_eq!(
        tokio::time::timeout(Duration::from_secs(8), observed.recv())
            .await?
            .as_deref(),
        Some("first-resume")
    );
    let queue = object_task_queue::list(&f.runtime, "project-1")?;
    assert_eq!(
        queue
            .iter()
            .filter(|item| item.task_id.starts_with("ordinary-") && item.state == "queued")
            .count(),
        2
    );

    finish.send(())?;
    for expected in ["ordinary-first", "ordinary-second"] {
        assert_eq!(
            tokio::time::timeout(Duration::from_secs(8), observed.recv())
                .await?
                .as_deref(),
            Some(expected)
        );
    }
    scheduler
        .synchronize(scheduler_work::object_key("project-1", "ordinary-second"))
        .await
        .map_err(anyhow::Error::msg)?;
    assert_eq!(attempts(&f, "second-resume")?.len(), 1);
    assert_eq!(task_record(&f, "ordinary-first")?.status, "failed");
    assert_eq!(task_record(&f, "ordinary-second")?.status, "failed");
    assert!(observed.try_recv().is_err());
    scheduler.shutdown().await.map_err(anyhow::Error::msg)?;
    Ok(())
}

#[tokio::test]
async fn reservation_does_not_bypass_project_registration_or_reconstruct_a_lease() -> Result<()> {
    let f = fixture()?;
    queue_fixture::enqueue(&f, &["first-resume"])?;
    let request = stop_and_authorize(&f, "first-resume")?;
    let replacement = Fixture::new()?; // same ID, different physical Store
    let unregistered_host = Arc::new(Mutex::new(Store::open(&f.temp.path().join("host"))?));
    for runtime in [
        TaskRuntime::from_project(replacement.runtime.clone()),
        TaskRuntime::from_project(f.runtime.clone())
            .with_work_gate(ProjectWorkGate::registered(unregistered_host, "project-1")),
    ] {
        let scheduler = Scheduler::start_with_objects(
            Arc::new(move || Ok(vec![runtime.clone()])),
            Arc::new(|_, _| panic!("no legacy work in fixture")),
            Arc::new(|_, _| panic!("unregistered or wrong-store request must not launch")),
            Arc::new(|| {}),
            Arc::new(|| Ok(1)),
        );
        assert_eq!(
            scheduler
                .resume_object_recovery(f.runtime.clone(), request.clone())
                .await
                .unwrap_err(),
            "OBJECT_RECOVERY_PROJECT_UNAVAILABLE"
        );
        assert!(resume::replay(&f.runtime, &request)?.is_none());
        assert_eq!(attempts(&f, "first-resume")?.len(), 1);
        scheduler.shutdown().await.map_err(anyhow::Error::msg)?;
    }
    Ok(())
}
