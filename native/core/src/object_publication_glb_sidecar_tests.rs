use super::{
    object_candidate_review::final_output_with,
    object_publication_glb::{external_triangle, seed_accepted_model, write_model, INDICES, MODEL},
    publication_fixture::*,
};
use crate::object_run_recovery::candidate;
use anyhow::Result;
use std::{fs, path::Path};

const URI: &str = "../shared/triangle%20indices.bin";
const SIDECAR: &str = "models/shared/triangle indices.bin";
const MISSING: &str = "OBJECT_PUBLICATION_GLTF_DEPENDENCY_MISSING_OR_SHORT";

fn write_sidecar(root: &Path, bytes: &[u8]) -> Result<()> {
    let path = root.join(SIDECAR);
    fs::create_dir_all(path.parent().unwrap())?;
    fs::write(path, bytes)?;
    Ok(())
}

#[test]
fn publication_glb_checks_real_mixed_embedded_and_candidate_sidecar_outputs() -> Result<()> {
    let model = external_triangle(URI)?;
    for bytes in [None, Some(&INDICES[..2]), Some(INDICES.as_slice())] {
        let f = fixture()?;
        let candidate = final_output_with(&f, |root| {
            write_model(root, &model)?;
            if let Some(bytes) = bytes {
                write_sidecar(root, bytes)?;
            }
            Ok(())
        })?;
        let result = request(&f, &candidate);
        if bytes == Some(INDICES.as_slice()) {
            let approved = publication::publish(&f.runtime, &result?)?;
            assert_eq!(approved.state, State::Published);
            assert_eq!(fs::read(f.temp.path().join(MODEL))?, model);
            assert_eq!(fs::read(f.temp.path().join(SIDECAR))?, INDICES);
            assert!(approved
                .preview
                .files
                .iter()
                .any(|file| file.path == SIDECAR));
        } else {
            let error = result.unwrap_err().to_string();
            assert!(
                error.contains(MISSING) && error.contains(MODEL) && error.contains(SIDECAR),
                "{error}"
            );
            assert!(!f.temp.path().join(MODEL).exists());
            assert!(f.object("hero")?.versions.is_empty());
            assert_eq!(f.count("object_publication")?, 0);
        }
    }
    Ok(())
}

#[test]
fn publication_glb_keeps_accepted_model_on_attempt_to_remove_unchanged_sidecar() -> Result<()> {
    let f = fixture()?;
    let model = external_triangle(URI)?;
    write_sidecar(f.temp.path(), &INDICES)?;
    seed_accepted_model(&f, &model, &[SIDECAR])?;
    let existing = f.object("hero")?;
    let candidate = final_output_with(&f, |root| {
        fs::remove_file(root.join(SIDECAR))?;
        Ok(())
    })?;
    let report = candidate::prepare(&f.runtime, &candidate)?;
    assert!(report
        .files
        .iter()
        .any(|file| file.path == MODEL && file.before.is_some() && file.before == file.after));
    let error = request(&f, &candidate).unwrap_err().to_string();
    assert!(
        error.contains(MISSING) && error.contains(SIDECAR),
        "{error}"
    );
    assert_eq!(f.object("hero")?, existing);
    assert_eq!(fs::read(f.temp.path().join(MODEL))?, model);
    assert_eq!(fs::read(f.temp.path().join(SIDECAR))?, INDICES);
    Ok(())
}

#[test]
fn publication_glb_rechecks_mutable_project_sidecar_and_retries_same_intent() -> Result<()> {
    let f = fixture()?;
    let model = external_triangle(URI)?;
    write_sidecar(f.temp.path(), &INDICES)?;
    let candidate = final_output_with(&f, |root| write_model(root, &model))?;
    let request = request(&f, &candidate)?;
    let pending = publication::execute_with(&f.runtime, &request, |point| {
        if point == "beforeCommit" {
            fs::remove_file(f.temp.path().join(SIDECAR))?;
        }
        Ok(())
    })?;
    assert_eq!(pending.state, State::Applying);
    assert!(pending.error.unwrap().contains(MISSING));
    assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
    assert!(f.object("hero")?.versions.is_empty());

    write_sidecar(f.temp.path(), &INDICES)?;
    let approved = publication::publish(&f.runtime, &request)?;
    assert_eq!(approved.state, State::Published);
    assert!(approved
        .preview
        .files
        .iter()
        .all(|file| file.path != SIDECAR));
    assert_eq!(fs::read(f.temp.path().join(MODEL))?, model);
    assert_eq!(fs::read(f.temp.path().join(SIDECAR))?, INDICES);
    assert_eq!(f.count("object_publication")?, 1);
    Ok(())
}
