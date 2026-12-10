//! Count the union of admitted in-memory workers and durable running writers.
use crate::{
    object_attempt_view::WriterIdentity, object_task_queue::QueueEntry,
    scheduler_runtime::TaskRuntime,
};
use std::sync::Arc;

#[derive(Clone, Copy)]
enum Identity<'a> {
    Legacy(&'a str),
    Object(&'a WriterIdentity),
}

#[derive(Clone, Copy)]
pub(crate) struct ActiveSlot<'a> {
    runtime: &'a TaskRuntime,
    identity: Identity<'a>,
}

impl<'a> ActiveSlot<'a> {
    pub(crate) fn legacy(runtime: &'a TaskRuntime, id: &'a str) -> Self {
        Self {
            runtime,
            identity: Identity::Legacy(id),
        }
    }

    pub(crate) fn object(runtime: &'a TaskRuntime, writer: &'a WriterIdentity) -> Self {
        Self {
            runtime,
            identity: Identity::Object(writer),
        }
    }
}

pub(super) struct Usage<'a> {
    active: &'a [ActiveSlot<'a>],
    matched: Vec<bool>,
    durable_only: usize,
}

impl<'a> Usage<'a> {
    pub(super) fn new(active: &'a [ActiveSlot<'a>]) -> Self {
        Self {
            active,
            matched: vec![false; active.len()],
            durable_only: 0,
        }
    }

    pub(super) fn durable_legacy(&mut self, runtime: &TaskRuntime, id: Option<&str>) {
        self.observe(
            runtime,
            |slot| matches!(slot.identity, Identity::Legacy(active) if Some(active) == id),
        );
    }

    pub(super) fn durable_object(&mut self, runtime: &TaskRuntime, entry: &QueueEntry) {
        self.observe(runtime, |slot| {
            let Identity::Object(writer) = slot.identity else {
                return false;
            };
            entry.project_id == writer.project_id
                && entry.task_id == writer.task_id
                && entry.owner.as_deref() == Some(writer.owner.as_str())
                && entry.claim_token.as_deref() == Some(writer.claim_token.as_str())
                && entry.generation == writer.generation
                && entry
                    .id
                    .strip_prefix(&entry.project_id)
                    .and_then(|suffix| suffix.strip_prefix(':'))
                    == Some(entry.task_id.as_str())
        });
    }

    fn observe(&mut self, runtime: &TaskRuntime, matches: impl Fn(&ActiveSlot<'_>) -> bool) {
        for (slot, accounted) in self.active.iter().zip(&mut self.matched) {
            if !*accounted && Arc::ptr_eq(&slot.runtime.store, &runtime.store) && matches(slot) {
                *accounted = true;
                return;
            }
        }
        self.durable_only += 1;
    }

    pub(super) fn used(&self) -> usize {
        self.active.len().saturating_add(self.durable_only)
    }
}
