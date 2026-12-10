use super::*;
use crate::validation::test_support::Fixture;
use std::fs;

fn flow(key: &str, name: &str, retired: &str) -> Value {
    json!({
        "key":key,"name":name,"category":"feature",
        "purpose":"Review the authored scene","entry":"game.gd",
        "retiredReason":retired,
        "steps":[{"id":"ready","kind":"wait","frames":4},{"id":"view","kind":"capture"}]
    })
}

fn write_manifest(fixture: &Fixture, flows: Vec<Value>) -> Result<()> {
    let document = json!({
        "schemaVersion":1,
        "revisionReason":"Author changed the playable scene",
        "flows":flows
    });
    fs::write(
        fixture.project.join("beaver.validation.json"),
        serde_json::to_vec(&document)?,
    )?;
    Ok(())
}

fn read_runs(fixture: &Fixture, receipt: &Value) -> Result<Vec<Run>> {
    receipt["runIds"]
        .as_array()
        .context("Missing run IDs")?
        .iter()
        .map(|id| repository::get(&fixture.store, "validationRun", id.as_str().unwrap()))
        .collect()
}

fn scope(rows: &[Run]) -> Vec<(&str, u32)> {
    rows.iter()
        .map(|run| match run.flow.as_ref() {
            Some(flow) => (flow.definition.key.as_str(), flow.revision),
            None => ("code", 0),
        })
        .collect()
}

#[test]
fn run_all_uses_active_author_flows_from_same_frozen_snapshot() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let manual = serde_json::from_value(flow("manual", "Registered manually", ""))?;
    repository::save_flow(&mut fixture.store, "p", manual, 0)?;
    write_manifest(
        &fixture,
        vec![
            flow("game", "First authored flow", ""),
            flow("prototype", "Archived prototype", "Parked"),
        ],
    )?;
    let first_request = json!({"projectId":"p","requestId":"first-author-batch"});
    let first_snapshot = fixture.files.capture(&fixture.project)?;
    let method = "validation.run.all";
    let first = enqueue(&mut fixture.store, &fixture.files, method, &first_request)?;
    let first_runs = read_runs(&fixture, &first)?;
    assert_eq!(
        scope(&first_runs),
        [("code", 0), ("game", 1), ("manual", 1)]
    );
    assert!(first_runs.iter().all(|run| {
        run.managed && run.snapshot == first_snapshot && run.snapshot_id == first["snapshotId"]
    }));

    write_manifest(
        &fixture,
        vec![
            flow("game", "Replaced by new scene", "Retired"),
            flow("prototype", "Reactivated prototype", ""),
            flow("camera", "New camera test", ""),
        ],
    )?;
    assert_eq!(
        enqueue(&mut fixture.store, &fixture.files, method, &first_request)?,
        first
    );
    let changed_request = json!({"projectId":"p","requestId":"changed-author-batch"});
    let changed_snapshot = fixture.files.capture(&fixture.project)?;
    let next = enqueue(&mut fixture.store, &fixture.files, method, &changed_request)?;
    let next_runs = read_runs(&fixture, &next)?;
    assert_eq!(
        scope(&next_runs),
        [("code", 0), ("camera", 1), ("prototype", 2), ("manual", 1)]
    );
    assert_ne!(next["snapshotId"], first["snapshotId"]);
    assert!(next_runs.iter().all(|run| {
        run.managed && run.snapshot == changed_snapshot && run.snapshot_id == next["snapshotId"]
    }));
    let prior = read_runs(&fixture, &first)?;
    assert_eq!(scope(&prior), scope(&first_runs));
    assert!(prior.iter().all(|run| run.snapshot == first_snapshot));
    Ok(())
}

#[test]
fn run_all_rejects_malformed_manifest_and_registry_without_partial_writes() -> Result<()> {
    let mut fixture = Fixture::new()?;
    repository::save_flow(
        &mut fixture.store,
        "p",
        serde_json::from_value(flow("manual", "Registered manually", ""))?,
        0,
    )?;
    fixture.store.put(
        "validationFlow",
        "bad-foreign-flow",
        &json!({"id":"bad-foreign-flow","projectId":"foreign"}),
    )?;
    let stored = fixture.store.list::<Value>("validationFlow")?;
    let revisions = fixture.store.list::<Value>("validationFlowRevision")?;
    let method = "validation.run.all";
    let input = json!({"projectId":"p","requestId":"retry-malformed-batch"});
    let no_writes = |fixture: &Fixture| -> Result<()> {
        assert_eq!(fixture.store.list::<Value>("validationFlow")?, stored);
        assert_eq!(
            fixture.store.list::<Value>("validationFlowRevision")?,
            revisions
        );
        assert!(fixture
            .store
            .get::<Value>("validationManifest", "p")?
            .is_none());
        assert!(fixture.store.list::<Run>("validationRun")?.is_empty());
        assert!(Request::new(method, &input)?
            .replay(&fixture.store)?
            .is_none());
        Ok(())
    };

    let ready = flow("new", "New author flow", "");
    let mut invalid = flow("bad", "Malformed author flow", "");
    invalid["steps"] = json!([null]);
    write_manifest(&fixture, vec![ready.clone(), invalid])?;
    let error = enqueue(&mut fixture.store, &fixture.files, method, &input).unwrap_err();
    assert!(format!("{error:#}").contains("Invalid validation flows"));
    no_writes(&fixture)?;

    write_manifest(&fixture, vec![ready])?;
    let registry_error = repository::flows(&fixture.store, "p").unwrap_err();
    let error = enqueue(&mut fixture.store, &fixture.files, method, &input).unwrap_err();
    assert!(error.is::<serde_json::Error>());
    assert_eq!(format!("{error:#}"), format!("{registry_error:#}"));
    no_writes(&fixture)?;

    fixture.store.remove("validationFlow", "bad-foreign-flow")?;
    let receipt = enqueue(&mut fixture.store, &fixture.files, method, &input)?;
    assert_eq!(
        scope(&read_runs(&fixture, &receipt)?),
        [("code", 0), ("new", 1), ("manual", 1)]
    );
    Ok(())
}
