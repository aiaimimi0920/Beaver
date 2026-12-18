//! A model may see only `score: object` when its tool adapter flattens oneOf.
//! Return the actual field contracts on demand, without reading a task copy.
use anyhow::{ensure, Result};
use serde_json::{json, Value};

pub const NAME: &str = "beaver_music_guide";

pub fn definition() -> Value {
    json!({
        "name": NAME,
        "description":"Call first with {} before composing .bmus. Read-only: get a compilable v2 example, field names, limits, arrangement rules and exact-edit syntax. Does not read or modify the project or call a provider.",
        "inputSchema":{"type":"object","properties":{},"additionalProperties":false},
        "annotations":{"readOnlyHint":true}
    })
}

// Derive the compact reference from tools/list, so field ranges and newly
// supported enums cannot drift between discovery and the read-only guide.
fn describe(field: &Value) -> Value {
    if let Some(variants) = field["oneOf"].as_array() {
        return json!({"oneOf":variants.iter().map(describe).collect::<Vec<_>>()});
    }
    if let Some(fields) = field["properties"].as_object() {
        let required = field["required"].as_array();
        return Value::Object(
            fields
                .iter()
                .map(|(key, value)| {
                    let optional = !required.is_some_and(|keys| keys.iter().any(|k| k == key));
                    let name = if optional {
                        format!("{key}?")
                    } else {
                        key.clone()
                    };
                    (name, describe(value))
                })
                .collect(),
        );
    }
    if let Some(items) = field.get("items") {
        return json!({
            "count":[field["minItems"].as_u64().unwrap_or(0),field["maxItems"]],
            "each":describe(items)
        });
    }
    if let Some(choices) = field.get("enum") {
        return json!({"oneOf":choices});
    }
    if field["type"] == "integer" {
        return json!([field["minimum"], field["maximum"]]);
    }
    field["pattern"].clone()
}

