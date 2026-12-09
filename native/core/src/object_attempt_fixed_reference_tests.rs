use crate::{
    object_attempt::{self, State},
    object_attempt_callback, object_attempt_checks as checks,
    object_attempt_view::Target,
    object_attempt_worker,
    object_catalog::ObjectReference,
    object_catalog_test_fixture::Fixture,
    object_run_recovery::{
        self as recovery,
        candidate::{self, publication},
        resume,
    },
    object_tasks,
};
use anyhow::Result;
use serde_json::{json, Value};
use std::{
    fs,
    path::Path,
    sync::{atomic::AtomicBool, Arc},
};
use tokio::sync::mpsc;

use super::super::{
    attempt_fixture::*, object_attempt_rpc_fixture as rpc,
    object_recovery_verification::request as verify_request, run_fixture,
};

fn reference_fixture() -> Result<(Fixture, String, String)> {
    let f = fixture()?;
    // Keep a single genuine final fine so the worker's real checkpoint reaches review.
    let task = task_record(&f, "fine-b")?;
    let plan = object_tasks::snapshot(&f.runtime, "project-1")?;
    object_tasks::cancel_planned(
        &f.runtime,
        &object_tasks::CancelPlannedRequest {
            project_id: "project-1".into(),
            request_id: "single-fine-fixture".into(),
            task_id: task.id,
            expected_task_revision: task.revision,
            expected_plan_revision: plan.plan_revision,
        },
    )?;
    let reference = run_fixture::capture(&f, "rival", "rival-old", "pinned reference", vec![])?;
    run_fixture::accept(&f, "rival", &reference)?;
    let own = run_fixture::capture(
        &f,
        "hero",
        "hero-own",
        "hero source scene",
        vec![ObjectReference {
            project_id: "project-1".into(),
            object_id: "rival".into(),
            version_id: Some(reference.clone()),
        }],
    )?;
    run_fixture::accept(&f, "hero", &own)?;
    mutate(
        &f,
        "object_task",
        "head",
        "/identity/baseline",
        json!({"basePolicy":"pinnedVersion","selectedVersionId":own}),
    )?;
    Ok((f, own, reference))
}

#[tokio::test]
async fn worker_can_avoid_reference_edit_without_weakening_candidate_or_publication_gate(
) -> Result<()> {
    for mode in ["preserve-references", "edit-reference", "rename-reference"] {
        let (f, own, reference) = reference_fixture()?;
        let lease = start(&f)?;
        let original = lease.record().input.clone();
        // A newer, real version enters the live catalog after this lease froze its input.
        let newer = run_fixture::capture(&f, "rival", "rival-new", "new current version", vec![])?;
        run_fixture::accept(&f, "rival", &newer)?;
        assert_ne!(reference, newer);

        let root = f.temp.path().join("reference-rpc");
        let output = root.clone();
        let (_controls, receiver) = mpsc::channel(16);
        object_attempt_worker::execute_lease(
            f.runtime.clone(),
            lease,
            Arc::new(move |attempt, runtime| {
                let cwd = runtime
                    .files()
                    .resolve_workspace(
                        &attempt.preparation.run.id,
                        Path::new(&attempt.preparation.workspace),
                    )
                    .map_err(|error| error.to_string())?;
                rpc::launch(&output, &cwd, mode).map_err(|error| error.to_string())
            }),
            Arc::new(AtomicBool::new(false)),
            receiver,
        )
        .await
        .map_err(anyhow::Error::msg)?;
        rpc::assert_closed(&root)?;
        let trace = rpc::transcript(&root)?;
        let mut turns = trace.iter().filter(|frame| frame["method"] == "turn/start");
        let initial: Value = serde_json::from_str(
            turns.next().unwrap()["params"]["input"][0]["text"]
                .as_str()
                .unwrap(),
        )?;
        assert!(turns.next().is_none());
        assert_eq!(
            initial["fixedReferences"],
            json!([{"path":"rival.tscn","inputState":"unchanged"}])
        );
        assert_eq!(initial["input"], serde_json::to_value(&original)?);
        assert_eq!(initial["baseline"]["resolvedVersionId"], own);
        let versions = initial["baseline"]["versions"].as_array().unwrap();
        assert!(versions
            .iter()
            .any(|v| v["objectId"] == "rival" && v["versionId"] == reference));
        assert!(!versions.iter().any(|v| v["versionId"] == newer));
        let callback = trace.iter().find(|frame| frame["id"] == 300).unwrap();
        let callback: Value = serde_json::from_str(
            callback["result"]["contentItems"][0]["text"]
                .as_str()
                .unwrap(),
        )?;
        assert_eq!(callback, initial);

        let attempt = attempts(&f, "head")?.remove(0);
        assert_eq!(attempt.state, State::AwaitingGate);
        let target = Target::from_record(&attempt);
        let check = checks::Request {
            project_id: "project-1".into(),
            request_id: "fixed-check".into(),
            target: target.clone(),
        };
        assert!(checks::run(&f.runtime, &check)?.passed);
        let report = candidate::prepare(
            &f.runtime,
            &candidate::Request {
                project_id: check.project_id.clone(),
                request_id: "fixed-review".into(),
                check_request_id: check.request_id,
                target: target.clone(),
            },
        )?;
        let review = publication::ReviewTarget {
            project_id: check.project_id,
            target,
            review_request_id: report.request.request_id.clone(),
        };
        let frozen = attempt.output.as_ref().unwrap();
        assert_ne!(frozen.get("hero.tscn"), original.get("hero.tscn"));
        if mode == "preserve-references" {
            assert_eq!(frozen.get("rival.tscn"), original.get("rival.tscn"));
            assert!(!report
                .blockers
                .iter()
                .any(|issue| issue.starts_with("FIXED_REFERENCE_CHANGED")));
            let preview = publication::preview(&f.runtime, &review)?;
            assert!(preview.files.iter().all(|file| file.path != "rival.tscn"));
        } else {
            assert!(report
                .blockers
                .iter()
                .any(|issue| issue == "FIXED_REFERENCE_CHANGED: rival.tscn"));
            assert!(publication::preview(&f.runtime, &review)
                .unwrap_err()
                .to_string()
                .contains("OBJECT_PUBLICATION_FIXED_REFERENCE_CHANGED: rival.tscn"));
            if mode == "rename-reference" {
                assert!(report
                    .files
                    .iter()
                    .any(|file| file.path == "RIVAL.tscn" && file.reference));
            }
        }
        assert_eq!(
            fs::read_to_string(f.temp.path().join("rival.tscn"))?,
            "new current version"
        );
        assert_eq!(f.count("object_publication")?, 0);
    }
    Ok(())
}

