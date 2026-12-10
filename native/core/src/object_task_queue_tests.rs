use super::*;
use crate::{
    object_framework::{Baseline, Identity, VERSION},
    object_task_storage::RUN_KIND,
    object_task_types::{Granularity, RunRecord},
    store_schema,
};
use rusqlite::Connection;

fn task(id: &str, object_id: Option<&str>, position: u64) -> TaskRecord {
    TaskRecord {
        id: id.into(),
        position,
        project_id: "project-1".into(),
        granularity: Granularity::Medium,
        title: id.into(),
        prompt: "prompt".into(),
        acceptance: "done".into(),
        requirement: Default::default(),
        pending_planning: String::new(),
        object_id: object_id.map(str::to_owned),
        parent_task_id: None,
        depends_on: vec![],
        run_id: Some(format!("run-{id}")),
        stage_id: None,
        identity: Identity::Medium {
            schema_version: VERSION,
            object_id: object_id.unwrap().into(),
            baseline: Baseline::LatestAccepted {},
        },
        status: "planned".into(),
        revision: 0,
    }
}

fn insert_task(connection: &Connection, task: &TaskRecord) -> Result<()> {
    object_task_storage::insert(connection, TASK_KIND, &task.id, task)?;
    let run = RunRecord {
        id: task.run_id.clone().unwrap(),
        project_id: task.project_id.clone(),
        object_id: task.object_id.clone().unwrap(),
        medium_task_id: task.id.clone(),
        baseline_version_id: None,
        status: task.status.clone(),
        revision: 0,
    };
    object_task_storage::insert(connection, RUN_KIND, &run.id, &run)
}

fn insert_queue(connection: &Connection, task: &TaskRecord) -> Result<()> {
    enqueue_in(connection, "project-1", std::slice::from_ref(&task.id))?;
    Ok(())
}

#[test]
fn enqueue_is_idempotent_and_same_object_claim_is_exclusive() -> Result<()> {
    let connection = Connection::open_in_memory()?;
    store_schema::initialize(&connection)?;
    insert_task(&connection, &task("a", Some("hero"), 1))?;
    insert_task(&connection, &task("b", Some("hero"), 2))?;
    let ids = vec!["a".into(), "b".into()];
    assert_eq!(enqueue_in(&connection, "project-1", &ids)?.len(), 2);
    assert_eq!(enqueue_in(&connection, "project-1", &ids)?.len(), 2);
    assert!(claim_next_in(&connection, "project-1", "worker-a")?.is_some());
    assert!(claim_next_in(&connection, "project-1", "worker-b")?.is_none());
    Ok(())
}

#[test]
fn different_objects_can_claim_in_parallel() -> Result<()> {
    let connection = Connection::open_in_memory()?;
    store_schema::initialize(&connection)?;
    let first = task("first", Some("hero"), 1);
    let second = task("second", Some("villain"), 2);
    insert_task(&connection, &first)?;
    insert_task(&connection, &second)?;
    insert_queue(&connection, &first)?;
    insert_queue(&connection, &second)?;

    assert_eq!(
        claim_next_in(&connection, "project-1", "worker-a")?
            .unwrap()
            .task
            .id,
        "first"
    );
    assert_eq!(
        claim_next_in(&connection, "project-1", "worker-b")?
            .unwrap()
            .task
            .id,
        "second"
    );
    Ok(())
}

#[test]
fn cancelled_task_cannot_be_enqueued_or_claimed() -> Result<()> {
    let connection = Connection::open_in_memory()?;
    store_schema::initialize(&connection)?;
    let mut cancelled = task("cancelled", Some("hero"), 1);
    cancelled.status = "cancelled".into();
    insert_task(&connection, &cancelled)?;
    assert!(enqueue_in(&connection, "project-1", &[cancelled.id]).is_err());
    Ok(())
}

#[test]
fn missing_or_incomplete_dependency_blocks_until_ready() -> Result<()> {
    for requirement in [
        crate::object_task_types::WorkRequirement::Required,
        crate::object_task_types::WorkRequirement::Optional,
    ] {
        let connection = Connection::open_in_memory()?;
        store_schema::initialize(&connection)?;
        let mut dependent = task("dependent", Some("hero"), 1);
        dependent.depends_on = vec!["missing".into()];
        insert_task(&connection, &dependent)?;
        insert_queue(&connection, &dependent)?;
        assert!(claim_next_in(&connection, "project-1", "worker")?.is_none());

        let mut dependency = task("missing", Some("other"), 0);
        dependency.requirement = requirement;
        dependency.status = "queued".into();
        insert_task(&connection, &dependency)?;
        assert!(claim_next_in(&connection, "project-1", "worker")?.is_none());

        dependency.status = "accepted".into();
        object_task_storage::replace(&connection, TASK_KIND, &dependency.id, &dependency)?;
        assert!(claim_next_in(&connection, "project-1", "worker")?.is_some());
    }
    Ok(())
}