pub fn call(input: Value) -> Result<String> {
    ensure!(input == json!({}), "beaver_music_guide 只接受空对象 {{}}");
    let definition = super::definition();
    let schemas = &definition["inputSchema"]["properties"]["score"]["oneOf"];
    let fields = &schemas[1]["properties"];
    let mut example: Value =
        serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?;
    let performance = &mut example["performance"];
    performance["mixer"] = json!({"music":80,"ambience":60,"effects":90,"duck":35,"recover":200});
    performance["bindings"] = json!([
        {"signal":"enter","state":"tension","section":"clouds","cue":"combo"},
        {"signal":"weather","target":"ambience","range":[0,100]}
    ]);
    Ok(json!({
        "ok":true,
        "usage":"仅作语法示例，不复制示例曲。原创自己的旋律、和声、音色和节奏。beaver_music_score 传 path 与 score 新建，不能覆盖。仅限数学合成。不要写音频或脚本。",
        "scoreExample":example,
        "notation":"整数为[最小,最大]，count 为数组项数范围，? 仅标记可省略键，不写进键名。其余键必填。id 区分大小写。时间单位毫秒，百分比用整数。",
        "v2":describe(&schemas[1]),
        "v1":"v1 不含 studio 和 performance，format 为 beaver.music/1，lead 为 glass 或 reed，其他同 v2。",
        "bars":"4/4，每小节16格。tonic 48=C3，root 从0起。melody=[起格,音阶级数,格数]的有序列表，高八度，不重叠、不跨小节。紧张 drums: k底鼓 s军鼓 h镲 .休止。",
        "studio":fields["studio"]["description"],
        "performance":fields["performance"]["description"],
        "bindings":fields["performance"]["properties"]["bindings"]["description"],
        "mixer":fields["performance"]["properties"]["mixer"]["description"],
        "backing":fields["performance"]["properties"]["backing"]["description"],
        "backingEdit":"单独提交 addBacking（仅首次）或 removeBacking:true（恢复默认），已有参数用 target 如 /performance/backing/tension/drums。",
        "backingExample":{"edits":[{"addBacking":{
            "explore":{"pad":0,"bass":0,"pluck":0},
            "tension":{"pad":35,"bass":85,"pluck":0,"drums":65}
        }}]},
        "sectionsEdit":"乐段表不用 target。独占一项：renameSection{from,to} 同步谱内引用；splitSection{name,firstBars,newName} 原名与专属轨留左；mergeSections{left,right} 相邻合到左、右侧引用转左；resizeSections{left,right,firstBars} 调相邻分界。firstBars 是左段新长度，无 performance 从 main 起。影响轨道范围或跳段位置须用户确认后加 allowChange:true。",
        "sectionExample":{"edits":[{"renameSection":{"from":"clouds","to":"storm"}}]},
        "compare":"beaver_music_check 查 .btake 后加 scorePath 对照候选谱，改谱用 scoreRevision 而非记录 revision。",
        "edit":"先读谱，只传 path 获取 revision。传 path 和 patch 局部改谱，下标从0起。改后 beaver_music_check 核对新 revision；数值不代替听感。",
        "patchExample":{"revision":"<当前 SHA-256>","edits":[{"target":"/bars/1/drums","value":"k.h.s.h.k.h.s.hh"}]},
        "interaction":"按名增删不混 target，每表每名、每个 slot 各一次，最多32项。新增音效、绑定或附加轨可初始化 main。[{\"removeBinding\":\"reward\"},{\"removeCue\":\"spark\"}]。三音与敲击互换单独用 replaceCue，同名保留绑定；同型用 target。",
        "impactExample":{"edits":[{"replaceCue":{"event":"step","grid":"now","impact":"wood","hz":420,"hardness":65,"position":23,"decay":115,"pan":0,"level":52}}]},
        "tracks":"v2 单独提交一项：addTrack 传完整轨追加；removeTrack 传 index（从 0 起）、expected（原轨全文对象），后续非固定轨将换种子，用户确认后才传 allowReseed:true。修改用 target。",
        "trackExample":{"edits":[{"addTrack":{"voice":"jade","section":"clouds","layer":"tension","variation":"fixed","pulses":4,"rotation":2,"length":2,"degrees":[0,2,1,2],"register":1,"level":44}}]},
        "instrument":"addInstrument 传完整乐器，removeInstrument 传未被引用的 id。cloneInstrument 复制原谱乐器。assignVoice 校验原引用并只改一处：lead、pickup、track:0（从 0 起）或 cue:事件名。分离后按新摘要调新乐器，不改原音色。",
        "instrumentExample":{"revision":"<当前 SHA-256>","edits":[
            {"cloneInstrument":{"from":"silk","id":"foot"}},
            {"assignVoice":{"slot":"cue:step","from":"silk","to":"foot"}}
        ]},
        "interactionExample":{"revision":"<当前 SHA-256>","edits":[
            {"addCue":{"event":"spark","voice":"jade","grid":"now","degrees":[0,2,1],"register":1,"gap":35,"level":68}},
            {"addBinding":{"signal":"reward","cue":"spark"}}
        ]}
    }).to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{files::list_files, media::Media};

    #[tokio::test]
    async fn guide_round_trip_is_read_only_until_explicit_create() -> Result<()> {
        let root = tempfile::tempdir()?;
        let media = Media::new(root.path().to_owned(), "{}")?;
        for invalid in [Value::Null, json!([]), json!({"path":"track.bmus"})] {
            assert!(media.call(NAME, invalid).await.is_err());
        }
        let text = media.call(NAME, json!({})).await?;
        assert!(text.len() < 10_000, "guide: {} bytes", text.len());
        assert!(list_files(root.path())?.is_empty());
        let guide: Value = serde_json::from_str(&text)?;
        let fields = &guide["v2"];
        let variants = &fields["performance?"]["cues"]["each"]["oneOf"];
        assert_eq!(variants[0]["degrees"]["count"], json!([3, 3]));
        assert_eq!(variants[1]["hz"], json!([80, 2400]));
        assert_eq!(fields["studio"]["pickup"]["tones"]["count"], json!([3, 3]));
        let instrument = &fields["studio"]["instruments"]["each"];
        assert_eq!(instrument["vibrato?"], json!([0, 40]));
        assert!(instrument["model"]["oneOf"]
            .as_array()
            .unwrap()
            .contains(&json!("bowed")));
        assert_eq!(
            fields["performance?"]["tracks"]["each"]["level"],
            json!([1, 100])
        );
        assert_eq!(
            fields["performance?"]["mixer?"]["recover"],
            json!([50, 2000])
        );
        assert_eq!(
            fields["performance?"]["backing?"]["tension"]["drums"],
            json!([0, 100])
        );
        let path = "music/guide.bmus";
        let args = json!({"path":path,"score":guide["scoreExample"]});
        let first: Value = serde_json::from_str(&media.call(super::super::NAME, args).await?)?;
        let mut patch = guide["patchExample"].clone();
        patch["revision"] = first["revision"].clone();
        let update = json!({"path":path,"patch":patch});
        let second: Value = serde_json::from_str(&media.call(super::super::NAME, update).await?)?;
        assert_eq!(second["updated"], json!(["/bars/1/drums"]));
        // Inspect the persisted rules directly, without competing for the
        // process-wide GUI/MCP quality slot in a parallel test.
        let doc = crate::documents::read_document(root.path(), path)?;
        assert_eq!(doc["revision"], second["revision"]);
        let song = beaver_music::Song::compile(doc["text"].as_str().unwrap())?;
        let report = serde_json::to_value(song.inspect(|| false)?)?;
        assert_eq!(report["bars"], 8);
        assert_eq!(report["bindings"].as_array().unwrap().len(), 2);
        let bow = json!({"path":path,"patch":{"revision":second["revision"],"edits":[
            {"target":"/studio/instruments/0/model","value":"bowed"},
            {"target":"/studio/instruments/0/attack","value":65}
        ]}});
        media.call(super::super::NAME, bow).await?;
        let changed = crate::documents::read_document(root.path(), path)?;
        let before: Value = serde_json::from_str(doc["text"].as_str().unwrap())?;
        let after: Value = serde_json::from_str(changed["text"].as_str().unwrap())?;
        assert_eq!(after["studio"]["instruments"][0]["model"], "bowed");
        assert_eq!(after["bars"], before["bars"]);
        assert_eq!(list_files(root.path())?, [path]);
        Ok(())
    }
}
