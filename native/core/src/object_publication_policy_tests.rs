use super::{object_candidate_review::final_output_with, publication_fixture::*, run_fixture};
use crate::{
    object_attempt::{self, State as AttemptState},
    object_attempt_checks as checks,
    object_attempt_view::{self, Target},
    object_catalog::ObjectReference,
    object_run_recovery::{self as recovery, candidate, resume},
};
use anyhow::Result;
use serde_json::json;
use std::{fs, sync::atomic::AtomicBool};

#[test]
fn publication_cannot_accept_empty_or_reference_only_creative_output() -> Result<()> {
    const ISSUE: &str = "OBJECT_PUBLICATION_NO_OWNED_CONTENT";
    for mode in ["empty", "zero-byte", "reference-only"] {
        let f = fixture()?;
        if mode == "reference-only" {
            let fixed = run_fixture::capture(&f, "rival", "fixture", "fixed reference", vec![])?;
            run_fixture::accept(&f, "rival", &fixed)?;
            let current = run_fixture::capture(
                &f,
                "hero",
                "accepted",
                "last usable result",
                vec![ObjectReference {
                    project_id: "project-1".into(),
                    object_id: "rival".into(),
                    version_id: Some(fixed),
                }],
            )?;
            run_fixture::accept(&f, "hero", &current)?;
            mutate(
                &f,
                "object_task",
                "head",
                "/identity/baseline",
                json!({"basePolicy":"latestAccepted"}),
            )?;
        }
        let candidate = final_output_with(&f, |root| {
            fs::remove_file(root.join("hero.gd"))?;
            if mode == "zero-byte" {
                fs::write(root.join("hero.glb"), [])?;
            } else if mode == "reference-only" {
                fs::remove_file(root.join("hero.tscn"))?;
                assert_eq!(
                    fs::read_to_string(root.join("rival.tscn"))?,
                    "fixed reference"
                );
            }
            Ok(())
        })?;
        // The workflow can still examine these frozen outputs and request rework.
        // A passing structure/checkpoint report is not evidence that an asset exists.
        let report = candidate::prepare(&f.runtime, &candidate)?;
        assert!(report.rules.iter().all(|rule| rule.passed));
        let before = f.object("hero")?;
        let target = publication::ReviewTarget {
            project_id: candidate.project_id.clone(),
            target: candidate.target.clone(),
            review_request_id: candidate.request_id.clone(),
        };
        assert!(publication::preview(&f.runtime, &target)
            .unwrap_err()
            .to_string()
            .contains(ISSUE));
        let attempted = Request {
            request_id: "accept-empty-output".into(),
            project_id: target.project_id,
            target: target.target,
            review_request_id: target.review_request_id,
            preview_digest: "0".repeat(64),
            acceptance_note: "Ready to accept".into(),
            confirm_files: true,
            confirm_replacement: true,
            feedback: vec![],
        };
        assert!(publication::publish(&f.runtime, &attempted)
            .unwrap_err()
            .to_string()
            .contains(ISSUE));
        assert_eq!(f.object("hero")?, before);
        assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
        assert_eq!(f.count("object_publication")?, 0);
        assert!(!f.temp.path().join("hero.glb").exists());
        if mode == "reference-only" {
            assert_eq!(
                fs::read_to_string(f.temp.path().join("hero.tscn"))?,
                "last usable result"
            );
        }
    }
    Ok(())
}

#[test]
fn publication_allows_owned_game_content_with_optional_empty_files() -> Result<()> {
    let f = fixture()?;
    let script = "extends Node\nvar is_open := false\nfunc press() -> void:\n\tis_open = true\n";
    let candidate = final_output_with(&f, |root| {
        fs::write(root.join("hero.gd"), script)?;
        fs::write(root.join("notes.txt"), [])?;
        Ok(())
    })?;
    let approved = publication::publish(&f.runtime, &request(&f, &candidate)?)?;
    assert_eq!(approved.state, State::Published);
    assert_eq!(fs::read_to_string(f.temp.path().join("hero.gd"))?, script);
    assert_eq!(fs::metadata(f.temp.path().join("notes.txt"))?.len(), 0);
    assert_eq!(task_record(&f, "head")?.status, "accepted");
    Ok(())
}

