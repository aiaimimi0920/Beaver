use crate::{
    documents::document_path,
    files::{safe_path, Change, Files},
};
use anyhow::{ensure, Context, Result};
use beaver_music::{Song, MAX_BYTES};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{Read, Write},
    path::Path,
};

pub const NAME: &str = "beaver_music_score";
#[path = "music_guide.rs"]
pub(crate) mod guide;
#[path = "music_patch.rs"]
mod patch;
pub use patch::edit_music_source;
#[path = "music_studio_schema.rs"]
mod studio_schema;
pub const INSTRUCTIONS: &str = concat!(
    "创作新谱时先用空对象 {} 调用 beaver_music_guide，获取可编译的 v2 结构范例、字段范围和修改语法。不要猜字段或照抄示例旋律。",
    "Beaver 原创程序化配乐：用 beaver_music_score 在项目副本创建 .bmus 乐谱。局部修改先只传 path 获取 revision，优先使用 patch 精确替换指定字段，数组下标从 0 开始。只改鼓点时仅改对应的 /bars/下标/drums。结构性编辑后再传 path 复核。",
    "v2 新增或移除音效和游戏绑定用 patch.edits 的 addCue、addBinding、removeCue、removeBinding，关联改动同批提交，不与下标替换混用。",
    "碰撞音效可用独立的 impact 单次敲击，不用乐器和三音字段。三音与敲击互换用 replaceCue 单独提交同名完整事件，保留绑定。",
    "只改某一处的共享音色时，先用 cloneInstrument 和 assignVoice 同批分离引用，再改新乐器。可用 addInstrument 新增、removeInstrument 移除未被使用的乐器。",
    "追加附加轨用 addTrack，移除用 removeTrack，各自独占一次 patch；轨序影响后续变奏，未经确认不要允许重排种子。编辑已有轨只替换指定字段。",
    "v2 可用 performance.backing 分状态减弱或静音内置铺底、贝斯、琶音和紧张鼓组，再用自定义轨道编配。首次用 addBacking，已有字段用 target。",
    "v2 乐段表仅用 renameSection、splitSection、mergeSections、resizeSections 单项编辑；先核对附加轨和跳段信号，用户确认影响后才传 allowChange:true。同步检查游戏监听的乐段名。",
    "通过 beaver_music_check 检查最新版本，按小节核查告警，不把数值当听感。仅用数学合成；禁止采样、音频文件和 generate_music 回退。",
    "要求接入游戏时才调用 beaver_music_install，按实际游戏事件调用 BeaverMusic.request_state、pickup；",
    "v2 performance.bindings 可声明游戏信号到 state、section 跳段、range 强度端点和 cue 的映射，玩法用 BeaverMusic.dispatch(信号名,0到1的输入值)，检查返回值非负。连续输入不要重复触发音效或跳段。也可用 trigger 触发音效、set_intensity 改配器、bar_started(frame,bar,score_bar,section) 观察实际位置。",
    "分组音量与配乐避让使用 v2 performance.mixer。绑定含 range 时可用 target 指定 music、ambience 或 effects，或直接用 BeaverMusic.set_mix(组名,0到1的增益)。",
    "验证节拍与导出，乐谱编译或安装不等于已验证游戏。"
);

pub fn definition() -> Value {
    let bar = json!({
        "type":"object","additionalProperties":false,"required":["root","melody","drums"],
        "properties":{
            "root":{"type":"integer","minimum":0,"maximum":6},
            "drums":{"type":"string","pattern":"^[.ksh]{16}$"},
            "melody":{"type":"array","maxItems":16,"items":{
                "type":"array","minItems":3,"maxItems":3,
                "description":"[start 0..15, degree 0..14, duration 1..16-start]",
                "items":{"type":"integer","minimum":0,"maximum":16}
            }}
        }
    });
    let v1 = json!({
        "type":"object","additionalProperties":false,
        "required":["format","bpm","tonic","scale","lead","bars"],
        "properties":{
            "format":{"type":"string","enum":["beaver.music/1"]},
            "bpm":{"type":"integer","minimum":60,"maximum":180},
            "tonic":{"type":"integer","minimum":48,"maximum":59},
            "scale":{"type":"string","enum":["minor","major","dorian"]},
            "lead":{"type":"string","enum":["glass","reed"]},
            "bars":{"type":"array","minItems":1,"maxItems":32,"items":bar}
        }
    });
    let v2 = studio_schema::extend(v1.clone());
    let patch = patch::schema(&v2["properties"]);
    json!({
        "name":NAME,
        "description":"Compose original sample-free music. Call beaver_music_guide with {} first for field names and a complete example. Pass path + score to create a new .bmus; path alone to compile and get revision; path + patch to change only requested fields at that revision. Never send score and patch together. No music service. 4/4, 16 steps per bar. Tonic 48=C3. Each root is a zero-based scale degree. Melody entries [step, degree, length] play one octave above tonic, ordered without overlap. Tension drums: k kick, s snare, h hat, . rest. Explore uses sparse accompaniment. Does not install a game player.",
        "inputSchema":{
            "type":"object","additionalProperties":false,"required":["path"],
            "properties":{
                "path":{"type":"string","maxLength":512,"description":"Project-relative .bmus path, e.g. music/harbor.bmus"},
                "score":{"type":"object","oneOf":[v1,v2]},
                "patch":patch
            }
        }
    })
}

