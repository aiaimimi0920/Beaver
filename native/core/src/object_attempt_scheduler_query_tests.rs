use super::{attempts, object_task_queue, queue_fixture, scheduler_work, task_record};
use crate::{
    object_attempt::State,
    scheduler::{ObjectAvailability, Scheduler},
    scheduler_runtime::TaskRuntime,
};
use anyhow::Result;
use std::{
    future::{poll_fn, Future},
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc,
    },
    task::Poll,
    time::Duration,
};
use tokio::sync::mpsc;

#[tokio::test]
async fn eighty_read_only_history_replies_do_not_make_claim_passes() -> Result<()> {
    let fixture = super::super::object_recovery_verification::frozen()?;
    let head_run = task_record(&fixture, "head")?.run_id.unwrap();
    let independent_run = task_record(&fixture, "independent")?.run_id.unwrap();
    let runtime = TaskRuntime::from_project(fixture.runtime.clone());
    let passes = Arc::new(AtomicUsize::new(0));
    let count = passes.clone();
    let (started, mut observed) = mpsc::unbounded_channel::<String>();
    let scheduler = Scheduler::start_with_objects(
        Arc::new(move || Ok(vec![runtime.clone()])),
        Arc::new(|_, _| panic!("there are no legacy tasks")),
        Arc::new(move |attempt, _| {
            let _ = started.send(attempt.preparation.medium.id.clone());
            Err("fixture does not start a provider".into())
        }),
        Arc::new(|| {}),
        Arc::new(move || {
            count.fetch_add(1, Ordering::SeqCst);
            Ok(1)
        }),
    );
    let query = || scheduler.object_attempts(fixture.runtime.clone(), head_run.clone());
    let initial = query().await.map_err(anyhow::Error::msg)?;
    assert_eq!(initial.len(), 1);
    assert_eq!(initial[0].availability, ObjectAvailability::Finished);
    assert_eq!(initial[0].attempt.state, State::AwaitingGate);

    // This direct core mutation deliberately omits the normal Desktop wake.
    // Reading an unrelated history cannot be what starts the new worker.
    queue_fixture::enqueue(&fixture, &["independent"])?;
    let mut abandoned = Box::pin(query());
    poll_fn(|cx| {
        assert!(abandoned.as_mut().poll(cx).is_pending());
        Poll::Ready(())
    })
    .await;
    drop(abandoned);
    for _ in 1..80 {
        assert_eq!(query().await.map_err(anyhow::Error::msg)?, initial);
    }
    assert_eq!(passes.load(Ordering::SeqCst), 1, "only the startup pass");
    assert!(attempts(&fixture, "independent")?.is_empty());

    // Process a pending query before Wake, then deliver a real status reply.
    // Neither read may hide or generate a coalesced wake marker.
    let mut pending = Box::pin(query());
    poll_fn(|cx| {
        assert!(pending.as_mut().poll(cx).is_pending());
        Poll::Ready(())
    })
    .await;
    scheduler.wake().map_err(anyhow::Error::msg)?;
    scheduler.wake().map_err(anyhow::Error::msg)?;
    assert_eq!(pending.await.map_err(anyhow::Error::msg)?, initial);
    assert_eq!(
        tokio::time::timeout(Duration::from_secs(5), observed.recv()).await?,
        Some("independent".into())
    );
    scheduler
        .synchronize(scheduler_work::object_key("project-1", "independent"))
        .await
        .map_err(anyhow::Error::msg)?;
    let views = scheduler
        .object_attempts(fixture.runtime.clone(), independent_run)
        .await
        .map_err(anyhow::Error::msg)?;
    assert_eq!(views.len(), 1);
    assert_eq!(views[0].availability, ObjectAvailability::Finished);
    assert_eq!(views[0].attempt.state, State::Failed);
    assert_eq!(query().await.map_err(anyhow::Error::msg)?, initial);
    assert!(observed.try_recv().is_err(), "only one writer launch");
    let next = object_task_queue::list(&fixture.runtime, "project-1")?
        .into_iter()
        .find(|entry| entry.task_id == "next")
        .unwrap();
    assert_eq!(next.state, "queued", "read and wake keep the held object");
    scheduler.shutdown().await.map_err(anyhow::Error::msg)?;
    Ok(())
}
