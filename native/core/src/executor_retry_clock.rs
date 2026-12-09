//! An unacknowledged retry still spends the existing absolute task budget.
use super::Control;
use serde_json::Value;
use tokio::{sync::mpsc, time::Instant};

pub(super) async fn task_deadline(deadline: Option<Instant>) {
    match deadline {
        Some(time) => tokio::time::sleep_until(time).await,
        None => std::future::pending::<()>().await,
    }
}

pub(super) enum RetryStage {
    Acknowledged(Value),
    Interrupted,
    Deadline,
}

pub(super) async fn retry_stage(
    future: impl std::future::Future<Output = Result<Value, String>>,
    controls: &mut mpsc::Receiver<Control>,
    deadline: Option<Instant>,
) -> Result<RetryStage, String> {
    let limit = task_deadline(deadline);
    tokio::pin!(future, limit);
    loop {
        tokio::select! {
            biased;
            control = controls.recv() => match control {
                Some(Control::Steer { reply, .. }) => {
                    let _ = reply.send(Err("任务尚未就绪，请稍后补充".into()));
                    if deadline.is_some_and(|time| Instant::now() >= time) {
                        return Ok(RetryStage::Deadline);
                    }
                }
                _ => return Ok(RetryStage::Interrupted),
            },
            _ = &mut limit => return Ok(RetryStage::Deadline),
            result = &mut future => return result.map(RetryStage::Acknowledged),
        }
    }
}