pub fn source(bytes: &[u8]) -> Result<&str> {
    ensure!(bytes.len() <= MAX_BYTES, "乐谱超过 32 KiB");
    let text = std::str::from_utf8(bytes).context("乐谱必须为 UTF-8")?;
    ensure!(
        !text.starts_with('\u{feff}') && !text.contains('\0'),
        "乐谱必须为无 BOM 的 UTF-8 文本"
    );
    Ok(text)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    path: String,
    score: Option<Value>,
    patch: Option<Value>,
}

fn revision(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn read_score(file: &Path, limit: usize) -> Result<Vec<u8>> {
    let input = fs::File::open(file)?;
    ensure!(input.metadata()?.is_file(), "乐谱不是普通文件");
    let mut bytes = Vec::new();
    input.take((limit + 1) as u64).read_to_end(&mut bytes)?;
    Ok(bytes)
}

pub(crate) fn frozen_source(files: &Files, hash: &str) -> Result<String> {
    let path = files.blob(hash)?;
    let metadata = fs::symlink_metadata(&path)?;
    ensure!(
        metadata.is_file() && !crate::files::linked(&metadata),
        "乐谱快照不是普通文件"
    );
    let bytes = read_score(&path, MAX_BYTES)?;
    let text = source(&bytes)?;
    ensure!(revision(&bytes) == hash, "乐谱快照摘要不符");
    Song::compile(text)?;
    Ok(text.to_owned())
}

// A task can edit a score without using the tool. Compile the exact snapshot
// it proposes to merge, not a possibly newer copy from the workspace.
pub(crate) fn check_changes(files: &Files, changes: &[Change]) -> Result<()> {
    for change in changes {
        let Some(hash) = &change.after else { continue };
        let Some(ext) = Path::new(&change.path).extension() else {
            continue;
        };
        let take = ext.eq_ignore_ascii_case("btake");
        if !take && !ext.eq_ignore_ascii_case("bmus") {
            continue;
        }
        document_path(&change.path)?;
        if take {
            let bytes = read_score(&files.blob(hash)?, beaver_music::MAX_TAKE_BYTES)?;
            beaver_music::Session::replay(std::str::from_utf8(&bytes)?)
                .map_err(|e| anyhow::anyhow!("演奏记录 {}：{e}", change.path))?;
            continue;
        }
        let bytes = read_score(&files.blob(hash)?, MAX_BYTES)?;
        source(&bytes)
            .and_then(Song::compile)
            .map_err(|e| anyhow::anyhow!("乐谱 {}：{e}", change.path))?;
    }
    Ok(())
}

pub fn call(root: &Path, raw: Value) -> Result<String> {
    ensure!(raw.is_object(), "乐谱参数必须是对象");
    let create = raw.get("score").is_some();
    let update = raw.get("patch").is_some();
    ensure!(!(create && update), "score 与 patch 不能同时使用");
    let Input { path, score, patch } = serde_json::from_value(raw)?;
    ensure!(
        path.len() <= 512 && path.ends_with(".bmus"),
        "需要项目相对路径和 .bmus 扩展名"
    );
    document_path(&path)?;
    let file = safe_path(root, &path)?;
    if update {
        return patch::apply(root, &path, &file, patch.context("patch 不能为空")?);
    }
    let bytes = if create {
        let score = score.context("score 不能为空")?;
        let mut bytes = serde_json::to_vec(&score)?;
        bytes.push(b'\n');
        bytes
    } else {
        read_score(&file, MAX_BYTES)?
    };
    let song = Song::compile(source(&bytes)?)
        .map_err(|e| anyhow::anyhow!("{e}；用空对象调用 beaver_music_guide 查看范例与字段范围"))?;
    if create {
        let parent = file.parent().context("没有上级目录")?;
        fs::create_dir_all(parent)?;
        safe_path(root, &path)?;
        let mut temp = tempfile::Builder::new()
            .prefix(".beaver-write-")
            .tempfile_in(parent)?;
        temp.write_all(&bytes)?;
        temp.as_file().sync_all()?;
        temp.persist_noclobber(safe_path(root, &path)?)
            .map_err(|e| e.error)
            .context("无法创建乐谱，禁止覆盖已有文件")?;
    }
    Ok(json!({"ok":true,"created":create,"path":path,"revision":revision(&bytes),"bytes":bytes.len(),"bpm":song.bpm(),"bars":song.bar_count()}).to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{documents, media::Media, store::Store, task_actions};

    #[test]
    fn take_document_can_reopen_after_source_changes_but_not_accept_forged_records() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path().join("project");
        fs::create_dir(&root)?;
        let data = tmp.path().join("data");
        let mut store = Store::open(&data)?;
        let files = Files::new(data);
        store.put("project", "p", &json!({"path":root}))?;
        let mut session =
            beaver_music::Session::live(include_str!("../../../resources/music/rain.bmus"))?;
        session.render(&mut [[0.0; 2]; 27], |_| {});
        let text = session.snapshot()?;
        let path = "music/first.btake";
        assert!(documents::save_document(&mut store, &files, "p", path, "OggS", None).is_err());
        let task = documents::save_document(&mut store, &files, "p", path, &text, None)?;
        let doc = documents::read_document(&root, path)?;
        assert_eq!(doc["text"], text);
        let before = files.capture(&root)?;
        fs::write(
            root.join(path),
            text.replace("beaver.clock/1", "beaver.clock/0"),
        )?;
        assert!(check_changes(&files, &Files::changes(&before, &files.capture(&root)?)).is_err());
        fs::write(root.join(path), &text)?;
        task_actions::rollback(&mut store, &files, task["id"].as_str().unwrap(), vec![])?;
        assert!(!root.join(path).exists());
        Ok(())
    }

    #[tokio::test]
    async fn no_provider_create_reopen_edit_and_conflict() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path().join("project");
        fs::create_dir(&root)?;
        let path = "music/harbor.bmus";
        let score: Value =
            serde_json::from_str(include_str!("../../../resources/music/harbor.bmus"))?;
        let media = Media::new(root.clone(), "{}")?;
        let create = json!({"path":path,"score":score});
        for bad in ["../other.bmus", ".beaver/music.bmus", "other.wav"] {
            assert!(media
                .call(NAME, json!({"path":bad,"score":score}))
                .await
                .is_err());
        }
        let mut bad = create.clone();
        bad["score"]["sample"] = json!("a.wav");
        assert!(media.call(NAME, bad).await.is_err());
        assert!(!root.join(path).exists());
        let reply = media.call(NAME, create.clone()).await?;
        assert_eq!(serde_json::from_str::<Value>(&reply)?["bars"], 8);
        assert!(media.call(NAME, create).await.is_err());
        let initial = documents::read_document(&root, path)?;
        let revision = initial["revision"].as_str();
        let data = tmp.path().join("data");
        let mut store = Store::open(&data)?;
        let files = Files::new(data);
        store.put("project", "p", &json!({"path":root}))?;
        assert!(documents::save_document(&mut store, &files, "p", path, "{}", revision).is_err());
        let mut edited = score.clone();
        edited["bars"][1]["drums"] = json!("k...s...k...s...");
        let task =
            documents::save_document(&mut store, &files, "p", path, &edited.to_string(), revision)?;
        assert_eq!(task["baseline"][path], initial["revision"]);
        assert!(documents::save_document(
            &mut store,
            &files,
            "p",
            path,
            &score.to_string(),
            revision
        )
        .is_err());
        let reopened = Media::new(root.clone(), "{}")?;
        let check = reopened.call(NAME, json!({"path":path})).await?;
        assert_eq!(serde_json::from_str::<Value>(&check)?["created"], false);
        assert_eq!(
            serde_json::from_slice::<Value>(&fs::read(root.join(path))?)?,
            edited
        );
        task_actions::rollback(&mut store, &files, task["id"].as_str().unwrap(), vec![])?;
        assert_eq!(documents::read_document(&root, path)?, initial);
        Ok(())
    }

    #[test]
    fn task_merge_checks_the_captured_score_even_after_further_edits() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let files = Files::new(tmp.path().join("data"));
        let root = tmp.path().join("project");
        fs::create_dir(&root)?;
        let path = root.join("theme.bmus");
        let before = files.capture(&root)?;
        fs::write(&path, "OggS")?;
        let bad = files.capture(&root)?;
        fs::write(path, include_str!("../../../resources/music/harbor.bmus"))?;
        let valid = files.capture(&root)?;
        let error = check_changes(&files, &Files::changes(&before, &bad)).unwrap_err();
        assert!(error.to_string().contains("theme.bmus"));
        check_changes(&files, &Files::changes(&bad, &valid))?;
        check_changes(&files, &Files::changes(&bad, &before))?;
        Ok(())
    }
}
