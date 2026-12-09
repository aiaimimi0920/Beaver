//! A scoped selector menu, never an attestation or attachment payload.
use super::{storage, transact, ProjectRuntime, Reference, State};
use anyhow::{ensure, Context, Result};
use rusqlite::params;
use serde::Serialize;
use std::collections::BTreeSet;

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Choices {
    pub schema_version: u32,
    pub status: &'static str,
    pub project_id: String,
    pub publication_request_id: String,
    pub object_id: String,
    pub version_id: String,
    pub choices: Vec<Choice>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Choice {
    #[serde(flatten)]
    pub reference: Reference,
    pub saved_at: String,
    pub path: String,
    pub region_count: i64,
}

pub fn list_choices(runtime: &ProjectRuntime, project: &str, publication: &str) -> Result<Choices> {
    super::super::validate(runtime, project, publication)?;
    transact(runtime, |db| {
        let saved =
            storage::read(db, project, publication)?.context("OBJECT_PUBLICATION_NOT_FOUND")?;
        ensure!(
            saved.operation.state == State::Published,
            "OBJECT_PUBLICATION_NOT_PUBLISHED"
        );
        let object = &saved.operation.request.target.object_id;
        let version = &saved.operation.version_id;
        // Restrict the lightweight report to scoped archived snapshots. The
        // original exact lookup must still validate the complete record and PNG.
        let mut query = db.prepare(
            "SELECT archive.id, json_extract(frame.value,'$.id'),
                    json_extract(frame.value,'$.savedAt'),
                    json_extract(frame.value,'$.source.target.path'),
                    json_array_length(frame.value,'$.selection.regions')
             FROM entities AS archive
             JOIN entities AS run ON run.kind='validationRun' AND run.id=archive.id
             CROSS JOIN json_each(archive.value) AS frame
             WHERE archive.kind='objectPreviewFrames'
               AND json_extract(frame.value,'$.projectId') = ?1
               AND json_extract(frame.value,'$.source.target.projectId') = ?1
               AND json_extract(frame.value,'$.source.target.objectId') = ?2
               AND json_extract(frame.value,'$.source.target.versionId') = ?3
               AND json_type(frame.value,'$.source.target.attemptId') IS NULL
               AND json_extract(frame.value,'$.runId') = archive.id
               AND json_extract(frame.value,'$.source.runId') = archive.id
               AND json_extract(run.value,'$.id') = archive.id
               AND json_extract(run.value,'$.projectId') = ?1
               AND json_extract(run.value,'$.kind') = 'objectPreview'
               AND json_extract(run.value,'$.status') = 'completed'
               AND json_extract(run.value,'$.snapshotId') = json_extract(frame.value,'$.snapshotId')
               AND json_type(frame.value,'$.selection.regions') = 'array'
               AND json_array_length(frame.value,'$.selection.regions') BETWEEN 1 AND 8
               AND EXISTS (
                   SELECT 1 FROM json_each(run.value,'$.snapshot') member
                   WHERE member.key = json_extract(frame.value,'$.source.target.path')
                     AND member.type = 'text'
                     AND member.value = json_extract(frame.value,'$.source.target.sha256')
               )
             ORDER BY json_extract(frame.value,'$.savedAt') DESC,
                      json_extract(frame.value,'$.id') DESC LIMIT 8",
        )?;
        let mut unique = BTreeSet::new();
        let mut choices = Vec::new();
        let mut rows = query.query(params![project, object, version])?;
        while let Some(row) = rows.next()? {
            let item = Choice {
                reference: Reference {
                    run_id: row.get(0)?,
                    frame_id: row.get(1)?,
                },
                saved_at: row.get(2)?,
                path: row.get(3)?,
                region_count: row.get(4)?,
            };
            ensure!(
                crate::object_task_types::valid_id(&item.reference.run_id)
                    && crate::object_task_types::valid_id(&item.reference.frame_id)
                    && crate::object_version_manifest::valid_asset_path(&item.path)
                    && !item.saved_at.is_empty()
                    && item.saved_at.len() <= 128,
                "INVALID_PREVIEW_FRAME_CHOICE"
            );
            if unique.insert((
                item.reference.run_id.clone(),
                item.reference.frame_id.clone(),
            )) {
                choices.push(item);
            }
        }
        Ok(Choices {
            schema_version: 1,
            status: "unverifiedChoices",
            project_id: project.into(),
            publication_request_id: publication.into(),
            object_id: object.clone(),
            version_id: version.clone(),
            choices,
        })
    })
}
