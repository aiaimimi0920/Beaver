pub(crate) struct DataEffects {
    pub(crate) wake_scheduler: bool,
    pub(crate) notify: bool,
    best_effort_wake: bool,
}

impl DataEffects {
    pub(crate) fn wake_after_success<T>(
        &self,
        result: &Result<T, String>,
        wake: impl FnOnce() -> Result<(), String>,
    ) -> Result<(), String> {
        if !self.wake_scheduler || result.is_err() {
            return Ok(());
        }
        let result = wake();
        if self.best_effort_wake {
            // A cancellation receipt is already committed. Do not mask it if
            // the scheduler stopped; its next startup reads the persisted queue.
            if let Err(error) = result {
                eprintln!("Beaver schedule after cancellation unavailable: {error}");
            }
            Ok(())
        } else {
            result
        }
    }
}

pub(crate) fn planning_notifies(method: &str) -> bool {
    matches!(
        method,
        "objectTaskPlanning.start"
            | "objectTaskPlanning.answer"
            | "objectTaskPlanning.cancel"
            | "objectTaskPlanning.adopt"
    )
}

pub(crate) fn data_effects(method: &str) -> DataEffects {
    // Both cancellations can unblock the next queued task for an object.
    let best_effort_wake = matches!(
        method,
        "objectTask.cancelPlanned" | "objectTask.cancelClaim"
    );
    let normally_wakes = matches!(
        method,
        "document.save"
            | "project.import"
            | "project.reassociate"
            | "project.unregister"
            | "settings.save"
            | "settings.importLocalCodex"
            | "settings.clearKey"
            | "task.rollback"
            | "task.accept"
            | "task.retryMerge"
            | "project.blueprint.save"
            | "project.overview.save"
            | "task.create"
            | "task.followup"
            | "task.delegate"
            | "task.dialogueRollback"
            | "task.direction"
            | "task.autonomy"
            | "task.approval"
            | "feature.add"
            | "objectTask.enqueue"
            | "objectTask.reorder"
            | "objectTask.setPaused"
            | "objectTask.setCoarsePaused"
    );
    let wake_scheduler = normally_wakes || best_effort_wake;
    let notify = wake_scheduler
        || matches!(
            method,
            "object.register"
                | "object.updateRegistration"
                | "object.captureVersion"
                | "object.acceptVersion"
                | "object.scenePreview.run"
                | "object.attemptScenePreview.run"
                | "objectTask.saveDraft"
                | "objectTask.unlockDraft"
                | "objectTask.commit"
                | "objectTask.revisePlanned"
                | "objectTask.declarePlanningComplete"
                | "objectTask.claim"
                | "objectTask.finish"
        );
    DataEffects {
        wake_scheduler,
        notify,
        best_effort_wake,
    }
}

#[cfg(test)]
mod tests {
    use super::{data_effects, planning_notifies};

    #[test]
    fn polling_planning_does_not_invalidate_other_views() {
        let polling_notifications = (0..50)
            .filter(|_| planning_notifies("objectTaskPlanning.get"))
            .count();
        assert_eq!(polling_notifications, 0);
        for transition in ["start", "answer", "cancel", "adopt"] {
            assert!(planning_notifies(&format!(
                "objectTaskPlanning.{transition}"
            )));
        }
    }

    #[test]
    fn object_enqueue_and_dispatch_control_wake_scheduler() {
        for method in [
            "objectTask.saveDraft",
            "objectTask.unlockDraft",
            "objectTask.commit",
            "objectTask.revisePlanned",
            "objectTask.declarePlanningComplete",
            "objectTask.claim",
            "objectTask.finish",
        ] {
            let effects = data_effects(method);
            assert!(effects.notify, "{method}");
            assert!(!effects.wake_scheduler, "{method}");
        }
        for method in [
            "objectTask.getDraft",
            "objectTask.queue",
            "objectTask.queueView",
            "objectTask.snapshot",
            "objectTask.get",
            "objectTask.getRun",
        ] {
            let effects = data_effects(method);
            assert!(!effects.notify, "{method}");
            assert!(!effects.wake_scheduler, "{method}");
        }
        let legacy = data_effects("task.create");
        assert!(legacy.notify && legacy.wake_scheduler);
        let enqueue = data_effects("objectTask.enqueue");
        assert!(enqueue.notify && enqueue.wake_scheduler);
        let reorder = data_effects("objectTask.reorder");
        assert!(reorder.notify && reorder.wake_scheduler);
        let pause = data_effects("objectTask.setPaused");
        assert!(pause.notify && pause.wake_scheduler);
        let coarse_pause = data_effects("objectTask.setCoarsePaused");
        assert!(coarse_pause.notify && coarse_pause.wake_scheduler);
        for method in ["objectTask.cancelPlanned", "objectTask.cancelClaim"] {
            let cancellation = data_effects(method);
            assert!(cancellation.notify && cancellation.wake_scheduler);
            assert!(cancellation
                .wake_after_success(&Ok(()), || Err("stopped".into()))
                .is_ok());
        }
        assert_eq!(
            enqueue.wake_after_success(&Ok(()), || Err("stopped".into())),
            Err("stopped".into())
        );
    }
}