#[test]
fn stale_owner_token_and_generation_cannot_finish_claim() -> Result<()> {
    let connection = Connection::open_in_memory()?;
    store_schema::initialize(&connection)?;
    let queued = task("queued", Some("hero"), 1);
    insert_task(&connection, &queued)?;
    insert_queue(&connection, &queued)?;
    let claim = claim_next_in(&connection, "project-1", "worker")?.unwrap();
    let id = "project-1:queued";
    let entry = object_task_storage::read::<QueueEntry>(&connection, QUEUE_KIND, id)?.unwrap();
    assert_eq!(entry.generation, 1);
    assert_ne!(entry.claim_token.as_deref(), Some("wrong"));
    assert_eq!(claim.generation, 1);
    assert_eq!(claim.task.status, "queued");
    assert!(entry.owner.as_deref() == Some("worker"));
    assert!(finish_claim_in(
        &connection,
        "project-1",
        "queued",
        "other",
        "wrong",
        1,
        true
    )
    .is_err());
    assert!(finish_claim_in(
        &connection,
        "project-1",
        "queued",
        "worker",
        &claim.claim_token,
        2,
        true
    )
    .is_err());
    Ok(())
}

#[test]
fn finish_failure_marks_task_and_entry_failed() -> Result<()> {
    let connection = Connection::open_in_memory()?;
    store_schema::initialize(&connection)?;
    let queued = task("queued", Some("hero"), 1);
    insert_task(&connection, &queued)?;
    insert_queue(&connection, &queued)?;
    let claim = claim_next_in(&connection, "project-1", "worker")?.unwrap();
    let id = "project-1:queued";
    let current = finish_claim_in(
        &connection,
        "project-1",
        "queued",
        "worker",
        &claim.claim_token,
        claim.generation,
        false,
    )?;
    assert_eq!(
        object_task_storage::read::<QueueEntry>(&connection, QUEUE_KIND, id)?
            .unwrap()
            .state,
        "failed"
    );
    assert_eq!(current.status, "failed");
    assert_eq!(claim.generation, 1);
    Ok(())
}

#[test]
fn cancel_claim_marks_owned_work_terminal_and_rejects_stale_callback() -> Result<()> {
    let connection = Connection::open_in_memory()?;
    store_schema::initialize(&connection)?;
    let queued = task("queued", Some("hero"), 1);
    insert_task(&connection, &queued)?;
    insert_queue(&connection, &queued)?;
    let claim = claim_next_in(&connection, "project-1", "worker")?.unwrap();
    let cancelled = cancel_claim_in(
        &connection,
        "project-1",
        "queued",
        "worker",
        &claim.claim_token,
        claim.generation,
    )?;
    assert_eq!(cancelled.status, "cancelled");
    let entry =
        object_task_storage::read::<QueueEntry>(&connection, QUEUE_KIND, "project-1:queued")?
            .unwrap();
    assert_eq!(entry.state, "cancelled");
    assert!(finish_claim_in(
        &connection,
        "project-1",
        "queued",
        "worker",
        &claim.claim_token,
        claim.generation,
        true,
    )
    .is_err());
    Ok(())
}

fn coarse_task(id: &str) -> TaskRecord {
    let mut coarse = task(id, Some("not-retained"), 0);
    coarse.granularity = Granularity::Coarse;
    coarse.object_id = None;
    coarse.run_id = None;
    coarse.identity = Identity::Coarse {
        schema_version: VERSION,
    };
    coarse
}

fn claim_transaction(connection: &mut Connection, project: &str) -> Result<Option<Claim>> {
    let tx = connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let claim = claim_next_in(&tx, project, "test-worker")?;
    tx.commit()?;
    Ok(claim)
}

