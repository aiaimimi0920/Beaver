//! Exact edits shared by the draft editor and revision-bound task copies.
use super::{read_score, revision, source};
use crate::files::safe_path;
use anyhow::{bail, ensure, Context, Result};
use beaver_music::{Song, MAX_BYTES};
use serde::Deserialize;
use serde_json::{json, value::RawValue, Value};
use std::{collections::BTreeMap, io::Write, ops::Range, path::Path};

#[path = "music_instruments.rs"]
mod instruments;
#[path = "music_interaction.rs"]
mod interaction;
#[path = "music_sections.rs"]
mod sections;
#[cfg(test)]
#[path = "music_patch_tests.rs"]
mod tests;

pub(super) fn schema(score: &Value) -> Value {
    let program = &score["performance"]["properties"];
    let instrument = &score["studio"]["properties"]["instruments"]["items"];
    let id = &instrument["properties"]["id"];
    let count = json!({"type":"integer","minimum":1,"maximum":31,"description":"Length of the left section in bars after editing."});
    let consent = json!({"type":"boolean","description":"Only set true after user confirms changes to track coverage or jump destinations."});
    let section_op = |name, keys: Value, fields: Value| {
        interaction::operation(
            name,
            &json!({
                "type":"object","additionalProperties":false,"required":keys,"properties":fields
            }),
        )
    };
    let integer = json!({"type":"integer","minimum":-100,"maximum":4294967295u64});
    let note = json!({"type":"array","minItems":3,"maxItems":3,"items":integer});
    let replace = json!({
        "type":"object","additionalProperties":false,"required":["target","value"],
        "properties":{
            "target":{"type":"string","maxLength":96,"pattern":"^(/[a-zA-Z0-9_]+)+$",
                "description":"Zero-based path, e.g. /bars/1/drums for bar 2, /studio/instruments/0/attack, /performance/bindings/0/range/1, /performance/mixer/duck, /performance/cues/0/grid or /bars/3/melody/0/1"},
            "value":{"anyOf":[integer,{"type":"string","maxLength":24},
                {"type":"array","maxItems":16,"items":integer},
                {"type":"array","maxItems":16,"items":note}]}
        }
    });
    json!({
        "type":"object","additionalProperties":false,"required":["revision","edits"],
        "description":"Replace existing scalars (except format and sections) or melody/degrees/tones, OR change named v2 instruments, voice assignments, cues and bindings, OR submit one standalone v2 edit: replaceCue (switch voice/impact shape by event name), addTrack, removeTrack, addBacking, removeBacking, renameSection, splitSection, mergeSections or resizeSections. Never mix modes. Each name once per table, no overlapping targets. Compile together or write nothing. Read revision again after a conflict.",
        "properties":{
            "revision":{"type":"string","pattern":"^[a-f0-9]{64}$","description":"Current score SHA-256 from this tool or beaver_music_check"},
            "edits":{"type":"array","minItems":1,"maxItems":32,"items":{
                "type":"object","oneOf":[replace,
                    section_op("renameSection",json!(["from","to"]),json!({"from":id,"to":id})),
                    section_op("splitSection",json!(["name","firstBars","newName"]),json!({
                        "name":id,"firstBars":count,"newName":id,"allowChange":consent
                    })),
                    section_op("mergeSections",json!(["left","right"]),json!({
                        "left":id,"right":id,"allowChange":consent
                    })),
                    section_op("resizeSections",json!(["left","right","firstBars"]),json!({
                        "left":id,"right":id,"firstBars":count,"allowChange":consent
                    })),
                    interaction::operation("addBacking",&program["backing"]),
                    interaction::operation("removeBacking",&json!({"type":"boolean","const":true})),
                    interaction::operation("addTrack",&program["tracks"]["items"]),
                    interaction::operation("removeTrack",&json!({
                        "type":"object","additionalProperties":false,"required":["index","expected"],
                        "description":"Remove only the matching original zero-based track. Later seeded or stream variations will get new seeds. Obtain explicit confirmation before setting allowReseed.",
                        "properties":{"index":{"type":"integer","minimum":0,"maximum":5},
                            "expected":program["tracks"]["items"],"allowReseed":{"type":"boolean"}}
                    })),
                    interaction::operation("addInstrument",instrument),
                    interaction::operation("removeInstrument",id),
                    interaction::operation("cloneInstrument",&instruments::copy_schema(id)),
                    interaction::operation("assignVoice",&instruments::route_schema(id)),
                    interaction::operation("addCue",&program["cues"]["items"]),
                    interaction::operation("replaceCue",&program["cues"]["items"]),
                    interaction::operation("addBinding",&program["bindings"]["items"]),
                    interaction::operation("removeCue",id),
                    interaction::operation("removeBinding",&program["bindings"]["items"]["properties"]["signal"])
                ]
            }}
        }
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Patch {
    revision: String,
    edits: Value,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Edit {
    target: String,
    value: Value,
}

// The compiler already rejected duplicate fields. Borrow raw values to locate
// the exact byte ranges even with escaped keys, repeated patterns or CRLF.
fn locate(text: &str, target: &str) -> Result<Range<usize>> {
    ensure!(
        target.len() <= 96 && target != "/format",
        "不允许修改此字段"
    );
    let path = target.strip_prefix('/').context("字段路径应以 / 开头")?;
    let mut raw = serde_json::from_str::<&RawValue>(text)?;
    for key in path.split('/') {
        ensure!(
            !key.is_empty() && key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'),
            "字段路径无效"
        );
        raw = match raw.get().as_bytes()[0] {
            b'{' => {
                let fields: BTreeMap<String, &RawValue> = serde_json::from_str(raw.get())?;
                *fields.get(key).context("字段不存在")?
            }
            b'[' => {
                let index: usize = key.parse().context("需要从 0 开始的数组下标")?;
                ensure!(index.to_string() == key, "数组下标不规范");
                let items: Vec<&RawValue> = serde_json::from_str(raw.get())?;
                *items.get(index).context("数组下标越界")?
            }
            _ => bail!("不能继续寻址标量"),
        };
    }
    let value = raw.get();
    ensure!(
        !value.starts_with('{')
            && (!value.starts_with('[')
                || matches!(
                    path.rsplit('/').next(),
                    Some("melody" | "tones" | "degrees")
                )),
        "仅能替换单个标量或 melody、tones、degrees 数组"
    );
    let start = (value.as_ptr() as usize)
        .checked_sub(text.as_ptr() as usize)
        .context("无法定位字段")?;
    let span = start..start + value.len();
    ensure!(text.get(span.clone()) == Some(value), "字段与原文不匹配");
    Ok(span)
}

fn replace(text: &str, edits: &[Edit]) -> Result<(String, Vec<String>)> {
    let mut changes = Vec::new();
    for edit in edits {
        let range =
            locate(text, &edit.target).with_context(|| format!("无法修改字段 {}", edit.target))?;
        let old: Value = serde_json::from_str(&text[range.clone()])?;
        let value = &edit.value;
        ensure!(
            (old.is_string() && value.as_str().is_some_and(|s| s.len() <= 24))
                || (old.is_number() && value.is_i64())
                || (old.is_array()
                    && value.as_array().is_some_and(|a| a.len() <= 16
                        && a.iter().all(|n| n.is_i64()
                            || n.as_array().is_some_and(
                                |note| note.len() == 3 && note.iter().all(Value::is_i64)
                            )))),
            "字段 {} 的替换类型或长度无效",
            edit.target
        );
        changes.push((range, edit, old != *value));
    }
    changes.sort_unstable_by_key(|(span, ..)| span.start);
    ensure!(
        changes
            .windows(2)
            .all(|pair| pair[0].0.end <= pair[1].0.start),
        "不允许重复或重叠修改同一字段"
    );
    let mut result = String::with_capacity(text.len());
    let mut updated = Vec::new();
    let mut cursor = 0;
    for (span, edit, changed) in changes {
        if changed {
            result.push_str(&text[cursor..span.start]);
            result.push_str(&serde_json::to_string(&edit.value)?);
            cursor = span.end;
            updated.push(edit.target.clone());
        }
    }
    result.push_str(&text[cursor..]);
    Ok((result, updated))
}

fn compile_edit(text: &str, edits: Value) -> Result<(String, Vec<String>, Song)> {
    let rows = edits.as_array().context("patch.edits 应为数组")?;
    ensure!(
        (1..=32).contains(&rows.len()) && rows.iter().all(Value::is_object),
        "patch.edits 应包含 1–32 个修改对象"
    );
    Song::compile(text)?;
    let (result, updated) = if rows.iter().any(|r| r.get("target").is_some()) {
        let edits: Vec<Edit> = serde_json::from_value(edits)
            .context("请使用 target 和 value；字段替换不能与结构操作混用")?;
        ensure!(
            edits
                .iter()
                .all(|e| !e.target.starts_with("/performance/sections/")),
            "乐段名称与长度请用专用乐段操作修改，避免遗漏引用或改变跳段位置"
        );
        replace(text, &edits)?
    } else {
        interaction::apply(text, rows)?
    };
    let song = Song::compile(&result)?;
    Ok((result, updated, song))
}

/// Path-free: the editor owns the draft and must explicitly save it.
pub fn edit_music_source(text: &str, edits: Value) -> Result<String> {
    Ok(compile_edit(text, edits)?.0)
}

pub(super) fn apply(root: &Path, path: &str, file: &Path, raw: Value) -> Result<String> {
    ensure!(raw.is_object(), "patch 应为对象");
    let input: Patch = serde_json::from_value(raw)?;
    let bytes = read_score(file, MAX_BYTES)?;
    let text = source(&bytes)?;
    ensure!(
        revision(&bytes) == input.revision,
        "乐谱版本冲突，请重新读取并核对修改"
    );
    let (result, updated, song) = compile_edit(text, input.edits)?;
    if !updated.is_empty() {
        let mut staged = tempfile::Builder::new()
            .prefix(".beaver-write-")
            .tempfile_in(file.parent().context("没有上级目录")?)?;
        staged.write_all(result.as_bytes())?;
        staged.as_file().sync_all()?;
        let current = safe_path(root, path)?;
        ensure!(
            current == file && read_score(file, MAX_BYTES)? == bytes,
            "修改期间乐谱已发生变化，请重新读取"
        );
        staged.persist(file).map_err(|e| e.error)?;
    }
    Ok(json!({
        "ok":true,"created":false,"path":path,"bytes":result.len(),
        "bpm":song.bpm(),"bars":song.bar_count(),"before":input.revision,
        "revision":revision(result.as_bytes()),"updated":updated
    })
    .to_string())
}