#[test]
fn publication_compares_historical_output_with_current_head_and_requires_replacement_consent(
) -> Result<()> {
    let f = fixture()?;
    let old = run_fixture::capture(&f, "hero", "old", "old", vec![])?;
    run_fixture::accept(&f, "hero", &old)?;
    let current = run_fixture::capture(&f, "hero", "current", "current", vec![])?;
    run_fixture::accept(&f, "hero", &current)?;
    mutate(
        &f,
        "object_task",
        "head",
        "/identity/baseline",
        json!({"basePolicy":"pinnedVersion", "selectedVersionId":old}),
    )?;
    let review_request = final_output_with(&f, |root| {
        fs::write(root.join("hero.tscn"), "candidate from historical baseline")?;
        Ok(())
    })?;
    let mut req = request(&f, &review_request)?;
    let preview = publication::preview(&f.runtime, &review(&req))?;
    assert_eq!(preview.baseline_version_id, Some(old));
    assert_eq!(preview.accepted_version_id, Some(current));
    assert!(preview.replacement_required);
    let path = preview
        .paths
        .iter()
        .find(|p| p.path == "hero.tscn")
        .unwrap();
    assert_eq!(
        path.before,
        crate::files::file_hash(&f.temp.path().join("hero.tscn"))?
    );
    assert!(publication::publish(&f.runtime, &req)
        .unwrap_err()
        .to_string()
        .contains("CONFIRMATION_REQUIRED"));
    assert_eq!(f.count("object_publication")?, 0);
    assert_eq!(
        fs::read_to_string(f.temp.path().join("hero.tscn"))?,
        "current"
    );
    req.confirm_replacement = true;
    let published = publication::publish(&f.runtime, &req)?;
    assert_eq!(published.state, State::Published);
    assert_eq!(
        fs::read_to_string(f.temp.path().join("hero.tscn"))?,
        "candidate from historical baseline"
    );
    assert_eq!(f.object("hero")?.versions.len(), 3);
    Ok(())
}

#[test]
fn publication_rejects_foreign_outputs_and_changes_to_fixed_references() -> Result<()> {
    for mode in ["foreign", "reference-change", "reference-preserved"] {
        let f = fixture()?;
        let reference = run_fixture::capture(&f, "rival", "rival", "fixed reference", vec![])?;
        run_fixture::accept(&f, "rival", &reference)?;
        if mode != "foreign" {
            let own = run_fixture::capture(
                &f,
                "hero",
                "hero",
                "own",
                vec![ObjectReference {
                    project_id: "project-1".into(),
                    object_id: "rival".into(),
                    version_id: Some(reference),
                }],
            )?;
            run_fixture::accept(&f, "hero", &own)?;
            mutate(
                &f,
                "object_task",
                "head",
                "/identity/baseline",
                json!({"basePolicy":"latestAccepted"}),
            )?;
        }
        let candidate = final_output_with(&f, |root| {
            if mode != "reference-preserved" {
                fs::write(root.join("rival.tscn"), "unauthorized")?;
            }
            Ok(())
        })?;
        candidate::prepare(&f.runtime, &candidate)?;
        let target = publication::ReviewTarget {
            project_id: candidate.project_id.clone(),
            target: candidate.target.clone(),
            review_request_id: candidate.request_id.clone(),
        };
        if mode == "reference-preserved" {
            let preview = publication::preview(&f.runtime, &target)?;
            assert!(preview.files.iter().all(|f| f.path != "rival.tscn"));
            assert!(preview.paths.iter().all(|p| p.path != "rival.tscn"));
            assert_eq!(
                publication::publish(&f.runtime, &request(&f, &candidate)?)?.state,
                State::Published
            );
            assert_eq!(f.object("hero")?.references[0].object_id, "rival");
        } else {
            let error = publication::preview(&f.runtime, &target)
                .unwrap_err()
                .to_string();
            assert!(
                error.contains(if mode == "foreign" {
                    "FOREIGN_FILE"
                } else {
                    "FIXED_REFERENCE_CHANGED"
                }),
                "{error}"
            );
            assert_eq!(f.count("object_publication")?, 0);
        }
        assert_eq!(
            fs::read_to_string(f.temp.path().join("rival.tscn"))?,
            "fixed reference"
        );
    }
    Ok(())
}

