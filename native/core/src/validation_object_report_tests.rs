use super::{attempt_fixture::*, object_candidate_review::final_output};
use crate::{
    object_attempt_checks as checks,
    object_catalog_test_fixture::Fixture,
    object_run_recovery::candidate,
    object_tasks,
    project_storage::ProjectStore,
    validation::object_report::{self, Request},
};
use anyhow::Result;
use serde_json::{json, Value};

const CHECK_KIND: &str = "object_attempt_check_report";
const CANDIDATE_KIND: &str = "object_candidate_review";

#[test]
fn exact_validation_source_tracks_only_explicit_candidate_references_after_reopen() -> Result<()> {
    let f = fixture()?;
    let candidate_request = final_output(&f)?;
    let request = Request {
        project_id: "project-1".into(),
        attempt_id: candidate_request.target.attempt_id.clone(),
        request_id: candidate_request.check_request_id.clone(),
    };
    let original = object_report::get(&f.runtime, &request)?;
    assert!(original.source.candidate_reviews.is_empty());
    assert_eq!(original.source.target, candidate_request.target);
    let stage = attempts(&f, "head")?
        .into_iter()
        .find(|attempt| attempt.id == request.attempt_id)
        .unwrap()
        .fine
        .stage_id
        .unwrap();
    assert_eq!(original.source.stage_id, stage);
    let reviewed = candidate::prepare(&f.runtime, &candidate_request)?;
    let earlier = candidate::prepare(
        &f.runtime,
        &candidate::Request {
            request_id: "a-reference".into(),
            ..candidate_request.clone()
        },
    )?;
    let before_tie = candidate::prepare(
        &f.runtime,
        &candidate::Request {
            request_id: "z-before-tie".into(),
            ..candidate_request.clone()
        },
    )?;
    {
        let handle = f.runtime.store();
        let store = handle.lock().unwrap();
        // A real tie proves both the time ordering and its original lexical fallback.
        for id in [&reviewed.request.request_id, &earlier.request.request_id] {
            let mut saved: Value = store.get(CANDIDATE_KIND, id)?.unwrap();
            saved["report"]["time"] = json!("2026-12-09T18:00:00Z");
            store.put(CANDIDATE_KIND, id, &saved)?;
        }
        let id = &before_tie.request.request_id;
        let mut saved: Value = store.get(CANDIDATE_KIND, id)?.unwrap();
        saved["report"]["time"] = json!("2026-12-09T17:59:59Z");
        store.put(CANDIDATE_KIND, id, &saved)?;
    }
    checks::run(
        &f.runtime,
        &checks::Request {
            project_id: request.project_id.clone(),
            request_id: "newer-check".into(),
            target: candidate_request.target.clone(),
        },
    )?;
    candidate::prepare(
        &f.runtime,
        &candidate::Request {
            request_id: "other-review".into(),
            check_request_id: "newer-check".into(),
            ..candidate_request
        },
    )?;
    let Fixture { runtime, temp } = f;
    drop(runtime);
    let runtime = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
    let before = serde_json::to_value(object_tasks::snapshot(&runtime, "project-1")?)?;
    let queue = serde_json::to_value(object_tasks::queue(&runtime, "project-1")?)?;
    let evidence = object_report::get(&runtime, &request)?;
    assert_eq!(evidence.report, original.report);
    assert_eq!(evidence.source.stage_id, stage);
    assert_eq!(evidence.source.candidate_reviews.len(), 3);
    for (reference, original) in evidence
        .source
        .candidate_reviews
        .iter()
        .zip([before_tie, earlier, reviewed])
    {
        assert_eq!(reference.request_id, original.request.request_id);
        assert_eq!(reference.source_digest, original.source_digest);
        assert_eq!(reference.output_digest, original.output_digest);
    }
    assert_eq!(
        serde_json::to_value(object_tasks::snapshot(&runtime, "project-1")?)?,
        before
    );
    assert_eq!(
        serde_json::to_value(object_tasks::queue(&runtime, "project-1")?)?,
        queue
    );
    assert_eq!(
        checks::list(&runtime, "project-1", &request.attempt_id)?.len(),
        2
    );
    for invalid in [
        Request {
            project_id: "other".into(),
            ..request.clone()
        },
        Request {
            request_id: "missing".into(),
            ..request.clone()
        },
        Request {
            attempt_id: "missing".into(),
            ..request.clone()
        },
    ] {
        assert!(object_report::get(&runtime, &invalid).is_err());
    }
    Ok(())
}

fn revision_requests(f: &Fixture, current: &candidate::Request) -> Result<(Request, Request)> {
    let handle = f.runtime.store();
    let store = handle.lock().unwrap();
    let previous: checks::Report = store.get(CHECK_KIND, "check-a")?.unwrap();
    assert_ne!(
        current.target.attempt_id,
        previous.request.target.attempt_id
    );
    Ok((
        Request {
            project_id: current.project_id.clone(),
            attempt_id: current.target.attempt_id.clone(),
            request_id: current.check_request_id.clone(),
        },
        Request {
            project_id: previous.request.project_id,
            attempt_id: previous.request.target.attempt_id,
            request_id: previous.request.request_id,
        },
    ))
}

