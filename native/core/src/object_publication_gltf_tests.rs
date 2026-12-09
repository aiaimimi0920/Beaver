use super::{object_candidate_review::final_output_with, publication_fixture::*, run_fixture};
use crate::{
    object_catalog::ObjectFile,
    object_catalog_test_fixture::{capture_request, update_request, Fixture},
    object_registration,
    object_run_recovery::candidate,
    object_version_capture,
};
use anyhow::Result;
use serde_json::json;
use std::{fs, path::Path};

const MODEL: &str = "models/gate/triangle.gltf";
const BUFFER: &str = "models/shared/tri mesh.bin";
const URI: &str = "../shared/tri%20mesh.bin";
const MISSING: &str = "OBJECT_PUBLICATION_GLTF_DEPENDENCY_MISSING_OR_SHORT";

fn triangle_buffer() -> Vec<u8> {
    [0.0f32, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
        .into_iter()
        .flat_map(f32::to_le_bytes)
        .collect()
}

fn write_buffer(root: &Path, bytes: &[u8]) -> Result<()> {
    let path = root.join(BUFFER);
    fs::create_dir_all(path.parent().unwrap())?;
    fs::write(path, bytes)?;
    Ok(())
}

fn write_triangle(root: &Path, uri: &str, include_excluded_uris: bool) -> Result<()> {
    let mut scene = json!({
        "asset":{"version":"2.0"},
        "buffers":[{"uri":uri,"byteLength":36}],
        "bufferViews":[{"buffer":0,"byteLength":36,"target":34962}],
        "accessors":[{"bufferView":0,"componentType":5126,"count":3,"type":"VEC3",
                      "min":[0,0,0],"max":[1,1,0]}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0},"mode":4}]}],
        "nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0
    });
    if include_excluded_uris {
        scene["images"] = json!([
            {"uri":"data:image/png;base64,ZW1iZWRkZWQ="},
            {"uri":"https://example.invalid/do-not-fetch.png"},
            {"uri":"../../.godot/imported/cache.png"}
        ]);
    }
    let path = root.join(MODEL);
    fs::create_dir_all(path.parent().unwrap())?;
    fs::write(path, serde_json::to_vec(&scene)?)?;
    Ok(())
}

fn review_target(request: &candidate::Request) -> publication::ReviewTarget {
    publication::ReviewTarget {
        project_id: request.project_id.clone(),
        review_request_id: request.request_id.clone(),
        target: request.target.clone(),
    }
}

#[test]
fn publication_gltf_accepts_the_frozen_triangle_and_only_checks_local_source_uris() -> Result<()> {
    for include_excluded_uris in [false, true] {
        let f = fixture()?;
        let bytes = triangle_buffer();
        let candidate = final_output_with(&f, |root| {
            write_triangle(root, URI, include_excluded_uris)?;
            write_buffer(root, &bytes)
        })?;
        let approved = publication::publish(&f.runtime, &request(&f, &candidate)?)?;
        assert_eq!(approved.state, State::Published);
        assert_eq!(fs::read(f.temp.path().join(BUFFER))?, bytes);
        assert_eq!(
            f.object("hero")?.versions.last().unwrap().manifest["status"],
            "accepted"
        );
    }
    Ok(())
}

#[test]
fn publication_gltf_blocks_missing_empty_and_truncated_candidate_buffers() -> Result<()> {
    for bytes in [None, Some(vec![]), Some(vec![1, 2, 3])] {
        let f = fixture()?;
        let candidate = final_output_with(&f, |root| {
            write_triangle(root, URI, false)?;
            if let Some(bytes) = &bytes {
                write_buffer(root, bytes)?;
            }
            Ok(())
        })?;
        let report = candidate::prepare(&f.runtime, &candidate)?;
        assert!(report.rules.iter().all(|rule| rule.passed));
        let error = publication::preview(&f.runtime, &review_target(&candidate))
            .unwrap_err()
            .to_string();
        assert!(error.contains(MISSING) && error.contains(BUFFER), "{error}");
        assert!(f.object("hero")?.versions.is_empty());
        assert_eq!(f.count("object_publication")?, 0);
    }
    Ok(())
}

#[test]
fn publication_gltf_rechecks_existing_project_sidecar_before_writes_and_commit() -> Result<()> {
    let f = fixture()?;
    let bytes = triangle_buffer();
    write_buffer(f.temp.path(), &bytes)?;
    let candidate = final_output_with(&f, |root| write_triangle(root, URI, false))?;
    let request = request(&f, &candidate)?;
    let available = f.temp.path().join(BUFFER);

    fs::remove_file(&available)?;
    assert!(publication::publish(&f.runtime, &request)
        .unwrap_err()
        .to_string()
        .contains(MISSING));
    assert!(!f.temp.path().join(MODEL).exists());
    assert_eq!(f.count("object_publication")?, 0);

    fs::write(&available, &bytes)?;
    let pending = publication::execute_with(&f.runtime, &request, |point| {
        if point == "beforeCommit" {
            fs::remove_file(&available)?;
        }
        Ok(())
    })?;
    assert_eq!(pending.state, State::Applying);
    assert!(pending.error.unwrap().contains(MISSING));
    assert!(f.object("hero")?.versions.is_empty());
    assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
    // The operation may have materialized owned files, but no version was accepted.
    // Restoring this project-owned dependency allows retrying the same authorized result.
    fs::write(&available, &bytes)?;
    let published = publication::publish(&f.runtime, &request)?;
    assert_eq!(published.state, State::Published);
    assert!(published
        .preview
        .files
        .iter()
        .all(|file| file.path != BUFFER));
    assert_eq!(fs::read(&available)?, bytes);
    Ok(())
}

