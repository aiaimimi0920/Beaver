use super::{
    comparison, confirmation,
    model::{Release, Run},
    release, release_display, repository, settings,
    test_support::Fixture,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

#[path = "release_alpha_tests.rs"]
mod alpha;

fn start(fixture: &mut Fixture, request: &str) -> Result<Release> {
    let result = release::start(
        &mut fixture.store,
        &fixture.files,
        &json!({
            "projectId":"p", "requestId":request, "preset":"Windows Desktop"
        }),
    )?;
    repository::get(
        &fixture.store,
        "validationRelease",
        result["id"].as_str().unwrap(),
    )
}

fn export_input(release: &Release) -> Value {
    json!({"id":release.project_id,"releaseCheckId":release.id,
        "snapshotId":release.snapshot_id,"scopeId":release.scope_id,"preset":release.preset})
}

fn finish_runs(fixture: &mut Fixture, release: &Release) -> Result<()> {
    for id in &release.run_ids {
        let mut run: Run = repository::get(&fixture.store, "validationRun", id)?;
        if run.kind == "code" {
            fixture.passing_code(&mut run)?;
        } else {
            fixture.complete_visual(&mut run)?;
            let ids = run
                .evidence
                .iter()
                .map(|e| e.id.clone())
                .collect::<Vec<_>>();
            confirmation::confirm(
                &fixture.files,
                &mut fixture.store,
                &run.id,
                &run.snapshot_id,
                &ids,
                &format!("approve-{}", run.id),
                "ui",
            )?;
        }
    }
    Ok(())
}

#[test]
fn disabling_visual_checks_changes_only_new_candidates_and_never_waives_code() -> Result<()> {
    let mut fixture = Fixture::new()?;
    fixture.flow()?;
    let on = start(&mut fixture, "on")?;
    assert!(on.visual_required);
    assert_eq!(on.run_ids.len(), 2);
    let code_id = &on.run_ids[0];
    let mut code: Run = repository::get(&fixture.store, "validationRun", code_id)?;
    fixture.passing_code(&mut code)?;
    assert_eq!(release::inspect(&fixture.store, &on)?["ready"], false);
    settings::save(
        &mut fixture.store,
        &json!({"projectId":"p","requestId":"switch-off",
        "expectedRevision":0,"settings":{"visualRequired":false}}),
    )?;
    let repeated = start(&mut fixture, "on")?;
    assert_eq!(repeated.id, on.id);
    assert!(repeated.visual_required);
    let off = start(&mut fixture, "off")?;
    assert!(!off.visual_required);
    assert_eq!(off.run_ids.len(), 1);
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&off)).is_err());
    finish_runs(&mut fixture, &off)?;
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&off)).is_ok());
    assert_eq!(release::inspect(&fixture.store, &on)?["ready"], false);

    let mut code: Run = repository::get(&fixture.store, "validationRun", &off.run_ids[0])?;
    code.status = "failed".into();
    code.error = Some("A required assertion failed".into());
    fixture.save(&code)?;
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&off)).is_err());
    Ok(())
}

#[test]
fn human_visual_approval_cannot_clear_code_failures_or_missing_task_coverage() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let flow = fixture.flow()?;
    fixture.store.put(
        "validationCoverage",
        "task-1",
        &json!({
            "projectId":"p","taskId":"task-1","title":"Inventory","status":"missing"
        }),
    )?;
    let missing = start(&mut fixture, "missing")?;
    assert!(missing.missing.iter().any(|text| text.contains("task-1")));
    finish_runs(&mut fixture, &missing)?;
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&missing)).is_err());

    let mut definition = flow.definition.clone();
    definition.task_ids.push("task-1".into());
    repository::save_flow(&mut fixture.store, "p", definition, flow.revision)?;
    let complete = start(&mut fixture, "complete")?;
    assert!(complete.missing.is_empty());
    finish_runs(&mut fixture, &complete)?;
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&complete)).is_ok());
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&missing)).is_err());
    let mut code: Run = repository::get(&fixture.store, "validationRun", &complete.run_ids[0])?;
    code.code.as_mut().unwrap().exit_code = Some(1);
    fixture.save(&code)?;
    assert_eq!(release::inspect(&fixture.store, &complete)?["ready"], false);
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&complete)).is_err());
    Ok(())
}

#[test]
fn formal_export_is_bound_to_the_frozen_candidate_scope_and_artifacts() -> Result<()> {
    assert_frozen_candidate(Fixture::new()?)
}

#[test]
fn project_release_checks_use_project_evidence_and_reject_tampering() -> Result<()> {
    assert_frozen_candidate(Fixture::project()?)
}

