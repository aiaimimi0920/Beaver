use super::Run;
use anyhow::Result;
use rusqlite::{Error, ErrorCode};
use std::cell::Cell;

#[derive(Clone, Copy, PartialEq, Eq)]
struct CaptureRevision {
    completed_steps: usize,
    evidence_count: usize,
}

#[derive(Debug, PartialEq, Eq)]
pub(super) enum WriteOutcome {
    Published,
    Unchanged,
    RetryNextPoll,
}

/// Per-run write state. Only Godot visual capture polls use this revision:
/// during capture the recorder only appends evidence and changes the step count.
#[derive(Default)]
pub(super) struct RunProgress {
    durable_capture: Cell<Option<CaptureRevision>>,
    capture_retry_pending: Cell<bool>,
}

impl RunProgress {
    pub(super) fn publish(
        &self,
        run: &Run,
        save: impl FnOnce(&Run) -> Result<()>,
    ) -> Result<WriteOutcome> {
        if run.kind == "visual" && run.status == "completed" {
            let mut comparing = run.clone();
            comparing.status = "running".into();
            comparing.phase = "comparing".into();
            save(&comparing)?;
            return Ok(WriteOutcome::Published);
        }

        if run.kind != "visual" || run.status != "running" || run.phase != "capturing" {
            save(run)?;
            return Ok(WriteOutcome::Published);
        }

        let revision = CaptureRevision {
            completed_steps: run.completed_steps,
            evidence_count: run.evidence.len(),
        };
        if self.durable_capture.get() == Some(revision) {
            self.capture_retry_pending.set(false);
            return Ok(WriteOutcome::Unchanged);
        }
        match save(run) {
            Ok(()) => {
                self.durable_capture.set(Some(revision));
                self.capture_retry_pending.set(false);
                Ok(WriteOutcome::Published)
            }
            Err(error) if is_contended(&error) && !self.capture_retry_pending.replace(true) => {
                // Retry once on the next ordinary collection, using its newest
                // state. The terminal update is independent and never skipped.
                Ok(WriteOutcome::RetryNextPoll)
            }
            Err(error) => Err(error),
        }
    }
}

fn is_contended(error: &anyhow::Error) -> bool {
    matches!(
        error.downcast_ref::<Error>(),
        Some(Error::SqliteFailure(failure, _))
            if matches!(failure.code, ErrorCode::DatabaseBusy | ErrorCode::DatabaseLocked)
    )
}

#[cfg(test)]
mod tests;