fn seed_accepted_triangle(f: &Fixture, with_buffer: bool) -> Result<()> {
    write_triangle(f.temp.path(), URI, false)?;
    if with_buffer {
        write_buffer(f.temp.path(), &triangle_buffer())?;
    }
    let mut update = update_request(&f.object("hero")?, "existing-triangle");
    update.files = [MODEL, BUFFER]
        .into_iter()
        .filter(|&path| with_buffer || path == MODEL)
        .map(|path| ObjectFile {
            path: path.into(),
            role: "resource".into(),
        })
        .collect();
    let object = object_registration::update(&f.runtime, &update)?.object;
    let captured =
        object_version_capture::capture(&f.runtime, &capture_request(&object, "capture-triangle"))?;
    run_fixture::accept(f, "hero", captured.version_id.as_deref().unwrap())?;
    mutate(
        f,
        "object_task",
        "head",
        "/identity/baseline",
        json!({"basePolicy":"latestAccepted"}),
    )?;
    Ok(())
}

#[test]
fn publication_gltf_checks_removed_and_short_replacements_of_an_unchanged_models_buffer(
) -> Result<()> {
    for replacement in [None, Some(vec![]), Some(vec![1, 2, 3])] {
        let f = fixture()?;
        seed_accepted_triangle(&f, true)?;
        let before = f.object("hero")?;
        let candidate = final_output_with(&f, |root| {
            if let Some(bytes) = &replacement {
                write_buffer(root, bytes)?;
            } else {
                fs::remove_file(root.join(BUFFER))?;
            }
            Ok(())
        })?;
        let report = candidate::prepare(&f.runtime, &candidate)?;
        assert!(report
            .files
            .iter()
            .any(|file| file.path == MODEL && file.before.is_some() && file.before == file.after));
        let error = publication::preview(&f.runtime, &review_target(&candidate))
            .unwrap_err()
            .to_string();
        assert!(error.contains(MISSING) && error.contains(BUFFER), "{error}");
        assert_eq!(f.object("hero")?, before);
        assert_eq!(fs::read(f.temp.path().join(BUFFER))?, triangle_buffer());
    }
    Ok(())
}

#[test]
fn publication_gltf_does_not_block_an_unrelated_edit_on_a_legacy_missing_buffer() -> Result<()> {
    let f = fixture()?;
    // Older, directly accepted versions may already lack a sidecar. A publication
    // which leaves both that model and its sidecar untouched must not rewrite them.
    seed_accepted_triangle(&f, false)?;
    let before = f.object("hero")?;
    let candidate = final_output_with(&f, |root| {
        fs::write(root.join("notes.txt"), "An unrelated note")?;
        Ok(())
    })?;
    let approved = publication::publish(&f.runtime, &request(&f, &candidate)?)?;
    assert_eq!(approved.state, State::Published);
    assert!(!f.temp.path().join(BUFFER).exists());
    assert_eq!(
        fs::read_to_string(f.temp.path().join("notes.txt"))?,
        "An unrelated note"
    );
    assert_eq!(f.object("hero")?.versions.first(), before.versions.first());
    Ok(())
}

#[test]
fn publication_gltf_rejects_local_uris_leaving_the_project() -> Result<()> {
    for uri in [
        "../../../outside.bin",
        "%2e%2e/%2e%2e/%2e%2e/outside.bin",
        "/outside.bin",
        "file:///outside.bin",
        "C:/outside.bin",
    ] {
        let f = fixture()?;
        let candidate = final_output_with(&f, |root| write_triangle(root, uri, false))?;
        candidate::prepare(&f.runtime, &candidate)?;
        assert!(
            publication::preview(&f.runtime, &review_target(&candidate))
                .unwrap_err()
                .to_string()
                .contains("OBJECT_PUBLICATION_GLTF_UNSAFE_DEPENDENCY"),
            "{uri}"
        );
    }
    Ok(())
}

#[cfg(any(unix, windows))]
#[test]
fn publication_gltf_rejects_a_linked_project_fallback() -> Result<()> {
    let f: Fixture = fixture()?;
    let candidate = final_output_with(&f, |root| write_triangle(root, URI, false))?;
    candidate::prepare(&f.runtime, &candidate)?;
    let outside = tempfile::tempdir()?;
    let bytes = triangle_buffer();
    let outside_file = outside.path().join("tri mesh.bin");
    fs::write(&outside_file, &bytes)?;
    let alias = f.temp.path().join("models").join("shared");
    fs::create_dir_all(alias.parent().unwrap())?;
    #[cfg(unix)]
    std::os::unix::fs::symlink(outside.path(), &alias)?;
    #[cfg(windows)]
    {
        let status = std::process::Command::new("cmd.exe")
            .args(["/D", "/C", "mklink", "/J"])
            .arg(&alias)
            .arg(outside.path())
            .output()?;
        anyhow::ensure!(
            status.status.success(),
            "Fixture junction creation failed: {status:?}"
        );
    }
    let result = publication::preview(&f.runtime, &review_target(&candidate));
    #[cfg(unix)]
    fs::remove_file(alias)?;
    #[cfg(windows)]
    fs::remove_dir(alias)?;
    assert!(result
        .unwrap_err()
        .to_string()
        .contains("OBJECT_PUBLICATION_GLTF_UNSAFE_DEPENDENCY"));
    assert_eq!(fs::read(outside_file)?, bytes);
    Ok(())
}