#[test]
fn publication_requires_recorded_disposition_of_rework_feedback() -> Result<()> {
    let f = fixture()?;
    let original = ready(&f)?;
    let verification = super::object_recovery_verification::request(&f, "verify-rework")?;
    recovery::verify(&f.runtime, &verification, false)?;
    let rework = resume::Request {
        project_id: "project-1".into(),
        request_id: "rework".into(),
        target: recovery::get(&f.runtime, "project-1", "head")?
            .unwrap()
            .target,
        verification_request_id: verification.request_id,
        advance: None,
        rework: Some(resume::rework::Approval {
            review_request_id: original.review_request_id,
            attempt_id: original.target.attempt_id,
            fine_task_id: "fine-b".into(),
            feedback: "Reduce movement speed".into(),
            image: None,
            preview_frame: None,
            relocation: None,
        }),
    };
    let (_, lease) = resume::execute(&f.runtime, &rework, &AtomicBool::new(false))?;
    let lease = lease.unwrap();
    fs::write(
        workspace(&f, lease.record())?.join("hero.gd"),
        "extends Node\nvar speed = 1\n",
    )?;
    let target = Target::from_record(lease.record());
    object_attempt::finish(
        &f.runtime,
        lease,
        AttemptState::AwaitingGate,
        None,
        &AtomicBool::new(false),
    )?;
    checks::run(
        &f.runtime,
        &checks::Request {
            project_id: "project-1".into(),
            request_id: "check-rework".into(),
            target: target.clone(),
        },
    )?;
    let mut req = request(
        &f,
        &candidate::Request {
            project_id: "project-1".into(),
            request_id: "review-rework".into(),
            target,
            check_request_id: "check-rework".into(),
        },
    )?;
    let preview = publication::preview(&f.runtime, &review(&req))?;
    assert_eq!(preview.feedback.len(), 1);
    assert_eq!(preview.feedback[0].feedback, "Reduce movement speed");
    assert!(publication::publish(&f.runtime, &req)
        .unwrap_err()
        .to_string()
        .contains("FEEDBACK_UNRESOLVED"));
    assert!(!f.temp.path().join("hero.gd").exists());
    req.feedback.push(publication::FeedbackDecision {
        request_id: rework.request_id,
        resolution: publication::Resolution::Resolved,
        note: "Confirmed speed reduced to 1".into(),
        final_relocation: None,
    });
    let published = publication::publish(&f.runtime, &req)?;
    assert_eq!(published.state, State::Published);
    assert_eq!(published.request.feedback, req.feedback);
    assert_eq!(
        object_attempt_view::list_with_details(&f.runtime, &req.target.run_id)?.len(),
        3
    );
    Ok(())
}

