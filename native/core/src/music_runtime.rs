//! Explicit installation into an isolated task copy, never directly into a live project.
use crate::{
    documents,
    export_bundle::Record,
    files::{safe_path, Files},
    store::Store,
};
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    fs,
    io::{Read, Write},
    path::Path,
};

#[path = "music_runtime_config.rs"]
mod config;
#[path = "music_delivery.rs"]
mod delivery;
#[path = "music_pack.rs"]
mod pack;
#[path = "music_startup.rs"]
mod startup;
pub(crate) use delivery::Delivery;
pub use pack::contract_inventory;
use startup::Startup;
pub use startup::StartupMode;
#[cfg(test)]
#[path = "music_runtime_tests.rs"]
mod tests;

pub const NAME: &str = "beaver_music_install";
const DLL: &str = "addons/beaver_music/beaver_music_godot.dll";
const PLAYER: &str = "addons/beaver_music/player.gd";
const EXTENSION: &str = "addons/beaver_music/beaver_music.gdextension";
const SCENE: &str = "addons/beaver_music/startup.tscn";
const LIBRARY: &[u8] = include_bytes!("../../../output/music-addon/embedded.bin");
const NOTICES: &[u8] = include_bytes!("../../../output/music-addon/embedded-notices.txt");
const NOTICE_NAME: &str = "BEAVER-MUSIC-NOTICES.txt";
const SCRIPT: &[u8] = include_bytes!("../../../resources/music/godot/player.gd");
const MANIFEST: &[u8] = include_bytes!("../../../resources/music/godot/beaver_music.gdextension");

