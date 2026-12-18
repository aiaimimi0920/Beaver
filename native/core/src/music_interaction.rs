//! Structural edits only. All source slices are from a compiled score or from
//! entries staged by this batch; the whole result must compile before use.
use super::instruments;
use anyhow::{bail, ensure, Context, Result};
use beaver_music::MAX_BYTES;
use serde::Deserialize;
use serde_json::{json, value::RawValue, Value};
use std::collections::{BTreeMap, BTreeSet};

type Fields<'a> = BTreeMap<String, &'a RawValue>;

pub(super) fn operation(name: &str, payload: &Value) -> Value {
    json!({"type":"object","additionalProperties":false,"required":[name],
        "properties":{(name):payload}})
}

pub(super) fn offset(text: &str, part: &str) -> Result<usize> {
    let start = (part.as_ptr() as usize)
        .checked_sub(text.as_ptr() as usize)
        .context("无法定位互动规则")?;
    ensure!(
        text.get(start..start + part.len()) == Some(part),
        "互动规则位置不符"
    );
    Ok(start)
}

// A v2 score need not have performance or bindings yet. Introduce only
// neutral structure; never infer a section split, instrument or melody.
pub(super) fn prepare(text: &mut String, table: &str, adding: bool) -> Result<()> {
    let root = serde_json::from_str::<&RawValue>(text)?.get();
    let fields: Fields = serde_json::from_str(root)?;
    let Some(program) = fields.get("performance") else {
        ensure!(adding, "乐谱尚未定义互动规则");
        let bars: Vec<&RawValue> = serde_json::from_str(fields["bars"].get())?;
        let value = json!({"intensity":100,"sections":[{"name":"main","bars":bars.len()}],
            "tracks":[],"cues":[]});
        let at = offset(text, root)? + 1;
        text.insert_str(at, &format!("\"performance\":{value},"));
        return prepare(text, table, adding);
    };
    if table == "bindings" {
        let fields: Fields = serde_json::from_str(program.get())?;
        if !fields.contains_key(table) {
            ensure!(adding, "乐谱尚未定义游戏绑定");
            let at = offset(text, program.get())? + 1;
            text.insert_str(at, "\"bindings\":[],");
        }
    }
    Ok(())
}

enum Row<'a> {
    Named(&'a str, &'a str),
    Append,
    Index(usize),
}

fn change(
    text: &mut String,
    owner: &str,
    table: &str,
    row: Row<'_>,
    entry: Option<&Value>,
) -> Result<()> {
    if owner == "performance" {
        prepare(text, table, entry.is_some())?;
    }
    let root: Fields = serde_json::from_str(text)?;
    let program: Fields = serde_json::from_str(root[owner].get())?;
    let list = program[table].get();
    let rows: Vec<&RawValue> = serde_json::from_str(list)?;
    let found = match row {
        Row::Append => None,
        Row::Index(i) => Some(i),
        Row::Named(key, name) => {
            let mut found = None;
            for (i, row) in rows.iter().enumerate() {
                let fields: Fields = serde_json::from_str(row.get())?;
                if serde_json::from_str::<String>(fields[key].get())? == name {
                    found = Some(i);
                    break;
                }
            }
            if entry.is_some() {
                ensure!(found.is_none(), "{table} 中已存在 {name}");
            } else {
                ensure!(found.is_some(), "{table} 中不存在 {name}");
            }
            found
        }
    };
    if let Some(value) = entry {
        if let Some(index) = found {
            let old = rows.get(index).context("替换位置无效")?.get();
            let at = offset(text, old)?;
            text.replace_range(at..at + old.len(), &value.to_string());
            return Ok(());
        }
        let at = match rows.last() {
            Some(last) => offset(text, last.get())? + last.get().len(),
            None => offset(text, list)? + 1,
        };
        let comma = if rows.is_empty() { "" } else { "," };
        text.insert_str(at, &format!("{comma}{value}"));
    } else {
        let index = found.filter(|&i| i < rows.len()).context("移除位置无效")?;
        let start = |i: usize| offset(text, rows[i].get());
        let end = |i: usize| -> Result<usize> { Ok(start(i)? + rows[i].get().len()) };
        let span = if index != 0 {
            end(index - 1)?..end(index)?
        } else if rows.len() > 1 {
            start(0)?..start(1)?
        } else {
            start(0)?..end(0)?
        };
        text.replace_range(span, "");
    }
    Ok(())
}

