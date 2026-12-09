//! Model image transport shared by publication follow-ups and candidate rework.
use crate::object_run_recovery::{candidate::publication::followup::image, resume::rework::frame};
use crate::{object_attempt::Attempt, object_attempt_file, project_runtime::ProjectRuntime};
use anyhow::Result;
use serde::Serialize;

#[derive(Serialize)]
#[serde(untagged)]
pub(crate) enum Binding {
    Rework(frame::Binding),
    Publication(image::Binding),
}

impl Binding {
    pub fn take_historical_data_url(&mut self) -> Option<String> {
        match self {
            Self::Rework(value) => value.take_historical_data_url(),
            Self::Publication(value) => value
                .relocation
                .as_mut()
                .map(|proof| std::mem::take(&mut proof.data_url)),
        }
    }
    pub fn file(&self) -> Option<&object_attempt_file::Request> {
        match self {
            Self::Rework(value) => value.checkpoint().map(|(file, _)| file),
            Self::Publication(value) => value.file.as_ref(),
        }
    }
    pub fn required_png_size(&self) -> Option<(u32, u32)> {
        match self {
            Self::Rework(value) => value
                .checkpoint()
                .map(|(_, image)| (image.width, image.height)),
            Self::Publication(_) => None,
        }
    }
    // These owned image payloads are excluded from serialized binding metadata.
    pub fn take_data_url(&mut self) -> Option<String> {
        match self {
            Self::Rework(value) => value.take_data_url(),
            Self::Publication(value) => value.data_url.take(),
        }
    }
}

pub(crate) fn resolve(runtime: &ProjectRuntime, attempt: &Attempt) -> Result<Option<Binding>> {
    if let Some(binding) = frame::resolve(runtime, attempt)? {
        return Ok(Some(Binding::Rework(binding)));
    }
    Ok(image::resolve(runtime, attempt)?.map(Binding::Publication))
}