fn assert_frozen_candidate(mut fixture: Fixture) -> Result<()> {
    fixture.flow()?;
    let release = start(&mut fixture, "candidate")?;
    finish_runs(&mut fixture, &release)?;
    let input = export_input(&release);
    fs::write(
        fixture.project.join("game.gd"),
        "extends Node\nvar value = 3\n",
    )?;
    let approved = release::authorize(&fixture.store, &fixture.files, &input)?;
    assert_eq!(approved.snapshot, release.snapshot);
    assert_ne!(approved.snapshot, fixture.files.capture(&fixture.project)?);
    for field in ["id", "snapshotId", "scopeId", "preset"] {
        let mut mismatched = input.clone();
        mismatched[field] = json!("different");
        assert!(
            release::authorize(&fixture.store, &fixture.files, &mismatched).is_err(),
            "{field}"
        );
    }
    let next = start(&mut fixture, "updated-candidate")?;
    assert_ne!(next.snapshot_id, release.snapshot_id);
    assert!(next.run_ids.iter().all(|id| !release.run_ids.contains(id)));
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&next)).is_err());

    let code_path = repository::run_dir(&fixture.files, &release.run_ids[0])?.join("gut.xml");
    let original = fs::read(&code_path)?;
    fs::write(&code_path, b"truncated")?;
    assert!(release::authorize(&fixture.store, &fixture.files, &input).is_err());
    fs::write(&code_path, original)?;
    let visual: Run = repository::get(&fixture.store, "validationRun", &release.run_ids[1])?;
    let image = repository::run_dir(&fixture.files, &visual.id)?.join(&visual.evidence[0].file);
    fs::remove_file(image)?;
    assert!(release::authorize(&fixture.store, &fixture.files, &input).is_err());
    Ok(())
}

#[test]
fn absent_flows_and_foreign_receipts_cannot_silently_reduce_release_scope() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let empty = start(&mut fixture, "empty")?;
    finish_runs(&mut fixture, &empty)?;
    assert!(!empty.missing.is_empty());
    assert_eq!(release::inspect(&fixture.store, &empty)?["ready"], false);
    fixture.flow()?;
    let complete = start(&mut fixture, "scoped")?;
    finish_runs(&mut fixture, &complete)?;
    let mut missing_run = complete.clone();
    missing_run.run_ids.pop();
    assert!(release::inspect(&fixture.store, &missing_run).is_err());
    let mut foreign_run = complete.clone();
    foreign_run.run_ids[0] = empty.run_ids[0].clone();
    assert!(release::inspect(&fixture.store, &foreign_run).is_err());
    let mut wrong_engine: Run =
        repository::get(&fixture.store, "validationRun", &complete.run_ids[1])?;
    wrong_engine.engine_version = "4.5.stable".into();
    fixture.save(&wrong_engine)?;
    assert_eq!(release::inspect(&fixture.store, &complete)?["ready"], false);
    let key = &complete.run_ids[0];
    let mut misbound: Run = repository::get(&fixture.store, "validationRun", key)?;
    misbound.id = repository::id();
    fixture.store.put("validationRun", key, &misbound)?;
    assert!(release::inspect(&fixture.store, &complete).is_err());
    assert_eq!(
        release_display::prepare(&fixture.store, &complete)?.finish(&fixture.files)["ready"],
        false
    );
    Ok(())
}

#[test]
fn shared_baseline_is_verified_again_between_prepared_release_results() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let flow = fixture.flow()?;
    let baseline = fixture.visual(&flow)?;
    let ids = baseline
        .evidence
        .iter()
        .map(|evidence| evidence.id.clone())
        .collect::<Vec<_>>();
    confirmation::confirm(
        &fixture.files,
        &mut fixture.store,
        &baseline.id,
        &baseline.snapshot_id,
        &ids,
        "approve-shared-baseline",
        "ui",
    )?;
    for key in ["candidate-a", "candidate-b"] {
        let release = start(&mut fixture, key)?;
        let mut code: Run = repository::get(&fixture.store, "validationRun", &release.run_ids[0])?;
        fixture.passing_code(&mut code)?;
        let mut visual: Run =
            repository::get(&fixture.store, "validationRun", &release.run_ids[1])?;
        fixture.complete_visual(&mut visual)?;
        comparison::compare(&fixture.files, &fixture.store, &mut visual)?;
        assert_eq!(visual.verdict, "autoPassed");
        fixture.save(&visual)?;
    }

    let mut listed = release_display::list(&fixture.store, "p")?.into_iter();
    assert_eq!(listed.len(), 2);
    assert_eq!(listed.next().unwrap().finish(&fixture.files)["ready"], true);
    let path = repository::run_dir(&fixture.files, &baseline.id)?.join(&baseline.evidence[0].file);
    fs::remove_file(path)?;

    // Both releases were already prepared and use the exact same baseline
    // record. The second release must still see that the file has gone away.
    let next = listed.next().unwrap().finish(&fixture.files);
    assert_eq!(next["ready"], false);
    assert!(next["integrityError"]
        .as_str()
        .unwrap()
        .contains("Evidence is missing or has changed"));
    assert!(release_display::list(&fixture.store, "p")?
        .into_iter()
        .all(|prepared| prepared.finish(&fixture.files)["ready"] == false));
    Ok(())
}