pub fn definition() -> Value {
    json!({
        "name": NAME,
        "description":"Install Beaver's local Godot 4.4+ Windows x86_64 runtime into the task copy and set the existing .bmus as the startup score. Adds an autoload and adjusts existing Windows export includes. Only when game integration is requested. For v2 performance.bindings call BeaverMusic.dispatch(signal_name, value) with 0..1 from gameplay; returns cue attack or input frame, -1 rejects the whole action. For impact cues only, use BeaverMusic.strike(event, force, pan) instead of trigger for variable hits: linear force (0,1], pan offset [-1,1], returns attack frame or -1. Also available: request_state(&\"tension\" or &\"explore\"), pickup(), beat(frame,bar,index,mode), trigger(event), set_intensity(0.0..1.0), section_changed(section,frame). Only with performance.mixer: set_mix(group, value) for music, ambience or effects (0..1), false on rejection. Verify in game; installation alone is not proof.",
        "inputSchema":{"type":"object","additionalProperties":false,"required":["path"],
            "properties":{"path":{"type":"string","maxLength":512,"description":"Project-relative startup score, e.g. music/harbor.bmus"}}}
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    path: String,
}

pub(crate) fn call(root: &Path, raw: Value) -> Result<String> {
    ensure!(raw.is_object(), "缺少乐谱路径");
    let Input { path } = serde_json::from_value(raw)?;
    let changed = install(root, &path)?;
    Ok(json!({"ok":true,"path":path,"changed":changed,"autoload":"BeaverMusic","platform":"windows.x86_64","runtimeVerified":false}).to_string())
}

pub fn attach(
    store: &mut Store,
    files: &Files,
    id: &str,
    path: &str,
    revision: &str,
) -> Result<Value> {
    attach_with_upgrade(store, files, id, path, revision, false)
}

pub fn attach_with_upgrade(
    store: &mut Store,
    files: &Files,
    id: &str,
    path: &str,
    revision: &str,
    upgrade: bool,
) -> Result<Value> {
    attach_startup(
        store,
        files,
        id,
        path,
        revision,
        StartupMode::Score,
        upgrade,
    )
}

pub fn attach_startup(
    store: &mut Store,
    files: &Files,
    id: &str,
    path: &str,
    revision: &str,
    mode: StartupMode,
    upgrade: bool,
) -> Result<Value> {
    ensure!(
        revision.len() == 64 && revision.bytes().all(|b| b.is_ascii_hexdigit()),
        "音乐资料版本无效"
    );
    mode.check(path)?;
    let action = match mode {
        StartupMode::Score => "接入游戏配乐",
        StartupMode::Take => "接入开场演奏",
    };
    documents::edit_project(
        store,
        files,
        id,
        path,
        Some(revision),
        action,
        |workspace| {
            let source = Startup::from_project(workspace, path, mode)?;
            if let Some(hash) = &source.take_sha256 {
                ensure!(hash == revision, "演奏记录与确认的版本不符");
            }
            install_checked(workspace, source, upgrade)?;
            Ok(())
        },
    )
}

fn read_existing(root: &Path, relative: &str) -> Result<Option<Vec<u8>>> {
    let path = safe_path(root, relative)?;
    if !path.try_exists()? {
        return Ok(None);
    }
    let mut bytes = Vec::new();
    const LIMIT: u64 = 4 * 1024 * 1024;
    let file = fs::File::open(path)?;
    ensure!(file.metadata()?.is_file(), "不是普通文件：{relative}");
    file.take(LIMIT + 1).read_to_end(&mut bytes)?;
    ensure!(bytes.len() as u64 <= LIMIT, "文件过大：{relative}");
    Ok(Some(bytes))
}

fn install(root: &Path, path: &str) -> Result<Vec<String>> {
    install_checked(
        root,
        Startup::from_project(root, path, StartupMode::Score)?,
        false,
    )
}

// Exact matched pairs from successful Windows x64 host contracts. Never execute
// an old DLL to ask its version, or trust a version supplied by a project.
fn known_pair(dll: &[u8], script: &[u8]) -> bool {
    use sha2::{Digest, Sha256};
    let hash = |data: &[u8]| format!("{:x}", Sha256::digest(data));
    match hash(script).as_str() {
        "d4328f300ed60f9aea57af34b676ad3595dcaa9c26587ede92b079f8b666dbde" => matches!(
            hash(dll).as_str(),
            "ba06db770cb54aa26b274e928405d761c71eea5e108409d268b9a9f53014e7bb"
                | "742f962cde0f6eff358d978137848429c4123c948ccec8acc0f954aa35858145"
        ),
        "85d72ac3f58ee0d52a4c93dd18f1820ba29df2d56d75867c1f22f75ac02d41cb" => matches!(
            hash(dll).as_str(),
            "a66442448144114416bd4bfe6d9f1ac67db51a57edf714bfeaaae872d1fcadde"
                | "d8d3f232836c8e0db6457c659a91ba43bf3a527634304d659bbf62d91d41e51d"
                | "ba06db770cb54aa26b274e928405d761c71eea5e108409d268b9a9f53014e7bb"
        ),
        "3d97d2da643f2369c99cde97e1b9d16aa0dcd1f121405fe63745ca854c4bc6ac" => {
            hash(dll) == "4fb3058add6811263b9797ef7cb2ab44a15820241ca31ec671afb6cf0dad4b12"
        }
        "2cb105fc460f8c5fe8ef8252e2b83540f283f7e2ff7f57113b543abf085be40b" => {
            hash(dll) == "c3c633370de542a08ff02e1e41994c8752a3d7b28fcd71fab062ce9da0770c39"
        }
        "f307b0bb42b930a4f3b9147aeb388466a7dfafc4de4ccc822fae5cc7e731b9ac" => matches!(
            hash(dll).as_str(),
            "c235faa31894c66f3da998b50aa1e6d16a50fc7f6d22594ac487f66fe826919e"
                | "5df1631ca8867ef8d7070bd6290c819ca0ba64509c629aec2674d3c13ab2f407"
        ),
        "567556fc73034270321132b3693e4c53df5823955412180054e4bcd8a53833cb" => {
            hash(dll) == "259f8ab665d80e6879ffb8910141de7c3d221fed6a00cabe2ae391b5b7464174"
        }
        "1b676240b4befe014dafd6f5ce5e92b6c12b2aef28792044b0e294aad2181ef9" => {
            hash(dll) == "98a478458e7a95bb27c49e37d58e54205f897d2a5115d29ad5d626616307fe77"
        }
        "e6712edbded787cfd02d9891041c52dd5609226d9c568d6a12f5f678131c4567" => matches!(
            hash(dll).as_str(),
            "929194fd4cb3b59f3784340e443e3e61477ab65414743e7614dfb12605b19916"
                | "7317eaaf0f69c34bd8651b13fe884e61555d4441dcc8d3e561b6966baa676238"
                | "9db4637e573c0494956bfeee0bb089b61c05906d3e4f94517554f719b2c3be39"
        ),
        "041a1f684f9425d0311a754df6e234205b5e5be5c2c94b7ced71ed610edecb42" => matches!(
            hash(dll).as_str(),
            "645301d8d437a34da36a94223b5f3fa8a09ff7d6d2aefa5b90b425429f5cfa0f"
                | "a1b7c8948b6a1a132289bbb60c0fabc8dfb807ea548a3c00eb7c9aebe2f23c36"
                | "fb6f6f248bd817e1a705a3c450fc37b0e9d5554fa4e51f520b0507373aa02b31"
        ),
        "4d55dc0f74f1d9420f9b20a5c10425ae1226daa5871c681bad31a61dfc53743f" => {
            hash(dll) == "6727ccf9212cb4ee3b85c92b4a032818b176f0731c73c72bfc7beb4648d94ab6"
        }
        _ => false,
    }
}

fn install_checked(root: &Path, source: Startup, upgrade: bool) -> Result<Vec<String>> {
    ensure!(
        !LIBRARY.is_empty(),
        "本构建未内嵌游戏音乐运行库，请先运行 npm run build:music 并重建 Beaver"
    );
    let project = read_existing(root, "project.godot")?.context("没有找到 project.godot")?;
    let autoload = config::autoload(std::str::from_utf8(&project)?)?;
    let startup = source.scene()?;
    let mut plan = vec![];
    let upgrading = if upgrade {
        let dll = read_existing(root, DLL)?.context("没有可升级的音乐运行库")?;
        let script = read_existing(root, PLAYER)?.context("旧版播放器缺失")?;
        ensure!(
            known_pair(&dll, &script)
                && read_existing(root, EXTENSION)?.as_deref() == Some(MANIFEST)
                && read_existing(root, SCENE)?.is_some(),
            "仅支持已核验的完整旧版音乐插件；不覆盖未知文件"
        );
        Some((dll, script))
    } else {
        None
    };
    let resources: [(&str, &[u8]); 4] = [
        (DLL, LIBRARY),
        (PLAYER, SCRIPT),
        (EXTENSION, MANIFEST),
        (SCENE, startup.as_bytes()),
    ];
    for (name, data) in resources {
        let current = read_existing(root, name)?;
        if let Some(old) = &current {
            if old == data {
                continue;
            }
            if name == SCENE {
                Startup::parse(old)?;
            } else {
                ensure!(
                    upgrading
                        .as_ref()
                        .is_some_and(|(dll, script)| (name == DLL && dll == old)
                            || (name == PLAYER && script == old)),
                    "运行库文件已存在且内容不同，请先核对：{name}"
                );
            }
        }
        plan.push((name, current, data.to_vec()));
    }
    if source.take_sha256.is_none() {
        if let Some(before) = read_existing(root, "export_presets.cfg")? {
            let after = config::presets(std::str::from_utf8(&before)?, None)?;
            if before != after.as_bytes() {
                plan.push(("export_presets.cfg", Some(before), after.into_bytes()));
            }
        }
    }
    if project != autoload.as_bytes() {
        plan.push(("project.godot", Some(project), autoload.into_bytes()));
    }
    let mut changed = Vec::new();
    for (name, original, data) in plan {
        write_checked(root, name, original, &data)?;
        changed.push(name.to_string());
    }
    Ok(changed)
}

fn write_checked(root: &Path, name: &str, original: Option<Vec<u8>>, data: &[u8]) -> Result<()> {
    let file = safe_path(root, name)?;
    let parent = file.parent().context("安装路径无效")?;
    fs::create_dir_all(parent)?;
    let mut staged = tempfile::Builder::new()
        .prefix(".beaver-write-")
        .tempfile_in(parent)?;
    staged.write_all(data)?;
    staged.as_file().sync_all()?;
    ensure!(
        read_existing(root, name)? == original,
        "安装期间文件发生变化：{name}"
    );
    if original.is_some() {
        staged.persist(&file).map_err(|e| e.error)?;
    } else {
        staged.persist_noclobber(&file).map_err(|e| e.error)?;
    }
    Ok(())
}

/// Windows first-scan class registration may crash at editor shutdown
/// (godotengine/godot#111645). Seed Godot's derived list before startup.
/// Never add third-party extensions or include this cache in a snapshot.
pub(crate) fn prepare_host(root: &Path) -> Result<()> {
    const LIST: &str = ".godot/extension_list.cfg";
    let installed = read_existing(root, EXTENSION)?;
    if installed.is_none() && !root.join(LIST).try_exists()? {
        return Ok(());
    }
    let existing = read_existing(root, LIST)?;
    let text = std::str::from_utf8(existing.as_deref().unwrap_or_default())?;
    let entry = format!("res://{EXTENSION}");
    let listed = text.lines().any(|line| line.trim() == entry);
    let mut next = text.to_owned();
    if let Some(manifest) = installed {
        ensure!(
            manifest == MANIFEST
                && !LIBRARY.is_empty()
                && read_existing(root, DLL)?.as_deref() == Some(LIBRARY)
                && read_existing(root, PLAYER)?.as_deref() == Some(SCRIPT),
            "Beaver 音乐运行库与当前构建不一致，拒绝加载；请核对插件版本"
        );
        if listed {
            return Ok(());
        }
        if !text.is_empty() && !text.ends_with('\n') {
            next.push('\n');
        }
        next.push_str(&entry);
        next.push('\n');
    } else if listed {
        // After journal rollback, keep unrelated plugins and remove only our stale entry.
        next = text
            .split_inclusive('\n')
            .filter(|line| line.trim() != entry)
            .collect();
    } else {
        return Ok(());
    }
    write_checked(root, LIST, existing, next.as_bytes())
}

fn include_notices(root: &Path, folder: &Path) -> Result<()> {
    if read_existing(root, SCENE)?.is_none() {
        return Ok(());
    }
    use sha2::{Digest, Sha256};
    let expected = format!("{:x}", Sha256::digest(LIBRARY));
    ensure!(
        !LIBRARY.is_empty()
            && read_existing(root, DLL)?.as_deref() == Some(LIBRARY)
            && std::str::from_utf8(NOTICES)?
                .lines()
                .next()
                .is_some_and(|s| s.ends_with(&expected)),
        "缺少匹配的 Beaver 音乐运行库或许可清单"
    );
    write_checked(folder, NOTICE_NAME, None, NOTICES)
}

fn verify_plugin(files: &[Record]) -> Result<()> {
    use sha2::{Digest, Sha256};
    let matches = |name: &str, data: &[u8]| {
        let sha = format!("{:x}", Sha256::digest(data));
        !data.is_empty() && files.iter().any(|f| f.path == name && f.sha256 == sha)
    };
    ensure!(
        matches(NOTICE_NAME, NOTICES),
        "导出未携带匹配的音乐许可声明"
    );
    ensure!(
        matches("beaver_music_godot.dll", LIBRARY),
        "导出未携带匹配的 Beaver 音乐运行库；仅支持 Windows x86_64"
    );
    Ok(())
}
