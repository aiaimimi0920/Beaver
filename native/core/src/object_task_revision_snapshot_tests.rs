use super::{object_task_validation, revise_planned};
use crate::{
    object_catalog_test_fixture::Fixture,
    object_framework::{Identity, VERSION},
    object_task_definition::{RevisePlannedRequest, TaskDefinition},
    object_task_storage::{REVISION_KIND, STATE_KIND, TASK_KIND},
    object_task_types::{Granularity, TaskRecord, WorkRequirement},
};
use anyhow::Result;
use rusqlite::params;
use serde_json::{json, Value};

fn task(id: &str, project_id: &str, status: &str, depends_on: &[&str]) -> TaskRecord {
    TaskRecord {
        id: id.into(),
        position: 0,
        project_id: project_id.into(),
        granularity: Granularity::Coarse,
        title: format!("Build {id}"),
        prompt: "Use the approved reference for the current scene".into(),
        acceptance: "Record the result".into(),
        requirement: WorkRequirement::Required,
        pending_planning: String::new(),
        object_id: None,
        parent_task_id: None,
        depends_on: depends_on.iter().map(|id| (*id).into()).collect(),
        run_id: None,
        stage_id: None,
        identity: Identity::Coarse {
            schema_version: VERSION,
        },
        status: status.into(),
        revision: 0,
    }
}

fn request(target: &TaskRecord, id: &str, plan_revision: u64) -> RevisePlannedRequest {
    let mut definition = TaskDefinition::from_task(target);
    definition.title = format!("Change {id}");
    definition.depends_on = vec!["input".into()];
    RevisePlannedRequest {
        project_id: target.project_id.clone(),
        task_id: target.id.clone(),
        request_id: id.into(),
        expected_task_revision: target.revision,
        expected_plan_revision: plan_revision,
        definition,
        reason: "Clarify existing requirements".into(),
    }
}

fn stored(fixture: &Fixture, group: &str, id: &str) -> Result<Option<Value>> {
    fixture.runtime.store().lock().unwrap().get(group, id)
}

fn write(fixture: &Fixture, value: &TaskRecord) -> Result<()> {
    fixture
        .runtime
        .store()
        .lock()
        .unwrap()
        .put(TASK_KIND, &value.id, value)
}

#[test]
fn revision_snapshot_refreshes_between_commands_and_preserves_transitive_scope() -> Result<()> {
    let fixture = Fixture::new()?;
    let root = task("root", "project-1", "planned", &[]);
    write(&fixture, &root)?;
    write(
        &fixture,
        &task("intermediate", "project-1", "cancelled", &["root"]),
    )?;
    write(
        &fixture,
        &task("follow-up", "project-1", "planned", &["intermediate"]),
    )?;
    write(&fixture, &task("input", "project-1", "planned", &[]))?;

    let first = request(&root, "first", 0);
    let receipt = revise_planned(&fixture.runtime, &first)?;
    assert_eq!(receipt.affected_task_ids, ["follow-up", "root"]);
    let before_task = stored(&fixture, TASK_KIND, &root.id)?;
    let before_plan = stored(&fixture, STATE_KIND, "project-1")?;
    let next_task = serde_json::from_value(before_task.clone().unwrap())?;

    // A separate commit changes the captured dependency graph; the next new
    // revision must see it, while replay remains byte-compatible.
    write(
        &fixture,
        &task("input", "project-1", "planned", &["follow-up"]),
    )?;
    assert_eq!(revise_planned(&fixture.runtime, &first)?, receipt);
    let second = request(&next_task, "second", 1);
    let error = revise_planned(&fixture.runtime, &second).unwrap_err();
    assert!(format!("{error:#}").contains("OBJECT_TASK_DEPENDENCY_CYCLE"));
    assert_eq!(stored(&fixture, TASK_KIND, &root.id)?, before_task);
    assert_eq!(stored(&fixture, STATE_KIND, "project-1")?, before_plan);
    assert!(stored(&fixture, REVISION_KIND, "second")?.is_none());
    Ok(())
}

#[test]
fn revision_snapshot_rejects_unrelated_bad_rows_before_proposal_errors() -> Result<()> {
    let fixture = Fixture::new()?;
    let root = task("root", "project-1", "planned", &[]);
    write(&fixture, &root)?;
    write(&fixture, &task("input", "project-1", "planned", &[]))?;
    let before = stored(&fixture, TASK_KIND, "root")?;
    let mut revision = request(&root, "invalid", 0);
    revision.definition.title.clear();

    {
        let store = fixture.runtime.store();
        let store = store.lock().unwrap();
        store.put(
            TASK_KIND,
            "z-unrelated-invalid",
            &json!({"id":"unrelated","projectId":"other"}),
        )?;
    }
    let malformed = revise_planned(&fixture.runtime, &revision).unwrap_err();
    assert!(format!("{malformed:#}").contains("missing field"));
    {
        let store = fixture.runtime.store();
        let store = store.lock().unwrap();
        store.connection.execute(
            "UPDATE entities SET value=? WHERE kind=? AND id='z-unrelated-invalid'",
            params![vec![65u8], TASK_KIND],
        )?;
    }
    let wrong_type = revise_planned(&fixture.runtime, &revision).unwrap_err();
    assert!(format!("{wrong_type:#}").contains("Blob"));
    fixture
        .runtime
        .store()
        .lock()
        .unwrap()
        .remove(TASK_KIND, "z-unrelated-invalid")?;

    write(&fixture, &task("z-foreign", "other", "planned", &["root"]))?;
    let foreign = revise_planned(&fixture.runtime, &revision).unwrap_err();
    assert!(format!("{foreign:#}").contains("OBJECT_TASK_PROJECT_MISMATCH"));
    fixture
        .runtime
        .store()
        .lock()
        .unwrap()
        .remove(TASK_KIND, "z-foreign")?;

    let plan_error = revise_planned(&fixture.runtime, &revision).unwrap_err();
    assert!(format!("{plan_error:#}").contains("INVALID_OBJECT_TASK: title"));
    assert_eq!(stored(&fixture, TASK_KIND, "root")?, before);
    assert!(stored(&fixture, STATE_KIND, "project-1")?.is_none());
    assert!(stored(&fixture, REVISION_KIND, "invalid")?.is_none());
    Ok(())
}

#[test]
fn revision_snapshot_leaves_standalone_plan_error_order_unchanged() -> Result<()> {
    use crate::object_task_types::PlanProposal;
    let fixture = Fixture::new()?;
    let root = task("root", "project-1", "planned", &[]);
    write(&fixture, &root)?;
    let mut plan = PlanProposal {
        tasks: vec![TaskDefinition::from_task(&root).proposal(&root)],
        ..Default::default()
    };
    let store = fixture.runtime.store();
    let store = store.lock().unwrap();
    store.put(TASK_KIND, "z-unrelated-invalid", &json!({"id":"unrelated"}))?;
    plan.tasks[0].title.clear();
    let first = object_task_validation::validate_plan(&store.connection, "project-1", &plan, false)
        .unwrap_err();
    assert!(format!("{first:#}").contains("INVALID_OBJECT_TASK: title"));

    plan.tasks[0].title = "Valid proposal".into();
    let after = object_task_validation::validate_plan(&store.connection, "project-1", &plan, false)
        .unwrap_err();
    assert!(format!("{after:#}").contains("missing field"));
    Ok(())
}