#[test]
fn exact_review_skips_explicitly_unrelated_details_but_old_reports_and_audits_do_not() -> Result<()>
{
    let f = fixture()?;
    let candidate_request = final_output(&f)?;
    candidate::prepare(&f.runtime, &candidate_request)?;
    let (current, previous) = revision_requests(&f, &candidate_request)?;
    let original = object_report::get(&f.runtime, &current)?;
    let previous_report = object_report::get(&f.runtime, &previous)?;
    let handle = f.runtime.store();
    let old_check: Value = {
        let store = handle.lock().unwrap();
        let old_check: Value = store.get(CHECK_KIND, &previous.request_id)?.unwrap();
        let mut damaged = old_check.clone();
        damaged.as_object_mut().unwrap().remove("rules");
        store.put(CHECK_KIND, &previous.request_id, &damaged)?;
        old_check
    };
    assert_eq!(object_report::get(&f.runtime, &current)?, original);
    assert!(object_report::get(&f.runtime, &previous).is_err());
    assert!(checks::list(&f.runtime, &current.project_id, &current.attempt_id).is_err());

    {
        let store = handle.lock().unwrap();
        store.put(CHECK_KIND, &previous.request_id, &old_check)?;
        let mut damaged: Value = store
            .get(CANDIDATE_KIND, &candidate_request.request_id)?
            .unwrap();
        damaged["report"]["request"]["requestId"] = json!("old-damaged-review");
        damaged["report"]["request"]["checkRequestId"] = json!(previous.request_id);
        damaged["report"]["request"]["target"] = json!(previous_report.source.target);
        damaged["source"]["records"]["attempt"] = store
            .get::<Value>(crate::object_attempt::KIND, &previous.attempt_id)?
            .unwrap();
        damaged["report"].as_object_mut().unwrap().remove("files");
        store.put(CANDIDATE_KIND, "old-damaged-review", &damaged)?;
    }
    assert_eq!(object_report::get(&f.runtime, &current)?, original);
    assert!(object_report::get(&f.runtime, &previous).is_err());
    assert!(candidate::list(&f.runtime, &current.project_id, &current.attempt_id).is_err());
    Ok(())
}

#[test]
fn contradictory_review_locators_cannot_hide_links_from_either_attempt() -> Result<()> {
    let f = fixture()?;
    let candidate_request = final_output(&f)?;
    candidate::prepare(&f.runtime, &candidate_request)?;
    let (current, previous) = revision_requests(&f, &candidate_request)?;
    let previous_report = object_report::get(&f.runtime, &previous)?;
    let handle = f.runtime.store();
    let (saved, old_attempt): (Value, Value) = {
        let store = handle.lock().unwrap();
        (
            store
                .get(CANDIDATE_KIND, &candidate_request.request_id)?
                .unwrap(),
            store
                .get(crate::object_attempt::KIND, &previous.attempt_id)?
                .unwrap(),
        )
    };
    for change_frozen_source in [false, true] {
        let mut contradictory = saved.clone();
        if change_frozen_source {
            contradictory["source"]["records"]["attempt"] = old_attempt.clone();
        } else {
            contradictory["report"]["request"]["target"] = json!(previous_report.source.target);
        }
        handle.lock().unwrap().put(
            CANDIDATE_KIND,
            &candidate_request.request_id,
            &contradictory,
        )?;
        for request in [&current, &previous] {
            assert_eq!(
                object_report::get(&f.runtime, request)
                    .unwrap_err()
                    .to_string(),
                "OBJECT_CANDIDATE_REPORT_MISMATCH"
            );
        }
    }
    Ok(())
}

#[test]
fn malformed_or_misbound_locators_are_not_silently_filtered() -> Result<()> {
    let f = fixture()?;
    let candidate_request = final_output(&f)?;
    let (current, previous) = revision_requests(&f, &candidate_request)?;
    let handle = f.runtime.store();
    {
        let store = handle.lock().unwrap();
        store.connection.execute(
            "INSERT INTO entities(kind,id,value) VALUES (?,?,?)",
            [CANDIDATE_KIND, "invalid-locator", "{"],
        )?;
    }
    assert!(object_report::get(&f.runtime, &current).is_err());
    {
        let store = handle.lock().unwrap();
        store.remove(CANDIDATE_KIND, "invalid-locator")?;
        let mut check: Value = store.get(CHECK_KIND, &previous.request_id)?.unwrap();
        check["request"]["requestId"] = json!("misbound-id");
        check.as_object_mut().unwrap().remove("rules");
        store.put(CHECK_KIND, &previous.request_id, &check)?;
    }
    assert!(object_report::get(&f.runtime, &current).is_err());
    Ok(())
}