// Bound staging before serializing any user-supplied rows. Full field and
// cross-reference validation belongs to the compiler after all edits.
fn bounded_entry(value: &Value, max_array: usize) -> bool {
    value.as_object().is_some_and(|fields| {
        fields.len() <= 11
            && fields.iter().all(|(key, v)| {
                key.len() <= 24
                    && (v.is_i64()
                        || v.as_str().is_some_and(|s| s.len() <= 28)
                        || v.as_array()
                            .is_some_and(|a| a.len() <= max_array && a.iter().all(Value::is_i64)))
            })
    })
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct RemoveTrack {
    index: usize,
    expected: Value,
    #[serde(default)]
    allow_reseed: bool,
}

// Track number participates in seeded/stream pitch selection. Never silently
// change those later variations, even when two rows have identical fields.
fn track(
    initial: &Value,
    mut text: String,
    op: &str,
    value: &Value,
) -> Result<(String, Vec<String>)> {
    let mut updated = vec![];
    if op == "addTrack" {
        ensure!(bounded_entry(value, 16), "addTrack 需要完整的附加轨对象");
        if initial.get("performance").is_none() {
            updated.push("/performance".to_owned());
        }
        change(&mut text, "performance", "tracks", Row::Append, Some(value))?;
    } else {
        ensure!(value.is_object(), "removeTrack 需要 index 和 expected");
        let spec: RemoveTrack = serde_json::from_value(value.clone())?;
        let tracks = initial["performance"]["tracks"]
            .as_array()
            .context("没有附加轨")?;
        ensure!(
            tracks.get(spec.index) == Some(&spec.expected),
            "附加轨序号或内容不符，请重新读取原谱"
        );
        let shifted: Vec<_> = tracks
            .iter()
            .enumerate()
            .skip(spec.index + 1)
            .filter(|(_, r)| r["variation"] != "fixed")
            .map(|(i, _)| i + 1)
            .collect();
        ensure!(shifted.is_empty() || spec.allow_reseed,
            "移除将改变后续附加轨（从 1 起）{shifted:?} 的变奏种子，确认后才能提交 allowReseed:true");
        change(
            &mut text,
            "performance",
            "tracks",
            Row::Index(spec.index),
            None,
        )?;
    }
    updated.push("/performance/tracks".to_owned());
    Ok((text, updated))
}

// Only insert or remove the optional declaration. Once present, ordinary
// scalar patches can edit individual levels without rewriting their siblings.
fn backing(
    mut text: String,
    initial: &Value,
    op: &str,
    value: &Value,
) -> Result<(String, Vec<String>)> {
    let adding = op == "addBacking";
    let mut updated = Vec::new();
    if initial.get("performance").is_none() {
        updated.push("/performance".to_owned());
    }
    prepare(&mut text, "backing", adding)?;
    let root: Fields = serde_json::from_str(&text)?;
    let program = root["performance"].get();
    let fields: Fields = serde_json::from_str(program)?;
    if adding {
        ensure!(
            !fields.contains_key("backing"),
            "已有基础伴奏设置，请用 target 修改指定声部"
        );
        ensure!(
            value.as_object().is_some_and(|v| v.len() == 2)
                && ["explore", "tension"]
                    .iter()
                    .all(|k| bounded_entry(&value[*k], 0)),
            "addBacking 需要 explore 和 tension 声部设置"
        );
        let at = offset(&text, program)? + 1;
        text.insert_str(at, &format!("\"backing\":{value},"));
    } else {
        ensure!(value == true, "恢复默认伴奏请传 removeBacking:true");
        let current = fields.get("backing").context("尚未设置基础伴奏")?.get();
        let at = offset(&text, current)?;
        let end = at + current.len();
        // The compiled key (including any JSON escapes) cannot contain
        // a comma or brace. Other required fields always remain.
        let sep = text[..at].rfind([',', '{']).context("找不到基础伴奏字段")?;
        let span = if text.as_bytes()[sep] == b',' {
            sep..end
        } else {
            sep + 1..end + text[end..].find(',').context("缺少互动字段")? + 1
        };
        text.replace_range(span, "");
    }
    updated.push("/performance/backing".to_owned());
    Ok((text, updated))
}

pub(super) fn apply(source: &str, edits: &[Value]) -> Result<(String, Vec<String>)> {
    let initial: Value = serde_json::from_str(source)?;
    ensure!(
        initial["format"] == "beaver.music/2",
        "只有 v2 支持自定义乐器、乐段、基础伴奏、附加轨、命名音效和游戏绑定"
    );
    let mut text = source.to_owned();
    let mut seen = BTreeSet::new();
    let mut updated = BTreeSet::new();
    let mut routes = Vec::new();
    for edit in edits {
        let row = edit.as_object().context("互动修改应为对象")?;
        ensure!(row.len() == 1, "每个互动修改对象只接受一项操作");
        let (op, value) = row.iter().next().context("缺少互动操作")?;
        let (owner, table, key, adding) = match op.as_str() {
            "replaceCue" => {
                ensure!(
                    edits.len() == 1 && bounded_entry(value, 3),
                    "replaceCue 须单独提交一条完整音效"
                );
                let name = value["event"].as_str().context("缺少音效名")?;
                let cues = initial["performance"]["cues"]
                    .as_array()
                    .context("没有命名音效")?;
                let i = cues
                    .iter()
                    .position(|c| c["event"] == name)
                    .with_context(|| format!("音效 {name} 不存在"))?;
                ensure!(
                    cues[i].get("impact").is_some() != value.get("impact").is_some(),
                    "replaceCue 仅用于三音与敲击互换，同型参数请用 target"
                );
                change(&mut text, "performance", "cues", Row::Index(i), Some(value))?;
                return Ok((text, vec![format!("/performance/cues/{i}")]));
            }
            "renameSection" | "splitSection" | "mergeSections" | "resizeSections" => {
                ensure!(
                    edits.len() == 1 && value.is_object(),
                    "乐段操作必须单独提交一个对象"
                );
                return super::sections::apply(text, edit.clone());
            }
            "addBacking" | "removeBacking" => {
                ensure!(edits.len() == 1, "基础伴奏增删必须单独提交一项");
                return backing(text, &initial, op, value);
            }
            "addTrack" | "removeTrack" => {
                ensure!(edits.len() == 1, "附加轨增删必须单独提交一项");
                return track(&initial, text, op, value);
            }
            "addCue" => ("performance", "cues", "event", true),
            "addBinding" => ("performance", "bindings", "signal", true),
            "removeCue" => ("performance", "cues", "event", false),
            "removeBinding" => ("performance", "bindings", "signal", false),
            "addInstrument" | "cloneInstrument" => ("studio", "instruments", "id", true),
            "removeInstrument" => ("studio", "instruments", "id", false),
            "assignVoice" => {
                ensure!(bounded_entry(value, 3), "assignVoice 需要 slot、from 与 to");
                routes.push(instruments::route(value)?);
                continue;
            }
            _ => bail!("未知互动修改：{op}"),
        };
        let name = if adding {
            ensure!(bounded_entry(value, 3), "{op} 的字段类型或长度无效");
            &value[key]
        } else {
            value
        };
        let name = name
            .as_str()
            .context("需要乐器 id、音效名 event 或绑定名 signal")?;
        ensure!(
            (1..=24).contains(&name.len())
                && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'),
            "名称限 1–24 个英文字母、数字或下划线"
        );
        ensure!(
            seen.insert((table, name)),
            "同一批不能重复修改 {table} 中的 {name}"
        );
        let copy;
        let entry = if op == "cloneInstrument" {
            copy = instruments::copy(&initial, value)?;
            Some(&copy)
        } else {
            adding.then_some(value)
        };
        change(&mut text, owner, table, Row::Named(key, name), entry)?;
        ensure!(text.len() <= MAX_BYTES, "乐谱超过 32 KiB");
        if owner == "performance" && initial.get("performance").is_none() {
            updated.insert("/performance".to_owned());
        }
        updated.insert(format!("/{owner}/{table}"));
    }
    let (text, assignments) = instruments::assign(&initial, text, routes)?;
    updated.extend(assignments);
    Ok((text, updated.into_iter().collect()))
}
