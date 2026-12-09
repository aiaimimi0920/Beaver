//! Read-only projection of frozen object evidence into the validation protocol.
use crate::{
    object_attempt_checks::{self as checks, Report},
    object_attempt_view::{self as views, Target},
    object_run_recovery::candidate,
    object_task_types::valid_id,
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Request {
    pub project_id: String,
    pub attempt_id: String,
    pub request_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum SourceKind {
    ObjectAttempt,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct CandidateReview {
    pub request_id: String,
    pub source_digest: String,
    pub output_digest: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Source {
    pub kind: SourceKind,
    pub project_id: String,
    pub target: Target,
    pub stage_id: String,
    pub candidate_reviews: Vec<CandidateReview>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Evidence {
    pub source: Source,
    pub report: Report,
}

pub fn get(runtime: &ProjectRuntime, request: &Request) -> Result<Evidence> {
    ensure!(
        request.project_id == runtime.project_id(),
        "PROJECT_RUNTIME_MISMATCH"
    );
    ensure!(
        valid_id(&request.request_id) && valid_id(&request.attempt_id),
        "INVALID_OBJECT_CHECK_REQUEST"
    );
    let handle = runtime.store();
    let store = handle
        .lock()
        .map_err(|_| anyhow::anyhow!("validation object store lock poisoned"))?;
    let attempt = views::read(&store.connection, &request.project_id, &request.attempt_id)?;
    let report = checks::checked_for_review(&store.connection, &attempt, &request.request_id)?
        .context("OBJECT_CHECK_REPORT_NOT_FOUND")?;
    let stage_id = attempt
        .fine
        .stage_id
        .context("OBJECT_ATTEMPT_STAGE_REQUIRED")?;
    let mut reviews = Vec::new();
    candidate::visit_for_review(
        &store.connection,
        &request.project_id,
        &request.attempt_id,
        |review| {
            if review.request.check_request_id == request.request_id {
                ensure!(
                    review.request.target == report.request.target
                        && review.output_digest == report.output_digest,
                    "OBJECT_CANDIDATE_REPORT_MISMATCH"
                );
                reviews.push((
                    review.time,
                    CandidateReview {
                        request_id: review.request.request_id,
                        source_digest: review.source_digest,
                        output_digest: review.output_digest,
                    },
                ));
            }
            Ok(())
        },
    )?;
    drop(store);
    reviews.sort_by(|(time_a, a), (time_b, b)| {
        time_a
            .cmp(time_b)
            .then_with(|| a.request_id.cmp(&b.request_id))
    });
    Ok(Evidence {
        source: Source {
            kind: SourceKind::ObjectAttempt,
            project_id: request.project_id.clone(),
            target: report.request.target.clone(),
            stage_id,
            candidate_reviews: reviews.into_iter().map(|(_, review)| review).collect(),
        },
        report,
    })
}