#[test]
fn shared_queue_facts_refresh_between_transactions_and_keep_error_order() -> Result<()> {
    use crate::object_task_coarse_dispatch::Control;
    const PROJECT: &str = "project-1";
    const COARSE_CONTROL: &str = "object_task_coarse_dispatch_control";
    let tmp = tempfile::tempdir()?;
    let file = tmp.path().join("queue.sqlite");
    let mut connection = Connection::open(&file)?;
    store_schema::initialize(&connection)?;
    let changes = Connection::open(&file)?;
    let parent = coarse_task("shared-parent");
    object_task_storage::insert(&changes, TASK_KIND, &parent.id, &parent)?;
    let mut gate = coarse_task("shared-gate");
    gate.status = "accepted".into();
    for number in 0..8 {
        let mut queued = task(
            &format!("work-{number}"),
            Some(&format!("obj-{number}")),
            number,
        );
        queued.parent_task_id = Some(parent.id.clone());
        queued.depends_on.push(gate.id.clone());
        insert_task(&changes, &queued)?;
        insert_queue(&changes, &queued)?;
    }

    // A missing, foreign or mismatched record blocks instead of releasing a head.
    assert!(claim_transaction(&mut connection, PROJECT)?.is_none());
    gate.project_id = "other-project".into();
    object_task_storage::insert(&changes, TASK_KIND, &gate.id, &gate)?;
    assert!(claim_transaction(&mut connection, PROJECT)?.is_none());
    gate.project_id = PROJECT.into();
    let gate_key = gate.id.clone();
    gate.id = "different-id".into();
    object_task_storage::replace(&changes, TASK_KIND, &gate_key, &gate)?;
    assert!(claim_transaction(&mut connection, PROJECT)?.is_none());
    gate.id.clone_from(&gate_key);

    let mut control = Control {
        schema_version: 1,
        project_id: PROJECT.into(),
        task_id: parent.id.clone(),
        paused: true,
        revision: 1,
    };
    object_task_storage::insert(&changes, COARSE_CONTROL, &parent.id, &control)?;
    changes.execute(
        "UPDATE entities SET value='malformed json' WHERE kind=? AND id=?",
        [TASK_KIND, &gate_key],
    )?;
    assert!(claim_transaction(&mut connection, PROJECT)?.is_none());

    // Even when the parent fact is pooled, all later reached task/run records
    // are independently validated before examining the paused ancestor.
    assert_eq!(
        changes.execute(
            "UPDATE entities SET value=json_set(value,'$.mediumTaskId','foreign')
             WHERE kind=? AND id='run-work-7'",
            [RUN_KIND],
        )?,
        1,
    );
    let error = claim_transaction(&mut connection, PROJECT).unwrap_err();
    assert_eq!(error.to_string(), "OBJECT_TASK_MEDIUM_RUN_MISMATCH");
    assert_eq!(
        changes.execute(
            "UPDATE entities SET value=json_set(value,'$.mediumTaskId','work-7')
             WHERE kind=? AND id='run-work-7'",
            [RUN_KIND],
        )?,
        1,
    );

    control.paused = false;
    control.revision += 1;
    object_task_storage::replace(&changes, COARSE_CONTROL, &parent.id, &control)?;
    let malformed = claim_transaction(&mut connection, PROJECT).unwrap_err();
    assert!(malformed.downcast_ref::<serde_json::Error>().is_some());
    assert!(list_in(&changes, PROJECT)?
        .iter()
        .all(|entry| entry.state == "queued" && entry.generation == 0));

    object_task_storage::replace(&changes, TASK_KIND, &gate_key, &gate)?;
    assert!(claim_transaction(&mut connection, "other-project")?.is_none());
    let first = claim_transaction(&mut connection, PROJECT)?.unwrap();
    assert_eq!(first.task.id, "work-0");
    let second = claim_transaction(&mut connection, PROJECT)?.unwrap();
    assert_eq!(second.task.id, "work-1");
    for claimed in [first, second] {
        let receipt = read_entry(&changes, PROJECT, &claimed.task.id)?.unwrap();
        assert_eq!(receipt.owner.as_deref(), Some("test-worker"));
        assert_eq!(receipt.claim_token.as_ref(), Some(&claimed.claim_token));
        assert_eq!(receipt.generation, 1);
    }
    Ok(())
}

#[test]
fn selection_facts_are_separate_bounded_and_disabled_without_a_transaction() -> Result<()> {
    let mut connection = Connection::open_in_memory()?;
    let mut autocommit = SelectionFacts::in_transaction(&connection);
    assert!(autocommit.is_none());
    for value in [false, true] {
        assert_eq!(
            SelectionFacts::fact(&mut autocommit, |x| &mut x.parents, "same", || Ok(value))?,
            value,
        );
    }

    let tx = connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let mut facts = SelectionFacts::in_transaction(&tx);
    let mut parent = |id: &str, value: bool| {
        SelectionFacts::fact(&mut facts, |x| &mut x.parents, id, || Ok(value))
    };
    let oversized = "a".repeat(MAX_SELECTION_FACT_ID_BYTES + 1);
    assert!(!parent(&oversized, false)?);
    assert!(parent(&oversized, true)?);
    assert!(!parent("shared", false)?);
    assert!(!parent("shared", true)?);
    assert!(SelectionFacts::fact(
        &mut facts,
        |x| &mut x.prerequisites,
        "shared",
        || Ok(true),
    )?);
    let error = SelectionFacts::fact(
        &mut facts,
        |x| &mut x.prerequisites,
        "invalid",
        || anyhow::bail!("damaged"),
    );
    assert_eq!(error.unwrap_err().to_string(), "damaged");
    assert!(SelectionFacts::fact(
        &mut facts,
        |x| &mut x.prerequisites,
        "invalid",
        || Ok(true),
    )?);
    for i in 0..MAX_SELECTION_FACTS {
        SelectionFacts::fact(
            &mut facts,
            |x| &mut x.parents,
            &format!("p-{i}"),
            || Ok(false),
        )?;
    }
    assert_eq!(facts.as_ref().unwrap().entries, MAX_SELECTION_FACTS);
    // Once full, uncached paths still go through the original reader.
    assert!(SelectionFacts::fact(
        &mut facts,
        |x| &mut x.parents,
        "overflow",
        || Ok(true),
    )?);
    assert!(!SelectionFacts::fact(
        &mut facts,
        |x| &mut x.parents,
        "overflow",
        || Ok(false),
    )?);
    tx.commit()?;
    Ok(())
}
