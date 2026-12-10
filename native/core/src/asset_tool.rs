use crate::asset_task::{self, Feedback, State};
use base64::Engine;
use serde_json::{json, Value};

pub const INSTRUCTIONS: &str = include_str!("../../../resources/instructions/asset-task.md");

pub fn definition() -> Value {
    let text = json!({"type":"string","maxLength":12000});
    json!({
        "type":"function",
        "name":"beaver_asset_task",
        "description":"Manage this asset's durable production stages, safe checkpoints and serialized visual feedback. Poll at safe Blender boundaries. finishRound closes an asset round, not a Codex turn. Inspect the actual returned image before acknowledge; existing beaver_ask_user handles creative decisions.",
        "inputSchema":{
            "type":"object","additionalProperties":false,"required":["operation"],
            "properties":{
                "operation":{"type":"string","enum":["state","stages","poll","checkpoint","finishRound","acknowledge","deciding","execute","check","complete","verifyApplied","verifyNotApplied","fail","retryFailed"]},
                "feedbackOnly":{"type":"boolean","description":"Optional for poll. When true, an empty poll returns feedback availability and revision without the work history. Eligible image replies are unchanged; use state for the complete current view."},
                "revision":{"type":"integer","minimum":0,"description":"Required for operation stages. Copy the current revision from state or the latest successful response; each stages update increments it."},
                "stages":{"type":"array","maxItems":100,"description":"For operation stages, submit the full stage plan together with its current top-level revision.","items":{
                    "type":"object","additionalProperties":false,
                    "required":["id","name","status","dependencies","objects","evidence","round"],
                    "properties":{
                        "id":{"type":"string","maxLength":100},"name":{"type":"string","maxLength":300},
                        "status":{"type":"string","enum":["pending","running","completed","suspended","deciding","adjusting","checking","failed"]},
                        "dependencies":{"type":"array","items":{"type":"string"}},
                        "objects":{"type":"array","items":{"type":"string"}},
                        "evidence":text,"round":{"type":"integer","minimum":1}
                    }
                }},
                "feedbackId":{"type":"string","maxLength":100},"frameId":{"type":"string","maxLength":100},
                "imageObservation":text,"impact":text,"evidence":text,
                "affectedStages":{"type":"array","maxItems":100,"items":{"type":"string","maxLength":100}}
            }
        }
    })
}

/// Deferred text/images never enter a model turn before their production round.
pub fn projection(state: &State) -> Value {
    projection_with_work(state, &state.work)
}

fn projection_with_work(state: &State, work: &crate::asset_work::Work) -> Value {
    json!({
        "taskId":state.task_id,"round":state.round,"phase":state.phase,"revision":state.revision,
        "stages":state.stages,"checkpoint":state.checkpoint,"recovery":state.recovery,
        "delivery":state.delivery,"work":work,
        "currentFeedback":asset_task::eligible(state),
        "deferredCount":deferred_feedback_count(state),
        "completedFeedback":state.feedback.iter().filter(|f| f.terminal()).map(|f| json!({"id":f.id,"status":f.status})).collect::<Vec<_>>()
    })
}

fn deferred_feedback_count(state: &State) -> usize {
    state
        .feedback
        .iter()
        .filter(|f| !f.terminal() && f.round > state.round)
        .count()
}

pub(crate) fn empty_feedback_poll(state: &State) -> Value {
    json!({
        "feedbackAvailable":false, "taskId":state.task_id, "round":state.round,
        "phase":state.phase, "revision":state.revision,
        "deferredCount":deferred_feedback_count(state),
        "terminalFeedbackCount":state.feedback.iter().filter(|f| f.terminal()).count()
    })
}

pub fn text_result(value: Value) -> Value {
    // Use the compact JSON serializer directly instead of routing each chunk
    // through Display. Keep the previous formatter as the error fallback.
    encoded_text(serde_json::to_string(&value).unwrap_or_else(|_| value.to_string()))
}

