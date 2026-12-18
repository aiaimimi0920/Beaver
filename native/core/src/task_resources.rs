use crate::files::{file_hash, list_files, safe_path, Files, Snapshot};
use anyhow::{bail, Context, Result};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    borrow::Cow,
    collections::{BTreeSet, HashMap},
    fs,
    io::Read,
    path::{Path, PathBuf},
};

fn workspace(files: &Files, task: &Value) -> Result<PathBuf> {
    files.resolve_workspace(
        task["id"].as_str().context("任务标识无效")?,
        Path::new(task["workspace"].as_str().context("任务工作副本无效")?),
    )
}

pub fn resources(files: &Files, task: &Value) -> Result<Value> {
    if task["workspacePrepared"] == false {
        return Ok(json!([]));
    }
    let workspace = workspace(files, task)?;
    let baseline = Snapshot::deserialize(&task["baseline"])?;
    let mut paths: Vec<(&str, &'static str)> = Vec::new();
    let mut positions = HashMap::new();
    fn add<'a>(
        paths: &mut Vec<(&'a str, &'static str)>,
        positions: &mut HashMap<&'a str, usize>,
        path: &'a str,
        origin: &'static str,
    ) {
        if let Some(&index) = positions.get(path) {
            paths[index].1 = origin;
        } else {
            positions.insert(path, paths.len());
            paths.push((path, origin));
        }
    }

    for item in task["references"].as_array().context("任务参考记录无效")? {
        add(
            &mut paths,
            &mut positions,
            item["path"].as_str().context("参考路径无效")?,
            "参考",
        );
    }
    for item in task["changes"].as_array().context("任务变更记录无效")? {
        add(
            &mut paths,
            &mut positions,
            item["path"].as_str().context("变更路径无效")?,
            "修改",
        );
    }
    let current: BTreeSet<String> = list_files(&workspace)?.into_iter().collect();
    for path in baseline.keys() {
        if !current.contains(path) {
            add(&mut paths, &mut positions, path, "删除");
        }
    }
    for path in &current {
        if !positions.contains_key(path.as_str())
            && file_hash(&safe_path(&workspace, path)?)?.as_ref() != baseline.get(path)
        {
            add(&mut paths, &mut positions, path, "修改");
        }
    }
    drop(positions);
    let mut result = Vec::new();
    for (path, origin) in paths {
        let exists = match fs::metadata(safe_path(&workspace, path)?) {
            Ok(metadata) => metadata.is_file(),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => false,
            Err(error) => return Err(error.into()),
        };
        result.push(json!({"path":path,"origin":origin,"exists":exists}));
    }
    Ok(Value::Array(result))
}

fn bytes(files: &Files, task: &Value, relative: &str) -> Result<Vec<u8>> {
    let workspace = workspace(files, task)?;
    let handle = fs::File::open(safe_path(&workspace, relative)?)?;
    if !handle.metadata()?.is_file() {
        bail!("资源不是文件");
    }
    if handle.metadata()?.len() > 512000 {
        bail!("文件超过 500 KB，请在工作副本中查看");
    }
    let mut bytes = Vec::new();
    handle.take(512001).read_to_end(&mut bytes)?;
    if bytes.len() > 512000 {
        bail!("文件超过 500 KB");
    }
    Ok(bytes)
}

pub(crate) fn decoded_text(bytes: &[u8]) -> Result<Cow<'_, str>> {
    let text = if bytes.starts_with(&[0xff, 0xfe, 0, 0]) || bytes.starts_with(&[0, 0, 0xfe, 0xff]) {
        bail!("暂不支持 UTF-32，请下载原始文件查看");
    } else if bytes.starts_with(&[0xff, 0xfe]) || bytes.starts_with(&[0xfe, 0xff]) {
        if bytes.len() % 2 != 0 {
            bail!("UTF-16 字节不完整，请下载原始文件查看");
        }
        let little = bytes[0] == 0xff;
        let units: Vec<u16> = bytes[2..]
            .chunks_exact(2)
            .map(|b| {
                if little {
                    u16::from_le_bytes([b[0], b[1]])
                } else {
                    u16::from_be_bytes([b[0], b[1]])
                }
            })
            .collect();
        Cow::Owned(String::from_utf16(&units).context("UTF-16 内容损坏，请下载原始文件查看")?)
    } else {
        match std::str::from_utf8(bytes) {
            Ok(text) => Cow::Borrowed(text),
            // Retain the existing error payload on the unsuccessful path.
            Err(_) => Cow::Owned(
                String::from_utf8(bytes.to_vec())
                    .context("无法识别文本编码，请下载原始文件查看")?,
            ),
        }
    };
    if text.contains('\0') {
        bail!("资源包含二进制数据，请下载原始文件查看");
    }
    Ok(match text {
        Cow::Borrowed(text) => Cow::Borrowed(text.strip_prefix('\u{feff}').unwrap_or(text)),
        Cow::Owned(mut text) => {
            if text.starts_with('\u{feff}') {
                text.drain(..'\u{feff}'.len_utf8());
            }
            Cow::Owned(text)
        }
    })
}

