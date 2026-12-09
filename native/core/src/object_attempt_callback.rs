//! Read-only model tools scoped by the host's live attempt lease.
#[path = "object_attempt_feedback.rs"]
mod feedback_image;
#[path = "object_attempt_context_wire.rs"]
mod wire;
use crate::{
    object_attempt::{self, Attempt, Lease},
    object_attempt_file, object_run_baseline,
    project_runtime::ProjectRuntime,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

pub(crate) const TOOL: &str = "beaver_object_attempt";

#[path = "object_attempt_image.rs"]
mod image;

#[derive(Deserialize)]
#[serde(tag = "operation", rename_all = "camelCase", deny_unknown_fields)]
enum Request {
    Capabilities {},
    Context {},
    FeedbackImage {},
    InputFile { path: String, sha256: String },
}

pub(crate) fn definition() -> Value {
    json!({"type":"function","name":TOOL,
    "description":"Inspect capabilities, frozen task context, or a frozen input file for this attempt only. Read-only; never accepts, publishes, starts tools or advances stages. Use path and sha256 from context.input for inputFile. If context.feedbackImage is present, call feedbackImage without file arguments to inspect the approved PNG bound to this task. Valid PNG files return an actual image plus source metadata; inspect that image when applying image-region feedback.",
    "inputSchema":{"type":"object","additionalProperties":false,"required":["operation"],
        "properties":{
            "operation":{"type":"string","enum":["capabilities","context","inputFile","feedbackImage"]},
            "path":{"type":"string","maxLength":4096},
            "sha256":{"type":"string","minLength":64,"maxLength":64}
        }}})
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
enum ReferenceInput {
    Unchanged,
    Changed,
    Missing,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct FixedReference<'a> {
    path: &'a str,
    input_state: ReferenceInput,
}

fn reference_input(record: &Attempt, path: &str, sha256: &str) -> ReferenceInput {
    match record.input.get(path) {
        None => ReferenceInput::Missing,
        Some(hash) if hash == sha256 => ReferenceInput::Unchanged,
        Some(_) => ReferenceInput::Changed,
    }
}

fn fixed_references(record: &Attempt) -> Result<Vec<FixedReference<'_>>> {
    let baseline = record
        .preparation
        .baseline
        .as_ref()
        .context("OBJECT_RUN_BASELINE_MISSING")?;
    let files = baseline
        .reference_versions(&record.preparation.run.object_id)
        .flat_map(|version| &version.files);
    let mut references = Vec::new();
    for file in files {
        references.push(FixedReference {
            path: &file.path,
            input_state: reference_input(record, &file.path, &file.sha256),
        });
    }
    if !references.is_empty() {
        // Reuse baseline closure checks, including path aliases with the editable
        // version. Never expose a conflicting fixed/editable classification.
        object_run_baseline::snapshot(&baseline.versions)?;
    }
    Ok(references)
}

pub(crate) fn inherited_reference_conflict(record: &Attempt) -> Option<String> {
    let baseline = record.preparation.baseline.as_ref()?;
    let (path, state) = baseline
        .reference_versions(&record.preparation.run.object_id)
        .flat_map(|version| &version.files)
        .find_map(
            |file| match reference_input(record, &file.path, &file.sha256) {
                ReferenceInput::Missing => Some((&file.path, "missing")),
                ReferenceInput::Changed => Some((&file.path, "changed")),
                ReferenceInput::Unchanged => None,
            },
        )?;
    // Apply the same closure check as the model context. Leave an uncertain
    // baseline's existing diagnostic intact rather than assigning this error.
    object_run_baseline::snapshot(&baseline.versions).ok()?;
    Some(format!(
        "OBJECT_ATTEMPT_FIXED_REFERENCE_INPUT_CONFLICT: {path} ({state}) in the retained checkpoint. No model turn was started. Keep this checkpoint and start a new run from the correct accepted reference."
    ))
}

pub(crate) fn context(runtime: &ProjectRuntime, lease: &Lease) -> Result<Value> {
    let record = lease.record();
    let references = fixed_references(record)?;
    let mut value = json!({"projectId":record.preparation.project_id,"objectId":record.preparation.run.object_id,
        "runId":record.preparation.run.id,"attemptId":record.id,"fine":record.fine,
        "medium":record.preparation.medium,"baseline":record.preparation.baseline,"input":record.input,
        "feedbackImage":feedback_image::resolve(runtime, record)?});
    if !references.is_empty() {
        value["fixedReferences"] = serde_json::to_value(references)?;
    }
    wire::compact(record, &mut value)?;
    Ok(value)
}

#[cfg(test)]
pub(crate) fn compact_followup_for_test(record: &Attempt, context: &mut Value) -> Result<()> {
    wire::compact(record, context)
}

pub(crate) fn call(runtime: &ProjectRuntime, lease: &Lease, params: &Value) -> Result<Value> {
    let record = lease.record();
    ensure!(params["tool"] == TOOL, "OBJECT_ATTEMPT_TOOL_UNAVAILABLE");
    ensure!(
        record.thread_id.is_some()
            && record.turn_id.is_some()
            && params["threadId"].as_str() == record.thread_id.as_deref()
            && params["turnId"].as_str() == record.turn_id.as_deref(),
        "OBJECT_ATTEMPT_RPC_IDENTITY_MISMATCH"
    );
    object_attempt::validate_callback(runtime, lease)?;
    let arguments = params
        .get("arguments")
        .context("OBJECT_ATTEMPT_TOOL_ARGUMENTS_MISSING")?;
    ensure!(
        serde_json::to_vec(arguments)?.len() <= 8192,
        "OBJECT_ATTEMPT_TOOL_ARGUMENTS_TOO_LARGE"
    );
    let request: Request = serde_json::from_value(arguments.clone())
        .context("OBJECT_ATTEMPT_TOOL_ARGUMENTS_INVALID")?;
    let value = match request {
        Request::Capabilities {} => {
            crate::asset_tool::text_result(json!({"schemaVersion":1,"tools":[definition()],
            "scope":{"projectId":record.preparation.project_id,"objectId":record.preparation.run.object_id,
                "runId":record.preparation.run.id,"attemptId":record.id},
            "readOnly":true,"inputFileInlineLimit":object_attempt_file::INLINE_LIMIT,
            "inputImageFormats":["image/png"],
            "unavailable":["managedTools","accept","publish","advance","outputCheckpoint"]}))
        }
        Request::Context {} => crate::asset_tool::text_result(context(runtime, lease)?),
        Request::FeedbackImage {} => {
            let mut binding = feedback_image::resolve(runtime, record)?
                .context("OBJECT_FEEDBACK_IMAGE_UNAVAILABLE")?;
            let mut result = if let Some(file) = binding.file() {
                image::read(runtime, file, binding.required_png_size())?
            } else {
                image::archived(
                    binding
                        .take_data_url()
                        .context("OBJECT_FEEDBACK_IMAGE_UNAVAILABLE")?,
                )?
            };
            result["contentItems"].as_array_mut().unwrap().push(json!({
                "type":"inputText", "text":serde_json::to_string(&binding)?
            }));
            if let Some(historical) = binding.take_historical_data_url() {
                let items = result["contentItems"].as_array_mut().unwrap();
                items.insert(0, json!({"type":"inputText", "text":"Relocation target frame follows. Its numbered regions belong to the reviewed feedback checkpoint. The historical source frame follows the mapping metadata; region indices in the confirmation are zero-based."}));
                items.push(json!({"type":"inputText", "text":"Historical source frame follows. Use only the explicit matched/absent correspondence; old coordinates and topology remain historical."}));
                let mut archived = image::archived(historical)?;
                items.append(
                    archived["contentItems"]
                        .as_array_mut()
                        .context("OBJECT_FEEDBACK_IMAGE_RESPONSE_INVALID")?,
                );
            }
            result
        }
        Request::InputFile { path, sha256 } => {
            ensure!(
                !path.is_empty()
                    && path.len() <= 4096
                    && sha256.len() == 64
                    && sha256.bytes().all(|byte| byte.is_ascii_hexdigit()),
                "OBJECT_ATTEMPT_TOOL_FILE_INVALID"
            );
            image::read(
                runtime,
                &object_attempt_file::Request {
                    project_id: record.preparation.project_id.clone(),
                    run_id: record.preparation.run.id.clone(),
                    attempt_id: record.id.clone(),
                    checkpoint: object_attempt_file::Checkpoint::Input,
                    path,
                    sha256,
                },
                None,
            )?
        }
    };
    // Blob IO runs outside the store lock. Do not deliver a result after cancellation.
    object_attempt::validate_callback(runtime, lease)?;
    Ok(value)
}
