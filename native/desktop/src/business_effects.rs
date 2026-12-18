use serde_json::Value;
use std::collections::HashSet;

pub(crate) struct DataEffects {
    pub(crate) wake_scheduler: bool,
    pub(crate) notify: bool,
    best_effort_wake: bool,
    revision_may_release_queue: bool,
}

impl DataEffects {
    pub(crate) fn wake_after_success(
        &self,
        result: &Result<Value, String>,
        wake: impl FnOnce() -> Result<(), String>,
    ) -> Result<(), String> {
        let Ok(receipt) = result else {
            return Ok(());
        };
        let dependency_released = self.revision_may_release_queue && removed_dependency(receipt);
        if !self.wake_scheduler && !dependency_released {
            return Ok(());
        }
        let result = wake();
        if self.best_effort_wake || dependency_released {
            // The queue-affecting change is already committed. Do not mask it if
            // the scheduler stopped; its next startup reads the persisted queue.
            if let Err(error) = result {
                eprintln!("Beaver schedule after queue update unavailable: {error}");
            }
            Ok(())
        } else {
            result
        }
    }
}

fn removed_dependency(receipt: &Value) -> bool {
    let (Some(before), Some(after)) = (
        receipt["before"]["dependsOn"].as_array(),
        receipt["after"]["dependsOn"].as_array(),
    ) else {
        return false;
    };
    let after: HashSet<_> = after.iter().filter_map(Value::as_str).collect();
    before
        .iter()
        .filter_map(Value::as_str)
        .any(|dependency| !after.contains(dependency))
}

pub(crate) fn planning_notifies(method: &str) -> bool {
    matches!(
        method,
        "objectTaskPlanning.start"
            | "objectTaskPlanning.answer"
            | "objectTaskPlanning.resume"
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
            | "music.attach"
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
        revision_may_release_queue: method == "objectTask.revisePlanned",
    }
}

#[cfg(test)]
mod tests {
    use super::{data_effects, planning_notifies};
    use serde_json::{json, Value};

    #[test]
    fn polling_planning_does_not_invalidate_other_views() {
        let polling_notifications = (0..50)
            .filter(|_| planning_notifies("objectTaskPlanning.get"))
            .count();
        assert_eq!(polling_notifications, 0);
        for transition in ["start", "answer", "resume", "cancel", "adopt"] {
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
                .wake_after_success(&Ok(Value::Null), || Err("stopped".into()))
                .is_ok());
        }
        assert_eq!(
            enqueue.wake_after_success(&Ok(Value::Null), || Err("stopped".into())),
            Err("stopped".into())
        );
    }

    #[test]
    fn only_removing_a_dependency_can_release_a_revision_blocker() {
        let revise = data_effects("objectTask.revisePlanned");
        for after in [json!(["a", "b"]), json!(["b", "a"]), json!(["a", "b", "c"])] {
            let receipt = json!({"before":{"dependsOn":["a","b"]},"after":{"dependsOn":after}});
            assert!(revise
                .wake_after_success(&Ok(receipt), || panic!("no earlier dependency was removed"))
                .is_ok());
        }
        let removed = json!({"before":{"dependsOn":["a","b"]},"after":{"dependsOn":["b","c"]}});
        let mut woke = false;
        assert!(revise
            .wake_after_success(&Ok(removed), || {
                woke = true;
                Err("stopped".into())
            })
            .is_ok());
        assert!(woke);
    }
}