pub fn decode_text(bytes: &[u8]) -> Result<String> {
    Ok(decoded_text(bytes)?.into_owned())
}

pub fn text(files: &Files, task: &Value, relative: &str) -> Result<String> {
    let bytes = bytes(files, task, relative)?;
    if relative.ends_with(".bmus") {
        return Ok(crate::music_score::source(&bytes)?.to_owned());
    }
    decode_text(&bytes)
}

pub fn raw(files: &Files, task: &Value, relative: &str) -> Result<Value> {
    use base64::Engine;
    let bytes = bytes(files, task, relative)?;
    Ok(
        json!({"path":relative,"bytes":bytes.len(),"base64":base64::engine::general_purpose::STANDARD.encode(bytes)}),
    )
}

/// Unlike resourceText, this is a comparison of journaled changes. Neither
/// the workspace nor the current project is evidence of either revision.
pub fn music_comparison(files: &Files, task: &Value, relative: &str) -> Result<Value> {
    use crate::{documents::document_path, files::Change, music_score::frozen_source};
    use anyhow::ensure;
    ensure!(
        matches!(
            task["status"].as_str(),
            Some("completed" | "rolledBack" | "conflict")
        ),
        "需要已合入、已回退或合入冲突的任务"
    );
    document_path(relative)?;
    ensure!(
        relative.len() <= 512
            && relative.ends_with(".bmus")
            && !relative.contains(['\\', ':', '\0'])
            && !relative.split('/').any(str::is_empty),
        "需要项目内的 .bmus 乐谱路径"
    );
    let mut matches = task["changes"]
        .as_array()
        .context("任务变更记录无效")?
        .iter()
        .filter(|item| item["path"] == relative);
    let change = Change::deserialize(matches.next().context("该文件不在任务变更中")?)?;
    ensure!(matches.next().is_none(), "任务乐谱变更重复");
    let before = change.before.context("新增乐谱没有任务前版本")?;
    let after = change.after.context("删除乐谱没有任务后版本")?;
    ensure!(
        task["baseline"][relative] == before && before != after,
        "任务基线与乐谱变更不符"
    );
    let read = |hash: &str, label: &str| {
        frozen_source(files, hash).map_err(|e| anyhow::anyhow!("{label}乐谱无法核对：{e:#}"))
    };
    let original = read(&before, "任务前")?;
    let edited = read(&after, "任务后")?;
    Ok(json!({
        "id":task["id"], "projectId":task["projectId"], "path":relative,
        "before":{"revision":before, "text":original},
        "after":{"revision":after, "text":edited}
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn music_comparison_requires_a_single_recorded_change_and_two_valid_scores() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let files = Files::new(tmp.path().join("data"));
        let root = tmp.path().join("project");
        fs::create_dir(&root)?;
        let path = "song.bmus";
        fs::write(
            root.join(path),
            include_bytes!("../../../resources/music/rain.bmus"),
        )?;
        let first = files.capture(&root)?;
        fs::write(
            root.join(path),
            include_bytes!("../../../resources/music/harbor.bmus"),
        )?;
        let after = files.capture(&root)?;
        let task = json!({
            "id":"a","projectId":"p","status":"conflict","baseline":first,
            "changes":Files::changes(&first, &after)
        });
        let read = |value: &Value| music_comparison(&files, value, path);
        assert_eq!(read(&task)?["before"]["revision"], first[path]);
        for field in ["before", "after"] {
            let mut bad = task.clone();
            bad["changes"][0][field] = Value::Null;
            assert!(read(&bad).is_err());
        }
        let mut bad = task.clone();
        bad["changes"]
            .as_array_mut()
            .unwrap()
            .push(task["changes"][0].clone());
        assert!(read(&bad).unwrap_err().to_string().contains("重复"));
        bad = task.clone();
        bad["baseline"][path] = json!(after[path]);
        assert!(read(&bad).unwrap_err().to_string().contains("基线"));
        bad = task.clone();
        bad["status"] = json!("running");
        assert!(read(&bad).is_err());
        for invalid in [b"OggS".as_slice(), b"{}", &[255], &vec![b' '; 32769]] {
            fs::write(root.join(path), invalid)?;
            let snapshot = files.capture(&root)?;
            let mut bad = task.clone();
            bad["changes"] = json!(Files::changes(&first, &snapshot));
            assert!(read(&bad).unwrap_err().to_string().contains("任务后"));
        }
        Ok(())
    }

    #[test]
    fn known_encodings_are_lossless_and_unknown_bytes_remain_available() -> Result<()> {
        let expected = "日志：完成\n";
        for little in [true, false] {
            let mut bytes = if little {
                vec![0xff, 0xfe]
            } else {
                vec![0xfe, 0xff]
            };
            for unit in expected.encode_utf16() {
                bytes.extend(if little {
                    unit.to_le_bytes()
                } else {
                    unit.to_be_bytes()
                });
            }
            assert_eq!(decode_text(&bytes)?, expected);
        }
        assert_eq!(decode_text("\u{feff}正常".as_bytes())?, "正常");
        assert!(decode_text(&[0xff, 0xfe, 0x41]).is_err());
        assert!(decode_text(&[0xff]).is_err());
        let temp = tempfile::tempdir()?;
        fs::write(temp.path().join("unknown.log"), [0xff, 0x81])?;
        let files = Files::new(temp.path().join("data"));
        let task = json!({"id":"task","workspace":temp.path()});
        assert_eq!(raw(&files, &task, "unknown.log")?["base64"], "/4E=");
        assert!(raw(&files, &task, "../outside").is_err());
        Ok(())
    }
    #[test]
    fn live_changes_deletions_and_references_are_discoverable() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let workspace = temp.path().join("work");
        fs::create_dir(&workspace)?;
        fs::write(workspace.join("keep.md"), "unchanged")?;
        fs::write(workspace.join("gone.md"), "before")?;
        let files = Files::new(temp.path().join("data"));
        let baseline = files.capture(&workspace)?;
        fs::remove_file(workspace.join("gone.md"))?;
        fs::write(workspace.join("new.md"), "\u{feff}# 新资料")?;
        let mut task = json!({"id":"task","workspace":workspace,"baseline":baseline,"references":[{"path":"missing.png"}],"changes":[]});
        let items = resources(&files, &task)?;
        assert_eq!(
            items,
            json!([{"path":"missing.png","origin":"参考","exists":false},{"path":"gone.md","origin":"删除","exists":false},{"path":"new.md","origin":"修改","exists":true}])
        );
        assert_eq!(text(&files, &task, "new.md")?, "# 新资料");
        assert!(text(&files, &task, "../outside").is_err());
        fs::write(workspace.join("binary"), [0xff])?;
        assert!(text(&files, &task, "binary").is_err());
        fs::write(workspace.join("big.txt"), vec![b'a'; 512001])?;
        assert!(text(&files, &task, "big.txt").is_err());
        task["references"] = json!([{"path":"../outside"}]);
        assert!(resources(&files, &task).is_err());
        Ok(())
    }

    #[test]
    fn resource_catalog_keeps_origin_order_and_validates_entire_baseline() -> Result<()> {
        let temp = tempfile::tempdir()?;
        fs::write(temp.path().join("project.godot"), "config_version=5\n")?;
        let runtime = crate::project_storage::ProjectStore::initialize(temp.path(), "project-a")?
            .into_runtime();
        let files = runtime.files();
        let work = files.workspace("task-a")?;
        fs::create_dir(&work)?;
        for path in ["reported.md", "gone.md", "same-size.md", "ref.md"] {
            fs::write(work.join(path), "before")?;
        }
        let baseline = files.capture(&work)?;
        let changed = work.join("same-size.md");
        let time = fs::metadata(&changed)?.modified()?;
        fs::write(&changed, "after!")?;
        fs::File::options()
            .write(true)
            .open(&changed)?
            .set_times(fs::FileTimes::new().set_modified(time))?;
        fs::remove_file(work.join("gone.md"))?;
        fs::write(work.join("new.gd"), "extends Node\n")?;
        let mut task = json!({
            "id":"task-a", "workspace":files.workspace_location("task-a")?, "baseline":baseline,
            "references":[{"path":"ref.md"},{"path":"gone.md"},{"path":"reported.md"}],
            "changes":[{"path":"reported.md"},{"path":"reported.md"}],
        });
        assert_eq!(
            resources(&files, &task)?,
            json!([
                {"path":"ref.md","origin":"参考","exists":true},
                {"path":"gone.md","origin":"删除","exists":false},
                {"path":"reported.md","origin":"修改","exists":true},
                {"path":"new.gd","origin":"修改","exists":true},
                {"path":"same-size.md","origin":"修改","exists":true},
            ])
        );
        task["baseline"]["unrelated.md"] = Value::Null;
        task["changes"] = Value::Null;
        assert_eq!(
            resources(&files, &task).unwrap_err().to_string(),
            "invalid type: null, expected a string"
        );
        task["workspace"] = json!(".beaver/workspaces/another-task");
        assert_eq!(
            resources(&files, &task).unwrap_err().to_string(),
            "任务工作副本不属于当前项目或任务"
        );
        task["workspacePrepared"] = Value::Bool(false);
        assert_eq!(resources(&files, &task)?, json!([]));
        Ok(())
    }

    #[test]
    fn resource_text_keeps_byte_cap_before_decoding() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let work = temp.path().join("work");
        fs::create_dir(&work)?;
        let task = json!({"id":"task","workspace":work});
        let files = Files::new(temp.path().join("data"));
        let leaf = work.join("notes.txt");
        let at_limit = vec![b'x'; 512000];
        fs::write(&leaf, &at_limit)?;
        assert_eq!(text(&files, &task, "notes.txt")?.as_bytes(), at_limit);
        fs::write(&leaf, vec![0xff; 512001])?;
        let error = text(&files, &task, "notes.txt").unwrap_err();
        assert_eq!(error.to_string(), "文件超过 500 KB，请在工作副本中查看");
        Ok(())
    }

    #[test]
    fn validated_utf8_borrows_bytes_and_preserves_original_errors() -> Result<()> {
        let bytes = "宽屏 🌧\r\n".as_bytes().to_vec();
        let text = decoded_text(&bytes)?;
        assert!(matches!(&text, Cow::Borrowed(_)));
        assert_eq!(text.as_ptr(), bytes.as_ptr());
        assert_eq!(text.as_bytes(), bytes);
        let bom = "\u{feff}\u{feff}保留第二个 BOM\r\n".as_bytes().to_vec();
        let body = bom.strip_prefix(b"\xef\xbb\xbf").unwrap();
        let text = decoded_text(&bom)?;
        assert!(matches!(&text, Cow::Borrowed(_)));
        assert_eq!(text.as_ptr(), body.as_ptr());
        assert_eq!(text.as_bytes(), body);

        let malformed = [b'a', 0xff, b'z'];
        let error = decoded_text(&malformed).unwrap_err();
        assert_eq!(
            error
                .downcast_ref::<std::string::FromUtf8Error>()
                .unwrap()
                .as_bytes(),
            &malformed
        );
        assert!(error.to_string().contains("无法识别文本编码"));
        Ok(())
    }

    #[test]
    fn resource_catalog_keeps_exact_path_spelling_and_first_slot_after_overrides() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let workspace = temp.path().join("work");
        fs::create_dir(&workspace)?;
        fs::create_dir(workspace.join("generated"))?;
        fs::write(workspace.join("generated/asset.gd"), b"file")?;
        fs::write(workspace.join("generated/gone.gd"), b"gone")?;
        fs::write(workspace.join("same-size.gd"), b"before")?;
        let files = Files::new(temp.path().join("store"));
        let baseline = files.capture(&workspace)?;
        fs::remove_file(workspace.join("generated/gone.gd"))?;
        fs::write(workspace.join("same-size.gd"), b"after!")?;
        let alias = "generated/ASSET.gd";
        let alias_exists = workspace.join(alias).is_file();
        let mut task = json!({
            "id": "example-task",
            "workspace": workspace,
            "baseline": baseline,
            "references": [
                {"path":"generated/gone.gd"},
                {"path":"generated/asset.gd"},
                {"path":alias},
                {"path":"generated/gone.gd"}
            ],
            "changes": [
                {"path":"generated/asset.gd"},
                {"path":"generated/gone.gd"},
                {"path":"generated/asset.gd"}
            ]
        });
        assert_eq!(
            resources(&files, &task)?,
            json!([
                {"path":"generated/gone.gd","origin":"删除","exists":false},
                {"path":"generated/asset.gd","origin":"修改","exists":true},
                {"path":alias,"origin":"参考","exists":alias_exists},
                {"path":"same-size.gd","origin":"修改","exists":true}
            ])
        );
        task["references"].as_array_mut().unwrap().push(json!({
            "path": "generated\\asset.gd"
        }));
        assert_eq!(
            resources(&files, &task).unwrap_err().to_string(),
            "非法项目相对路径"
        );
        Ok(())
    }
}