#[test]
fn publication_detects_catalog_and_live_file_drift_before_preparing() -> Result<()> {
    for mode in ["catalog", "files", "blob"] {
        let f = fixture()?;
        let req = ready(&f)?;
        if mode == "catalog" {
            mutate(&f, "object", "hero", "/revision", json!(99))?;
        } else if mode == "files" {
            fs::write(
                f.temp.path().join("hero.gd"),
                "extends Node\nvar speed = 3\n",
            )?;
        } else {
            let preview = publication::preview(&f.runtime, &review(&req))?;
            fs::write(
                f.runtime
                    .files()
                    .blob(preview.paths[0].after.as_ref().unwrap())?,
                "changed blob",
            )?;
        }
        assert!(publication::publish(&f.runtime, &req).is_err());
        assert_eq!(f.count("object_publication")?, 0);
        assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
        assert_eq!(f.object("hero")?.versions.len(), 0);
    }
    Ok(())
}

#[test]
fn publication_uses_frozen_baseline_paths_after_an_author_edits_metadata() -> Result<()> {
    use crate::{object_registration, object_version_manifest, project_storage::ProjectStore};
    let f = fixture()?;
    let old = run_fixture::capture(&f, "hero", "prior", "prior accepted scene", vec![])?;
    run_fixture::accept(&f, "hero", &old)?;
    let mut metadata =
        crate::object_catalog_test_fixture::update_request(&f.object("hero")?, "author-tag-update");
    metadata.tags = vec!["Author-edited tag".into()];
    let object = object_registration::update(&f.runtime, &metadata)?.object;
    let frozen = object
        .versions
        .iter()
        .find(|v| v.version_id == old)
        .unwrap()
        .clone();
    let history = object_version_manifest::read_frozen_version(&object, &frozen)?;
    assert!(history.tags.is_empty());
    assert_eq!(object.tags, metadata.tags);
    let original = crate::files::file_hash(&f.temp.path().join("hero.tscn"))?;
    assert_eq!(original.as_ref(), Some(&history.files[0].sha256));

    // The user chooses a clean rebuild; current accepted content is still the
    // comparison and rollback source, not an input to this Empty baseline.
    let review_request = final_output_with(&f, |root| {
        fs::write(root.join("hero.tscn"), "replacement scene")?;
        Ok(())
    })?;
    let preview_target = publication::ReviewTarget {
        project_id: review_request.project_id.clone(),
        target: review_request.target.clone(),
        review_request_id: review_request.request_id.clone(),
    };
    let mut request = request(&f, &review_request)?;
    let preview = publication::preview(&f.runtime, &preview_target)?;
    assert_eq!(preview.accepted_version_id.as_deref(), Some(old.as_str()));
    assert!(preview.baseline_version_id.is_none() && preview.replacement_required);
    let change = preview
        .paths
        .iter()
        .find(|entry| entry.path == "hero.tscn")
        .unwrap();
    assert_eq!(change.before, original);
    assert!(publication::publish(&f.runtime, &request)
        .unwrap_err()
        .to_string()
        .contains("OBJECT_PUBLICATION_CONFIRMATION_REQUIRED"));
    assert_eq!(f.count("object_publication")?, 0);
    assert_eq!(
        fs::read_to_string(f.temp.path().join("hero.tscn"))?,
        "prior accepted scene"
    );

    request.confirm_replacement = true;
    let published = publication::publish(&f.runtime, &request)?;
    assert_eq!(published.state, State::Published);
    assert_eq!(
        fs::read_to_string(f.temp.path().join("hero.tscn"))?,
        "replacement scene"
    );
    let crate::object_catalog_test_fixture::Fixture { runtime, temp } = f;
    drop(runtime);
    let reopened = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
    assert_eq!(publication::publish(&reopened, &request)?, published);
    let store = reopened.store();
    let db = store.lock().unwrap();
    let current = crate::object_catalog::get(&db, "hero")?.unwrap();
    let prior = current
        .versions
        .iter()
        .find(|v| v.version_id == old)
        .unwrap();
    assert_eq!(*prior, frozen);
    assert_eq!(
        object_version_manifest::read_frozen_version(&current, prior)?,
        history
    );
    assert_eq!(
        current.versions.last().unwrap().manifest["tags"],
        json!(metadata.tags)
    );
    Ok(())
}