#[test]
fn localized_release_rejects_legacy_startup_evidence_without_invalidating_default_checks(
) -> Result<()> {
    let mut fixture = Fixture::new()?;
    let original = fixture.flow()?;
    let mut definition = original.definition;
    definition.config.locale = "ja".into();
    repository::save_flow(&mut fixture.store, "p", definition, original.revision)?;

    let old = start(&mut fixture, "localized-legacy")?;
    finish_runs(&mut fixture, &old)?;
    let display = release::inspect(&fixture.store, &old)?;
    assert_eq!(display["ready"], false);
    assert_eq!(display["items"][0]["kind"], "code");
    assert_eq!(display["items"][0]["passed"], true);
    assert_eq!(display["items"][1]["kind"], "visual");
    assert_eq!(display["items"][1]["status"], "completed");
    assert_eq!(display["items"][1]["verdict"], "userPassed");
    assert_eq!(display["items"][1]["passed"], false);
    assert!(display["items"][1]["error"]
        .as_str()
        .unwrap()
        .contains("语言在启动时生效"));
    assert!(release::authorize(&fixture.store, &fixture.files, &export_input(&old)).is_err());

    let current = start(&mut fixture, "localized-current")?;
    let id = &current.run_ids[1];
    let mut visual: Run = repository::get(&fixture.store, "validationRun", id)?;
    visual.runner_version = super::flow::LOCALE_RUNNER.into();
    fixture.save(&visual)?;
    finish_runs(&mut fixture, &current)?;
    assert_eq!(release::inspect(&fixture.store, &current)?["ready"], true);
    release::authorize(&fixture.store, &fixture.files, &export_input(&current))?;
    let mut visual: Run = repository::get(&fixture.store, "validationRun", id)?;
    visual.runner_version = "unknown-visual-runner".into();
    fixture.save(&visual)?;
    assert!(release::inspect(&fixture.store, &current).is_err());

    let mut control = Fixture::new()?;
    control.flow()?;
    let default = start(&mut control, "default-language")?;
    finish_runs(&mut control, &default)?;
    assert_eq!(release::inspect(&control.store, &default)?["ready"], true);
    release::authorize(&control.store, &control.files, &export_input(&default))?;
    Ok(())
}

#[test]
fn release_start_keeps_each_frozen_snapshot_and_rolls_back_failed_batch() -> Result<()> {
    let mut fixture = Fixture::new()?;
    let first = fixture.flow()?;
    let mut definition = first.definition.clone();
    definition.key = "follow-up-preview".into();
    definition.name = "Second required visual flow".into();
    let second = repository::save_flow(&mut fixture.store, "p", definition, 0)?;
    let frozen = fixture.files.capture(&fixture.project)?;
    let input = json!({
        "projectId":"p","requestId":"snapshot-batch","preset":"Windows Desktop"
    });
    fixture.store.connection.execute_batch(
        "CREATE TEMP TRIGGER refuse_visual_release_run BEFORE INSERT ON entities
         WHEN NEW.kind='validationRun' AND json_extract(NEW.value,'$.kind')='visual'
         BEGIN SELECT RAISE(ABORT,'fixture release visual row refused'); END;",
    )?;
    let error = release::start(&mut fixture.store, &fixture.files, &input).unwrap_err();
    assert!(error
        .to_string()
        .contains("fixture release visual row refused"));
    assert!(fixture.store.list::<Run>("validationRun")?.is_empty());
    assert!(fixture
        .store
        .list::<Release>("validationRelease")?
        .is_empty());
    assert!(
        super::requests::Request::new("validation.release.start", &input)?
            .replay(&fixture.store)?
            .is_none()
    );
    fixture
        .store
        .connection
        .execute_batch("DROP TRIGGER refuse_visual_release_run")?;

    let receipt = release::start(&mut fixture.store, &fixture.files, &input)?;
    let candidate: Release = repository::get(
        &fixture.store,
        "validationRelease",
        receipt["id"].as_str().unwrap(),
    )?;
    assert_eq!(candidate.snapshot, frozen);
    assert_eq!(candidate.snapshot_id, repository::digest(&frozen)?);
    assert_eq!(candidate.scope_id, release::scope(&candidate)?);
    assert_eq!(candidate.run_ids.len(), 3);
    let mut flow_ids = vec![];
    for id in &candidate.run_ids {
        let run: Run = repository::get(&fixture.store, "validationRun", id)?;
        assert!(run.managed);
        assert_eq!(run.release_id.as_deref(), Some(candidate.id.as_str()));
        assert_eq!(run.snapshot, frozen);
        assert_eq!(run.snapshot_id, candidate.snapshot_id);
        flow_ids.push(run.flow.map(|flow| (flow.id, flow.revision)));
    }
    assert_eq!(
        flow_ids,
        [
            None,
            Some((second.id, second.revision)),
            Some((first.id, first.revision))
        ]
    );

    fs::write(
        fixture.project.join("game.gd"),
        "extends Node\nvar value = 8\n",
    )?;
    assert_eq!(
        release::start(&mut fixture.store, &fixture.files, &input)?,
        receipt
    );
    assert_eq!(fixture.store.list::<Run>("validationRun")?.len(), 3);
    Ok(())
}