fn encoded_text(text: String) -> Value {
    let mut reply = json!({"success":true,"contentItems":[{"type":"inputText"}]});
    reply["contentItems"][0]["text"] = Value::String(text);
    reply
}

#[path = "asset_tool_state_wire.rs"]
mod state_wire;

pub(crate) fn state_result(state: &State) -> Value {
    let shell = projection_with_work(state, &crate::asset_work::Work::default());
    match state_wire::encode(&shell, &state.work) {
        Ok(text) => encoded_text(text),
        Err(_) => text_result(projection(state)),
    }
}

pub fn error_result(message: &str) -> Value {
    // RPC rejection hides business errors from the model behind a generic failure.
    json!({"success":false,"contentItems":[{"type":"inputText","text":message}]})
}

pub fn image_result(feedback: &Feedback, png: &[u8]) -> Value {
    const PREFIX: &str = "data:image/png;base64,";
    let capacity = base64::encoded_len(png.len(), true)
        .and_then(|size| size.checked_add(PREFIX.len()))
        .unwrap_or(PREFIX.len());
    // Encode into the final URL so neither a second prefixed string nor a JSON
    // clone of the image payload is needed.
    let mut url = String::with_capacity(capacity);
    url.push_str(PREFIX);
    base64::engine::general_purpose::STANDARD.encode_string(png, &mut url);
    let text = json!({"feedback":feedback,"instruction":"Inspect the actual image. The geometric hit is historical and not a semantic label. Recheck the current scene before mutation, then acknowledge with frameId, visible imageObservation and actual dependency impact."}).to_string();
    let mut result =
        json!({"success":true,"contentItems":[{"type":"inputText"},{"type":"inputImage"}]});
    result["contentItems"][0]["text"] = Value::String(text);
    result["contentItems"][1]["imageUrl"] = Value::String(url);
    result
}

#[cfg(test)]
mod text_tests {
    use super::*;
    use crate::{asset_stages, asset_task::Stage, store::Store};
    use anyhow::Result;

    fn assert_exact(value: Value) -> Result<()> {
        let expected =
            json!({"success":true,"contentItems":[{"type":"inputText","text":value.to_string()}]});
        let actual = text_result(value.clone());
        assert_eq!(serde_json::to_vec(&actual)?, serde_json::to_vec(&expected)?);
        assert_eq!(
            serde_json::from_str::<Value>(actual["contentItems"][0]["text"].as_str().unwrap())?,
            value
        );
        Ok(())
    }

    #[test]
    fn text_reply_moves_json_without_changing_wire_or_typed_state() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let store = Store::open(temp.path())?;
        let mut state = asset_task::enable(&store, &json!({"id":"asset","projectId":"project"}))?;
        let evidence = "角色 🦝：保留\n当前材质的 \"引号\" 和 \\ 路径。".repeat(180);
        let stages = (0..8)
            .map(|index| Stage {
                id: format!("stage-{index}"),
                name: format!("冻结观察 {index}"),
                status: "completed".into(),
                dependencies: Vec::new(),
                objects: vec!["face".into()],
                evidence: evidence.clone(),
                round: 1,
            })
            .collect();
        asset_stages::update(&mut state, 0, stages)?;
        asset_task::save(&store, &state)?;
        assert_exact(projection(&asset_task::get(&store, "asset")?))?;
        for value in [
            Value::Null,
            json!(false),
            json!(u64::MAX),
            json!({"multiline":"A\r\nB\u{0}\t\u{1}","path":"角色/空 名.glb","zero":-0.0}),
            json!([null, 0, "", {}, [true]]),
        ] {
            assert_exact(value)?;
        }
        Ok(())
    }

    #[test]
    fn text_reply_direct_serializer_preserves_display_bytes_for_numeric_edges() -> Result<()> {
        let value = json!({
            "文本🦝":"\u{0}\u{1}\t\r\n\\\"",
            "z":[i64::MIN,u64::MAX,-0.0,1e-40,1e88,f64::MAX,f64::MIN_POSITIVE,f64::from_bits(1)],
            "a":{"prefix":null,"引号":"\"素材\""}
        });
        let expected =
            json!({"success":true,"contentItems":[{"type":"inputText","text":value.to_string()}]});
        assert_eq!(
            serde_json::to_vec(&text_result(value))?,
            serde_json::to_vec(&expected)?
        );
        Ok(())
    }
}

