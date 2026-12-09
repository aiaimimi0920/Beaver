//! Formal authorizations re-evaluate old auto receipts without rewriting history.
use super::*;
use crate::validation::{judgment, model::Baseline};
use std::path::PathBuf;

fn png(fixture: &Fixture, run: &Run) -> Result<PathBuf> {
    Ok(repository::run_dir(&fixture.files, &run.id)?.join(&run.evidence[0].file))
}

fn overlay(fixture: &Fixture, run: &mut Run, alpha: u8) -> Result<()> {
    let path = png(fixture, run)?;
    image::RgbaImage::from_fn(64, 64, |x, y| {
        image::Rgba([
            0,
            0,
            0,
            if (16..48).contains(&x) && (16..48).contains(&y) {
                alpha
            } else {
                0
            },
        ])
    })
    .save(&path)?;
    run.evidence[0].sha256 = crate::files::file_hash(&path)?.unwrap();
    fixture.save(run)
}

fn legacy_project(alpha: u8) -> Result<(Fixture, Release, Run, Run)> {
    let mut fixture = Fixture::project()?;
    let flow = fixture.flow()?;
    let mut source = fixture.visual(&flow)?;
    overlay(&fixture, &mut source, 255)?;
    let ids = source
        .evidence
        .iter()
        .map(|item| item.id.clone())
        .collect::<Vec<_>>();
    let approved = confirmation::confirm(
        &fixture.files,
        &mut fixture.store,
        &source.id,
        &source.snapshot_id,
        &ids,
        "approve-overlay",
        "ui",
    )?;
    let mut release = start(&mut fixture, "historical-release")?;
    release
        .exports
        .push(json!({"path":"published.zip","status":"success"}));
    fixture
        .store
        .put("validationRelease", &release.id, &release)?;
    let mut code: Run = repository::get(&fixture.store, "validationRun", &release.run_ids[0])?;
    fixture.passing_code(&mut code)?;
    let mut candidate: Run = repository::get(&fixture.store, "validationRun", &release.run_ids[1])?;
    fixture.complete_visual(&mut candidate)?;
    overlay(&fixture, &mut candidate, alpha)?;
    comparison::compare(&fixture.files, &fixture.store, &mut candidate)?;
    let expected = if alpha == 255 {
        "autoPassed"
    } else {
        "needsReview"
    };
    assert_eq!(candidate.verdict, expected);
    assert_eq!(candidate.judgments[0]["method"], judgment::METHOD);
    // v1 measured the exact same frozen bytes as RGB and passed both points.
    candidate.verdict = "autoPassed".into();
    let legacy = candidate.judgments.last_mut().unwrap();
    legacy["method"] = json!(judgment::LEGACY_METHOD);
    legacy["verdict"] = json!("autoPassed");
    for finding in legacy["findings"].as_array_mut().unwrap() {
        finding["score"] = json!(1.0);
        finding["worstTile"] = json!(1.0);
        finding["passed"] = json!(true);
    }
    fixture.save(&candidate)?;
    Ok((fixture, release, candidate, approved))
}

#[test]
fn old_green_overlay_remains_in_history_but_cannot_authorize_a_new_export() -> Result<()> {
    let (fixture, release, candidate, approved) = legacy_project(0)?;
    let previous: Baseline = repository::get(
        &fixture.store,
        "validationBaseline",
        candidate.baseline_id.as_ref().unwrap(),
    )?;
    let archive = release_display::prepare(&fixture.store, &release)?.finish(&fixture.files);
    assert_eq!(archive["ready"], true);
    assert_eq!(archive["exports"], json!(release.exports));
    let error =
        release::authorize(&fixture.store, &fixture.files, &export_input(&release)).unwrap_err();
    assert!(error.to_string().contains("透明度复核未通过"));
    let historical: Run = repository::get(&fixture.store, "validationRun", &candidate.id)?;
    assert_eq!(
        serde_json::to_value(&historical)?,
        serde_json::to_value(&candidate)?
    );
    let current_approval: Run = repository::get(&fixture.store, "validationRun", &approved.id)?;
    assert_eq!(
        serde_json::to_value(&current_approval)?,
        serde_json::to_value(&approved)?
    );
    let pinned: Baseline = repository::get(&fixture.store, "validationBaseline", &previous.id)?;
    assert_eq!(
        serde_json::to_value(&pinned)?,
        serde_json::to_value(&previous)?
    );
    let durable: Release = repository::get(&fixture.store, "validationRelease", &release.id)?;
    assert_eq!(durable.exports, release.exports);
    Ok(())
}

#[test]
fn a_fresh_legacy_recheck_accepts_matching_content_and_still_rejects_tampering() -> Result<()> {
    let (fixture, release, candidate, approved) = legacy_project(255)?;
    let input = export_input(&release);
    assert_eq!(
        release::authorize(&fixture.store, &fixture.files, &input)?.id,
        release.id
    );
    let saved: Run = repository::get(&fixture.store, "validationRun", &candidate.id)?;
    assert_eq!(saved.judgments, candidate.judgments);
    for run in [&candidate, &approved] {
        let path = png(&fixture, run)?;
        let original = fs::read(&path)?;
        // Same dimensions, same visible content, different authenticated input bytes.
        let mut tampered = original.clone();
        tampered.push(7);
        fs::write(&path, &tampered)?;
        let error = release::authorize(&fixture.store, &fixture.files, &input).unwrap_err();
        assert!(error
            .to_string()
            .contains("Evidence is missing or has changed"));
        fs::write(&path, original)?;
    }
    assert_eq!(
        release::authorize(&fixture.store, &fixture.files, &input)?.id,
        release.id
    );
    Ok(())
}
