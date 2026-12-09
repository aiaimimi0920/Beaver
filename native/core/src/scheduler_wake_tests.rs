use super::Scheduler;
use anyhow::Result;
use std::{
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc, Mutex,
    },
    time::Duration,
};
use tokio::sync::Notify;

#[tokio::test]
async fn wake_bursts_coalesce_and_can_schedule_a_later_pass() -> Result<()> {
    let passes = Arc::new(AtomicUsize::new(0));
    let observed = Arc::new(Notify::new());
    let counted = passes.clone();
    let notify = observed.clone();
    let mid_claim = Arc::new(Mutex::new(None::<Scheduler>));
    let during_pass = mid_claim.clone();
    let scheduler = Scheduler::start_with_runtimes(
        Arc::new(|| Ok(vec![])),
        Arc::new(|_, _| panic!("the empty fixture cannot launch work")),
        Arc::new(|| {}),
        Arc::new(move || {
            if counted.fetch_add(1, Ordering::SeqCst) == 3 {
                if let Some(scheduler) = during_pass.lock().unwrap().take() {
                    scheduler.wake()?;
                }
            }
            notify.notify_one();
            Ok(1)
        }),
    );
    // The single-threaded executor has not yielded to the scheduler yet.
    for (batch, target) in [(1, 2), (2, 3), (3, 5)] {
        if batch == 3 {
            *mid_claim.lock().unwrap() = Some(scheduler.clone());
        }
        for _ in 0..200 {
            scheduler.wake().map_err(anyhow::Error::msg)?;
        }
        tokio::time::timeout(Duration::from_secs(5), async {
            while passes.load(Ordering::SeqCst) < target {
                observed.notified().await;
            }
        })
        .await?;
        // One startup scan and one claim pass per 200 pending wakes. A wake
        // arriving while processing the third burst must trigger a fresh scan.
        assert_eq!(passes.load(Ordering::SeqCst), target, "burst {batch}");
    }
    scheduler.shutdown().await.map_err(anyhow::Error::msg)?;
    assert!(scheduler.wake().is_err());
    assert!(scheduler.wake().is_err());
    Ok(())
}