#[test]
fn retry_context_reports_inherited_missing_or_edited_reference_from_the_frozen_checkpoint(
) -> Result<()> {
    for state in ["changed", "missing"] {
        let (f, _, reference) = reference_fixture()?;
        let first = start(&f)?;
        let path = workspace(&f, first.record())?.join("rival.tscn");
        if state == "changed" {
            fs::write(&path, "old failed attempt left a foreign edit")?;
        } else {
            fs::remove_file(&path)?;
        }
        let stop = AtomicBool::new(false);
        object_attempt::finish(
            &f.runtime,
            first,
            State::Failed,
            Some("fixture".into()),
            &stop,
        )?;
        let checked = recovery::verify(&f.runtime, &verify_request(&f, "old-checkpoint")?, false)?;
        assert!(checked.result.unwrap().can_dispose());
        let target = recovery::get(&f.runtime, "project-1", "head")?
            .unwrap()
            .target;
        let (_, lease) = resume::execute(
            &f.runtime,
            &resume::Request {
                project_id: "project-1".into(),
                request_id: "retry-fixed".into(),
                target,
                verification_request_id: "old-checkpoint".into(),
                advance: None,
                rework: None,
            },
            &stop,
        )?;
        let lease = lease.expect("explicit retry receives the already-captured checkpoint");
        let info = object_attempt_callback::context(&f.runtime, &lease)?;
        assert_eq!(
            info["fixedReferences"],
            json!([{"path":"rival.tscn","inputState":state}])
        );
        assert!(info["baseline"]["versions"]
            .as_array()
            .unwrap()
            .iter()
            .any(|v| v["objectId"] == "rival" && v["versionId"] == reference));
        assert_eq!(info["input"], serde_json::to_value(&lease.record().input)?);
        assert_eq!(path.exists(), state == "changed");
        if state == "changed" {
            assert_eq!(
                fs::read_to_string(path)?,
                "old failed attempt left a foreign edit"
            );
        }
    }
    Ok(())
}

