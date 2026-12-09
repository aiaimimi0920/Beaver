//! Rework attachment authority follows validated resume receipts, including plain retries.
use super::super::super::candidate::publication::deferred::frames;
use crate::{object_attempt::Attempt, object_attempt_file, project_runtime::ProjectRuntime};
use anyhow::{ensure, Context, Result};
use serde::Serialize;
use serde_json::Value;
use std::collections::BTreeSet;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Binding {
    rework_request_id: String,
    source_attempt_id: String,
    #[serde(flatten)]
    source: ImageSource,
}

#[derive(Serialize)]
#[serde(untagged)]
enum ImageSource {
    Archive {
        #[serde(rename = "previewFrame")]
        preview_frame: Value,
        #[serde(skip_serializing_if = "Option::is_none")]
        relocation: Option<super::relocation::Resolved>,
        #[serde(skip)]
        data_url: String,
    },
    Checkpoint {
        image: super::image::Feedback,
        #[serde(skip)]
        file: object_attempt_file::Request,
    },
}

impl Binding {
    pub(crate) fn take_historical_data_url(&mut self) -> Option<String> {
        match &mut self.source {
            ImageSource::Archive { relocation, .. } => relocation
                .as_mut()
                .map(|proof| std::mem::take(&mut proof.data_url)),
            ImageSource::Checkpoint { .. } => None,
        }
    }

    pub(crate) fn take_data_url(&mut self) -> Option<String> {
        match &mut self.source {
            ImageSource::Archive { data_url, .. } => Some(std::mem::take(data_url)),
            ImageSource::Checkpoint { .. } => None,
        }
    }

    pub(crate) fn checkpoint(
        &self,
    ) -> Option<(&object_attempt_file::Request, &super::image::Feedback)> {
        match &self.source {
            ImageSource::Archive { .. } => None,
            ImageSource::Checkpoint { file, image } => Some((file, image)),
        }
    }
}

pub(crate) fn resolve(runtime: &ProjectRuntime, attempt: &Attempt) -> Result<Option<Binding>> {
    let project = &attempt.preparation.project_id;
    ensure!(project == runtime.project_id(), "PROJECT_RUNTIME_MISMATCH");
    super::super::super::transact(runtime, |db| {
        let mut current = attempt.clone();
        let mut visited = BTreeSet::new();
        loop {
            ensure!(
                visited.insert(current.id.clone()),
                "OBJECT_RECOVERY_HISTORY_MISMATCH"
            );
            let mut statement = db.prepare(
                "SELECT json_extract(value,'$.operation.request.requestId') FROM entities
                 WHERE kind='object_recovery_resume'
                 AND json_extract(value,'$.operation.request.projectId')=?
                 AND json_extract(value,'$.started.id')=?",
            )?;
            let ids = statement
                .query_map(rusqlite::params![project, current.id], |row| {
                    row.get::<_, String>(0)
                })?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            ensure!(ids.len() <= 1, "OBJECT_RECOVERY_HISTORY_MISMATCH");
            let Some(id) = ids.first() else {
                return Ok(None);
            };
            let saved = super::super::storage::read(db, project, id)?
                .context("OBJECT_RECOVERY_RESUME_RECEIPT_MISSING")?;
            let started = saved
                .started
                .as_ref()
                .context("OBJECT_RECOVERY_HISTORY_MISSING")?;
            ensure!(
                started.id == current.id
                    && started.preparation == current.preparation
                    && started.fine == current.fine
                    && started.input == current.input,
                "OBJECT_FEEDBACK_IMAGE_SCOPE_MISMATCH"
            );
            let source = saved
                .verification
                .records
                .attempt
                .context("OBJECT_ATTEMPT_NOT_FOUND")?;
            if let Some(approval) = saved.operation.request.rework {
                if let Some(image) = approval.image {
                    // The current retry input may have replaced this file. Only the
                    // exact reviewed output in the validated receipt can supply it.
                    image.require_source(&source)?;
                    let file = image.file_request(runtime, &source);
                    return Ok(Some(Binding {
                        rework_request_id: id.clone(),
                        source_attempt_id: source.id,
                        source: ImageSource::Checkpoint { image, file },
                    }));
                }
                let Some(reference) = approval.preview_frame else {
                    return Ok(None);
                };
                // The receipt above and this attachment each validate separately.
                // Within this check, the mapping and payload share one target read.
                let (mut frame, relocation) = match approval.relocation.as_ref() {
                    Some(confirmation) => {
                        let (frame, relocation) = super::relocation::resolve_rework_pair(
                            db,
                            &source,
                            &reference,
                            confirmation,
                        )?;
                        (frame, Some(relocation))
                    }
                    None => (frames::resolve(db, &source, &reference)?, None),
                };
                let data_url = frame["frame"]
                    .as_object_mut()
                    .context("PREVIEW_FRAME_PNG_REQUIRED")?
                    .remove("dataUrl")
                    .and_then(|v| v.as_str().map(str::to_owned))
                    .context("PREVIEW_FRAME_PNG_REQUIRED")?;
                return Ok(Some(Binding {
                    rework_request_id: id.clone(),
                    source_attempt_id: source.id,
                    source: ImageSource::Archive {
                        preview_frame: frame,
                        data_url,
                        relocation,
                    },
                }));
            }
            if saved.operation.request.advance.is_some() {
                return Ok(None);
            }
            current = source;
        }
    })
}
