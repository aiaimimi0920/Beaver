use super::*;
use crate::validation::test_support::Fixture;
use std::fs;

fn manifest() -> Value {
    json!({
        "schemaVersion":1,
        "revisionReason":"作者更新",
        "flows":[
            {"key":"play","name":"游戏流程","category":"feature","purpose":"查看状态",
                "steps":[{"id":"check","kind":"capture"}]},
            {"key":"roam","name":"漫游流程","category":"roaming","purpose":"探索路线",
                "roaming":{"actions":["jump","walk"],"rounds":3,"minFrames":3,"maxFrames":8},
                "steps":[]},
            {"key":"old","name":"旧流程","category":"ui","purpose":"保留历史",
                "retiredReason":"已有替代流程","steps":[{"id":"old","kind":"capture"}]}
        ]
    })
}

fn write_manifest(fixture: &Fixture, input: &Value) -> Result<Snapshot> {
    fs::write(
        fixture.project.join("beaver.validation.json"),
        serde_json::to_vec(input)?,
    )?;
    fixture.files.capture(&fixture.project)
}

#[test]
fn manifest_import_keeps_frozen_flows_and_same_hash_manual_revision() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let mut document = manifest();
    let before = write_manifest(&fixture, &document)?;
    let original = import_manifest(&mut fixture.store, &fixture.files, "p", &before)?;
    assert_eq!(original.len(), 3);
    assert_eq!(original[0].reason, "作者更新");
    assert_eq!(original[1].definition.steps.len(), 12);
    assert_eq!(original[2].definition.retired_reason, "已有替代流程");

    let play = &original[0];
    let revision_id = format!("{}:1", play.id);
    let frozen = fixture
        .store
        .get::<Value>("validationFlowRevision", &revision_id)?;
    let mut definition = play.definition.clone();
    definition.name = "人工修订".into();
    let revised = repository::prepare_flow(&fixture.store, "p", definition, 1, "保留人工修改")?;
    requests::commit(&mut fixture.store, repository::flow_records(&revised)?)?;
    let current = import_manifest(&mut fixture.store, &fixture.files, "p", &before)?;
    assert!(current.iter().any(|row| {
        row.id == play.id
            && row.revision == 2
            && row.definition.name == "人工修订"
            && row.reason == "保留人工修改"
    }));

    document.as_object_mut().unwrap().remove("revisionReason");
    document["flows"][0]["name"] = json!("清单内容确实改变");
    let changed = write_manifest(&fixture, &document)?;
    let updated = import_manifest(&mut fixture.store, &fixture.files, "p", &changed)?;
    assert_eq!(updated[0].revision, 3);
    assert_eq!(updated[0].reason, "Updated by delivered game manifest");
    assert_eq!(updated[1].definition, original[1].definition);
    assert_eq!(updated[2].definition, original[2].definition);
    assert_eq!(
        fixture
            .store
            .get::<Value>("validationFlowRevision", &revision_id)?,
        frozen
    );
    Ok(())
}

#[test]
fn manifest_import_keeps_error_order_and_rolls_back_partial_flow_writes() -> Result<()> {
    let mut fixture = Fixture::new()?;
    fixture.store.put(
        "task",
        "other-task",
        &json!({"id":"other-task","projectId":"other"}),
    )?;
    let mut later_wrong_owner = manifest();
    later_wrong_owner["flows"][2]["taskIds"] = json!(["other-task"]);
    let mut later_unknown = later_wrong_owner.clone();
    later_unknown["flows"][2]["unknownField"] = json!(true);
    for (bad, expected) in [
        (
            Value::Null,
            "Unsupported beaver.validation.json schemaVersion",
        ),
        (
            json!({"schemaVersion":1}),
            "invalid type: null, expected a sequence",
        ),
        (
            json!({"schemaVersion":1,"flows":null}),
            "invalid type: null, expected a sequence",
        ),
        (later_wrong_owner, "Flow task belongs to another project"),
        (later_unknown, "unknown field `unknownField`"),
    ] {
        let capture = write_manifest(&fixture, &bad)?;
        let error = import_manifest(&mut fixture.store, &fixture.files, "p", &capture).unwrap_err();
        assert!(format!("{error:#}").contains(expected), "{error:#}");
        assert!(repository::flows(&fixture.store, "p")?.is_empty());
        assert!(fixture
            .store
            .get::<Value>("validationManifest", "p")?
            .is_none());
    }

    let snapshot = write_manifest(&fixture, &manifest())?;
    fixture.store.connection.execute_batch(
        "CREATE TEMP TRIGGER fail_second_flow BEFORE INSERT ON entities
         WHEN NEW.kind='validationFlowRevision' AND EXISTS(
             SELECT 1 FROM entities WHERE kind='validationFlowRevision')
         BEGIN SELECT RAISE(ABORT,'fixture blocked second revision'); END;",
    )?;
    let error = import_manifest(&mut fixture.store, &fixture.files, "p", &snapshot).unwrap_err();
    assert!(error
        .to_string()
        .contains("fixture blocked second revision"));
    assert!(repository::flows(&fixture.store, "p")?.is_empty());
    assert!(fixture
        .store
        .list::<Value>("validationFlowRevision")?
        .is_empty());
    assert!(fixture
        .store
        .get::<Value>("validationManifest", "p")?
        .is_none());
    fixture
        .store
        .connection
        .execute_batch("DROP TRIGGER fail_second_flow")?;
    assert_eq!(
        import_manifest(&mut fixture.store, &fixture.files, "p", &snapshot)?.len(),
        3
    );
    Ok(())
}
