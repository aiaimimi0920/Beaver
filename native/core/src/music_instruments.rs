//! Resolve a single musical role, not every occurrence of an instrument ID.
use super::{replace, Edit};
use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use serde_json::{json, Value};

pub(super) fn copy_schema(id: &Value) -> Value {
    json!({"type":"object","additionalProperties":false,"required":["from","id"],
        "description":"Duplicate a source instrument under a new ID without moving any roles.",
        "properties":{"from":id,"id":id}})
}

pub(super) fn route_schema(id: &Value) -> Value {
    json!({"type":"object","additionalProperties":false,"required":["slot","from","to"],
        "description":"Move one existing role from its original instrument to another ID. Zero-based track, named cue. Each slot at most once.",
        "properties":{"from":id,"to":id,"slot":{"type":"string",
            "pattern":"^(lead|pickup|track:[0-5]|cue:[A-Za-z0-9_]{1,24})$"}}})
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct CopySpec {
    from: String,
    id: String,
}

pub(super) fn copy(source: &Value, request: &Value) -> Result<Value> {
    ensure!(request.is_object(), "cloneInstrument 需要 from 与 id");
    let spec: CopySpec = serde_json::from_value(request.clone())?;
    let mut entry = source["studio"]["instruments"]
        .as_array()
        .context("缺少乐器表")?
        .iter()
        .find(|row| row["id"] == spec.from)
        .context("原乐谱中没有待复制的乐器")?
        .clone();
    entry["id"] = Value::String(spec.id);
    Ok(entry)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Route {
    slot: String,
    from: String,
    to: String,
}

pub(super) fn route(request: &Value) -> Result<Route> {
    ensure!(request.is_object(), "assignVoice 需要 slot、from 与 to");
    let spec: Route = serde_json::from_value(request.clone())?;
    ensure!(
        spec.slot.len() <= 28 && spec.from != spec.to,
        "音色用途无效或未改变"
    );
    Ok(spec)
}

fn target(score: &Value, slot: &str) -> Result<String> {
    match slot {
        "lead" => Ok("/lead".into()),
        "pickup" => Ok("/studio/pickup/instrument".into()),
        _ => {
            if let Some(name) = slot.strip_prefix("cue:") {
                let i = score["performance"]["cues"]
                    .as_array()
                    .and_then(|list| list.iter().position(|row| row["event"] == name))
                    .with_context(|| format!("找不到音效 {name}"))?;
                return Ok(format!("/performance/cues/{i}/voice"));
            }
            if let Some(n) = slot.strip_prefix("track:") {
                if matches!(n.as_bytes(), [b'0'..=b'5']) {
                    return Ok(format!("/performance/tracks/{n}/voice"));
                }
            }
            bail!("slot 应为 lead、pickup、track:0–5 或 cue:事件名")
        }
    }
}

pub(super) fn assign(
    original: &Value,
    text: String,
    routes: Vec<Route>,
) -> Result<(String, Vec<String>)> {
    if routes.is_empty() {
        return Ok((text, Vec::new()));
    }
    // A prior cue removal can shift the index in the staged score. Resolve
    // by event name twice; a missing or newly created cue is not a valid slot.
    let staged: Value = serde_json::from_str(&text)?;
    let mut edits = Vec::new();
    for spec in routes {
        let before = target(original, &spec.slot)?;
        ensure!(
            original.pointer(&before).and_then(Value::as_str) == Some(&spec.from),
            "{} 未使用乐器 {}，请核对原谱",
            spec.slot,
            spec.from
        );
        edits.push(Edit {
            target: target(&staged, &spec.slot)?,
            value: Value::String(spec.to),
        });
    }
    replace(&text, &edits)
}