#[tokio::test]
async fn retry_skips_the_model_only_for_an_inherited_fixed_reference_conflict() -> Result<()> {
    for state in ["changed", "missing", "unchanged"] {
        let (f, _, _) = reference_fixture()?;
        let first = start(&f)?;
        let run_id = first.record().preparation.run.id.clone();
        let previous_id = first.record().id.clone();
        let path = workspace(&f, first.record())?;
        // All three retries inherit a real edit to their own asset.
        fs::write(path.join("hero.tscn"), "unfinished owned edit")?;
        match state {
            "changed" => fs::write(path.join("rival.tscn"), "foreign edit from earlier attempt")?,
            "missing" => fs::remove_file(path.join("rival.tscn"))?,
            _ => {}
        }
        let stop = Arc::new(AtomicBool::new(false));
        object_attempt::finish(
            &f.runtime,
            first,
            State::Failed,
            Some("fixture known-stopped writer".into()),
            &stop,
        )?;
        let previous = object_attempt::list(&f.runtime, &run_id)?.remove(0);
        let verify = verify_request(&f, "verify-inherited-reference")?;
        let verified = recovery::verify(&f.runtime, &verify, false)?;
        assert!(verified.result.as_ref().unwrap().can_dispose());
        let request = resume::Request {
            project_id: "project-1".into(),
            request_id: "retry-inherited-reference".into(),
            target: recovery::get(&f.runtime, "project-1", "head")?
                .unwrap()
                .target,
            verification_request_id: verify.request_id.clone(),
            advance: None,
            rework: None,
        };
        let (receipt, lease) = resume::execute(&f.runtime, &request, &stop)?;
        let lease = lease.unwrap();
        let retry_id = lease.record().id.clone();
        assert_eq!(
            Some(&lease.record().input),
            previous.output.as_ref(),
            "the retry consumes the exact captured checkpoint"
        );

        let root = f.temp.path().join("inherited-reference-rpc");
        let fixture_root = root.clone();
        let (_keep, controls) = mpsc::channel(16);
        object_attempt_worker::execute_lease(
            f.runtime.clone(),
            lease,
            Arc::new(move |_, _| {
                rpc::launch(&fixture_root, &path, "preserve-references")
                    .map_err(|error| error.to_string())
            }),
            stop.clone(),
            controls,
        )
        .await
        .map_err(anyhow::Error::msg)?;
        let history = object_attempt::list(&f.runtime, &run_id)?;
        assert_eq!(history.len(), 2);
        assert_eq!(
            history.iter().find(|attempt| attempt.id == previous_id),
            Some(&previous)
        );
        let retry = history
            .iter()
            .find(|attempt| attempt.id == retry_id)
            .unwrap();
        if state == "unchanged" {
            assert_eq!(retry.state, State::AwaitingGate, "{:?}", retry.error);
            assert_ne!(retry.output.as_ref().unwrap(), &retry.input);
            assert_eq!(
                retry.output.as_ref().unwrap()["rival.tscn"],
                retry.input["rival.tscn"]
            );
            rpc::assert_closed(&root)?;
            assert_eq!(
                rpc::transcript(&root)?
                    .iter()
                    .filter(|event| event["method"] == "turn/start")
                    .count(),
                1
            );
        } else {
            assert_eq!(retry.state, State::Failed);
            assert!(retry.thread_id.is_none() && retry.turn_id.is_none());
            assert_eq!(retry.output.as_ref(), Some(&retry.input));
            let error = retry.error.as_deref().unwrap();
            assert!(error.contains(&format!(
                "OBJECT_ATTEMPT_FIXED_REFERENCE_INPUT_CONFLICT: rival.tscn ({state})"
            )));
            assert!(error.contains("No model turn was started"));
            assert!(!root.join("lease").exists());
            assert!(!root.join("rpc.jsonl").exists());
            assert!(
                recovery::verify(&f.runtime, &verify_request(&f, "verify-refusal")?, false)?
                    .result
                    .unwrap()
                    .can_dispose()
            );
        }
        assert_eq!(recovery::verify(&f.runtime, &verify, false)?, verified);
        let (replayed, extra_lease) = resume::execute(&f.runtime, &request, &stop)?;
        assert_eq!(replayed, receipt);
        assert!(extra_lease.is_none());
        assert_eq!(
            fs::read_to_string(f.temp.path().join("hero.tscn"))?,
            "hero source scene"
        );
        assert_eq!(
            fs::read_to_string(f.temp.path().join("rival.tscn"))?,
            "pinned reference"
        );
        assert_eq!(f.count("object_publication")?, 0);
    }
    Ok(())
}
