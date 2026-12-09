//! Validate frozen journal data without re-entering the live writer query path.
use super::{commit, prepare, State, Stored};
use crate::{object_task_storage as store, object_version_manifest as manifest};
use anyhow::{ensure, Context, Result};
use rusqlite::Connection;

pub(super) fn validate(db: &Connection, saved: &Stored) -> Result<()> {
    validate_review(db, saved)?;
    validate_preview_and_state(db, saved)
}

fn validate_review(db: &Connection, saved: &Stored) -> Result<()> {
    let op = &saved.operation;
    let source = &saved.source;
    let review: super::super::Stored =
        store::read(db, super::super::KIND, &op.request.review_request_id)?
            .context("OBJECT_CANDIDATE_REVIEW_REQUIRED")?;
    ensure!(
        op.schema_version == 1
            && review.source == *source
            && review.report == saved.review
            && super::super::checked(review)? == saved.review,
        "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
    );
    Ok(())
}

fn validate_preview_and_state(db: &Connection, saved: &Stored) -> Result<()> {
    let op = &saved.operation;
    let source = &saved.source;
    let object = &source.records.object;
    ensure!(
        prepare::build(source, &saved.review, op.preview.feedback.clone())? == op.preview,
        "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
    );
    prepare::approve(&op.request, &op.preview)?;
    let version = crate::object_catalog::ObjectVersion {
        version_id: op.version_id.clone(),
        manifest: serde_json::to_value(&saved.manifest)?,
    };
    ensure!(
        manifest::read(object, &version)? == saved.manifest
            && saved.manifest.name == object.name
            && saved.manifest.components == object.components
            && saved.manifest.references == object.references
            && saved.manifest.files.len() == op.preview.files.len()
            && !object
                .versions
                .iter()
                .any(|v| v.version_id == op.version_id),
        "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
    );
    let mut total = 0_u64;
    for (file, own) in saved.manifest.files.iter().zip(&op.preview.files) {
        total = total
            .checked_add(file.bytes)
            .context("OBJECT_PUBLICATION_INVALID_BLOB")?;
        ensure!(
            file.path == own.path
                && file.role == own.role
                && op
                    .preview
                    .paths
                    .iter()
                    .any(|change| change.path == file.path
                        && change.after.as_ref() == Some(&file.sha256))
                && total <= 512 * 1024 * 1024,
            "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
        );
    }
    let changes: Vec<_> = op
        .preview
        .paths
        .iter()
        .filter(|c| c.before != c.after)
        .map(|c| c.path.clone())
        .collect();
    ensure!(
        changes.starts_with(&saved.writes),
        "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
    );
    match (&op.state, &op.result) {
        (State::Published, Some(result)) => {
            let object = commit::object(saved)?;
            let (_, medium, run, _) = commit::records(saved)?;
            ensure!(
                saved.writes == changes
                    && op.error.is_none()
                    && result.version_id == op.version_id
                    && result.object_revision == object.revision
                    && result.task_revision == medium.revision
                    && result.run_revision == run.revision
                    && result.plan_revision > 0
                    && result.plan_revision <= crate::object_command_receipt::MAX_REVISION,
                "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
            );
            ensure!(
                store::read::<(String, crate::object_catalog::ObjectVersion)>(
                    db,
                    "object_version",
                    &op.version_id
                )? == Some((object.id.clone(), version)),
                "OBJECT_PUBLICATION_VERSION_MISMATCH"
            );
            crate::object_command_receipt::verify_acceptance(
                db,
                &commit::acceptance(saved),
                &object,
            )?;
        }
        (State::Applying | State::Aborting | State::Aborted, None) => {}
        _ => anyhow::bail!("OBJECT_PUBLICATION_RECEIPT_MISMATCH"),
    }
    Ok(())
}

pub(super) fn validate_progress(db: &Connection, previous: &Stored, saved: &Stored) -> Result<()> {
    validate(db, previous)?;
    ensure!(
        previous.operation.pending()
            && previous.source == saved.source
            && previous.review == saved.review
            && previous.manifest == saved.manifest
            && previous.operation.request == saved.operation.request
            && previous.operation.preview == saved.operation.preview
            && saved.writes.starts_with(&previous.writes),
        "OBJECT_PUBLICATION_RECEIPT_MISMATCH"
    );
    ensure!(
        previous.operation.state != State::Aborting
            || matches!(saved.operation.state, State::Aborting | State::Aborted),
        "OBJECT_PUBLICATION_ABORT_PENDING"
    );

    // No statement writes between validation of the previous receipt and this
    // point. The same review key and fields in the same transaction only need
    // one durable review read. No proof is retained across save calls.
    if db.is_autocommit() || previous.operation.schema_version != saved.operation.schema_version {
        validate_review(db, saved)?;
    }
    // Equality does not establish encoded preview identity (e.g. signed zero).
    // Still check the incoming preview, digest, approval, manifest and state.
    validate_preview_and_state(db, saved)
}