#[cfg(test)]
mod image_tests {
    use super::*;
    use crate::{asset_feedback, asset_reference, files::Files, store::Store};
    use anyhow::Result;
    use base64::engine::general_purpose::STANDARD;
    use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};

    fn legacy_wire(feedback: &Feedback, bytes: &[u8]) -> Value {
        let encoded = STANDARD.encode(bytes);
        json!({"success":true,"contentItems":[
            {"type":"inputText","text":json!({"feedback":feedback,"instruction":"Inspect the actual image. The geometric hit is historical and not a semantic label. Recheck the current scene before mutation, then acknowledge with frameId, visible imageObservation and actual dependency impact."}).to_string()},
            {"type":"inputImage","imageUrl":format!("data:image/png;base64,{encoded}")}
        ]})
    }

    fn assert_exact(feedback: &Feedback, bytes: &[u8]) -> Result<()> {
        let actual = image_result(feedback, bytes);
        assert_eq!(
            serde_json::to_vec(&actual)?,
            serde_json::to_vec(&legacy_wire(feedback, bytes))?
        );
        let url = actual["contentItems"][1]["imageUrl"].as_str().unwrap();
        let encoded = url.strip_prefix("data:image/png;base64,").unwrap();
        assert_eq!(STANDARD.decode(encoded)?, bytes);
        Ok(())
    }

    #[test]
    fn image_reply_matches_existing_wire_for_annotated_png_and_padding_boundaries() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let files = Files::new(tmp.path().to_path_buf());
        let store = Store::open(tmp.path())?;
        let mut state = asset_task::enable(&store, &json!({"id":"asset","projectId":"project"}))?;
        state.session_id = Some("owned-session".into());
        asset_task::save(&store, &state)?;
        let mut png = Vec::new();
        PngEncoder::new(&mut png).write_image(
            &[17_u8, 122, 24, 255].repeat(16 * 12),
            16,
            12,
            ExtendedColorType::Rgba8,
        )?;
        let reference = asset_reference::capture(
            &store,
            &files,
            "asset",
            asset_task::Frame {
                id: "frame".into(),
                session_id: "owned-session".into(),
                generation: "generation".into(),
                scene_revision: 1,
                view_revision: 1,
                captured_at: 1,
                width: 16,
                height: 12,
                view_matrix: [0.0; 16],
                projection_matrix: [0.0; 16],
            },
            &png,
        )?;
        let feedback = asset_feedback::build(
            &mut state,
            asset_feedback::Submission {
                id: "asset".into(),
                feedback_id: "feedback".into(),
                timing: "now".into(),
                text: "将「角色 🦝」轮廓保留。\n请核对引号 \"样式\"。".into(),
                reference_id: reference.id.clone(),
                annotations: vec![asset_task::Annotation {
                    kind: "box".into(),
                    points: vec![[0.1, 0.1], [0.7, 0.8]],
                }],
            },
            reference,
        )?;
        let annotated =
            asset_reference::annotated(&files, &feedback.reference, &feedback.annotations)?;
        assert_ne!(annotated, png);
        assert_exact(&feedback, &annotated)?;
        for length in [0, 1, 2, 3, 4, 1023, 1024, 1025, asset_reference::MAX_IMAGE] {
            assert_exact(&feedback, &vec![127_u8; length])?;
        }
        Ok(())
    }
}
