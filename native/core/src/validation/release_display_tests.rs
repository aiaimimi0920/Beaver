use super::*;
use crate::validation::{repository, settings, test_support::Fixture};
use std::fs;

#[test]
fn release_history_keeps_stable_recent_scope_and_rechecks_live_evidence() -> Result<()> {
    let mut fixture = Fixture::new()?;
    settings::save(
        &mut fixture.store,
        &json!({
            "projectId":"p","requestId":"release-history-settings",
            "expectedRevision":0,"settings":{"visualRequired":false}
        }),
    )?;
    let receipt = release::start(
        &mut fixture.store,
        &fixture.files,
        &json!({
            "projectId":"p","requestId":"release-history-test","preset":"Windows Desktop"
        }),
    )?;
    let mut ready: Release = repository::get(
        &fixture.store,
        "validationRelease",
        receipt["id"].as_str().unwrap(),
    )?;
    ready.created_at = "2026-12-09T22:00:00Z".into();
    fixture.store.put("validationRelease", &ready.id, &ready)?;
    let mut run: Run = repository::get(&fixture.store, "validationRun", &ready.run_ids[0])?;
    fixture.passing_code(&mut run)?;

    let mut row = ready.clone();
    row.run_ids.clear();
    row.id = "older-foreign".into();
    row.project_id = "other".into();
    row.created_at = "2026-12-10T20:00:00Z".into();
    row.scope_id = release::scope(&row)?;
    fixture.store.put("validationRelease", &row.id, &row)?;

    row.project_id = "p".into();
    row.scope_id = release::scope(&row)?;
    row.id = "early-insert-later-date".into();
    row.created_at = "2026-12-09T21:00:00Z".into();
    fixture.store.put("validationRelease", &row.id, &row)?;
    row.created_at = "2026-12-09T20:00:00Z".into();
    for index in 0..38 {
        row.id = format!("candidate-{index:02}");
        fixture.store.put("validationRelease", &row.id, &row)?;
    }
    let make_history = || list(&fixture.store, "p");
    let mut first = make_history()?.into_iter();
    assert_eq!(first.len(), 30);
    let accepted = first.next().unwrap().finish(&fixture.files);
    assert_eq!(accepted["id"], ready.id);
    assert_eq!(accepted["ready"], true);
    let ids: Vec<Value> = first
        .map(|prepared| prepared.finish(&fixture.files)["id"].clone())
        .collect();
    let expected: Vec<Value> = std::iter::once(json!("early-insert-later-date"))
        .chain(
            (10..38)
                .rev()
                .map(|index| json!(format!("candidate-{index:02}"))),
        )
        .collect();
    assert_eq!(ids, expected);

    let before_tamper = make_history()?.into_iter().next().unwrap();
    let log = repository::run_dir(&fixture.files, &run.id)?.join("gut.log");
    fs::write(log, "changed after the receipt was prepared")?;
    let tampered = before_tamper.finish(&fixture.files);
    assert_eq!(tampered["ready"], false);
    assert!(tampered["integrityError"]
        .as_str()
        .unwrap()
        .contains("gut.log"));

    // Same older rowid, outside this project's selection even without the cap.
    // Its full typed decode still invalidates the list, as before.
    fixture.store.put(
        "validationRelease",
        "older-foreign",
        &json!({"id":"older-foreign","projectId":"other"}),
    )?;
    let error = match list(&fixture.store, "p") {
        Ok(_) => panic!("ignored corrupt row outside the recent set"),
        Err(error) => error,
    };
    assert!(error.is::<serde_json::Error>());
    Ok(())
}
