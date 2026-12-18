//! Verify every packed Beaver rule against the pre-import snapshot. Do not
//! assume the startup score is the only file selected by Godot's wildcard.
use super::{
    config, include_notices, pack, read_existing, verify_plugin, write_checked, Startup, SCENE,
};
use crate::{
    documents::document_path,
    export_bundle::{self, Record},
    files::{safe_path, Snapshot},
};
use anyhow::{ensure, Context, Result};
use beaver_music::{Session, Song, MAX_BYTES, MAX_TAKE_BYTES};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::File,
    io::{BufReader, Read, Seek, SeekFrom},
    path::Path,
};

const REPORT: &str = "BEAVER-MUSIC-RULES.json";
const MAX_FILES: usize = 1024;
const MAX_TOTAL: u64 = 16 * 1024 * 1024;

#[path = "music_provenance.rs"]
mod provenance;

#[derive(Debug, Default)]
struct Audit {
    rules: Vec<Record>,
    comparisons: BTreeMap<String, Value>,
}

pub(crate) struct Delivery {
    scene: Option<String>,
    rules: Snapshot,
}

fn rule(path: &str) -> bool {
    path.rsplit_once('.').is_some_and(|(_, ext)| {
        ext.eq_ignore_ascii_case("bmus") || ext.eq_ignore_ascii_case("btake")
    })
}

fn digest(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

impl Delivery {
    pub(crate) fn freeze(snapshot: &Snapshot) -> Self {
        let scene = snapshot.get(SCENE).cloned();
        let mut rules = Snapshot::new();
        if scene.is_some() {
            for (path, sha) in snapshot {
                if rule(path) {
                    rules.insert(path.clone(), sha.clone());
                }
            }
        }
        Self { scene, rules }
    }

    fn startup(&self, root: &Path) -> Result<Option<Startup>> {
        let scene = read_existing(root, SCENE)?;
        ensure!(
            scene.as_deref().map(digest) == self.scene,
            "导出期间音乐启动场景发生变化"
        );
        let Some(scene) = scene else { return Ok(None) };
        let music = Startup::parse(&scene)?;
        if let Some(sha) = &music.take_sha256 {
            ensure!(
                self.rules.get(&music.path) == Some(sha),
                "启动演奏记录已改变或缺失，请重新确认接入：{}",
                music.path
            );
        }
        Ok(Some(music))
    }

    /// Called only on the restored export snapshot, before Godot sees it.
    pub(crate) fn prepare(self, root: &Path, section: &str) -> Result<Self> {
        if let Some(music) = self.startup(root)?.filter(|m| m.take_sha256.is_some()) {
            let actual = Startup::from_project(root, &music.path, super::StartupMode::Take)?;
            ensure!(
                actual.take_sha256 == music.take_sha256,
                "启动演奏记录快照不符"
            );
            let name = "export_presets.cfg";
            let before = read_existing(root, name)?.context("没有找到导出预设")?;
            let after =
                config::presets(std::str::from_utf8(&before)?, Some((section, &music.path)))?;
            if before != after.as_bytes() {
                write_checked(root, name, Some(before), after.as_bytes())?;
            }
        }
        Ok(self)
    }

    pub(crate) fn capture(self, root: &Path, folder: &Path) -> Result<Vec<Record>> {
        let Some(music) = self.startup(root)? else {
            return export_bundle::capture(folder);
        };
        let startup = music.path;
        let expected = read_existing(root, &startup)?.context("启动音乐文件不存在")?;
        if music.take_sha256.is_some() {
            ensure!(expected.len() <= MAX_TAKE_BYTES, "启动演奏记录超过 256 KiB");
        } else {
            ensure!(expected.len() <= MAX_BYTES, "启动乐谱超过 32 KiB");
        }
        // Freeze container and plugin hashes before inspecting their contents.
        // The normal export verifier captures the entire directory again after
        // writing the manifest. A swap during the audit must fail that check.
        provenance::check_notes(std::str::from_utf8(super::NOTICES)?)?;
        include_notices(root, folder)?;
        let mut files = export_bundle::capture(folder)?;
        verify_plugin(&files)?;
        let sidecar = files.iter().any(|f| f.path == "Game.pck");
        let source = if sidecar { "Game.pck" } else { "Game.exe" };
        let mut reader = BufReader::new(File::open(safe_path(folder, source)?)?);
        let audit = self
            .audit(&mut reader, sidecar, &startup, &expected)
            .map_err(|e| anyhow::anyhow!("无法核对 {source} 中的音乐规则：{e:#}"))?;
        let report = serde_json::to_vec_pretty(&json!({
            "format":"beaver.music.inventory/1", "container":source, "startup":startup,
            "rules":audit.rules, "runtimeVerified":false,
            "provenance":{
                "rightsVerified":false,
                "noticesSha256":digest(super::NOTICES),
                "pluginSha256":digest(super::LIBRARY),
                "scores":audit.comparisons
            }
        }))?;
        write_checked(folder, REPORT, None, &report)?;
        files.push(Record {
            path: REPORT.into(),
            bytes: report.len() as u64,
            sha256: digest(&report),
        });
        files.sort_by(|a, b| a.path.cmp(&b.path));
        Ok(files)
    }

    fn audit(
        &self,
        reader: &mut (impl Read + Seek),
        sidecar: bool,
        startup: &str,
        expected: &[u8],
    ) -> Result<Audit> {
        let mut total = 0;
        let mut entries = BTreeMap::new();
        let mut seen = BTreeSet::new();
        pack::check(
            reader,
            sidecar,
            startup,
            expected,
            |key, at, size, flags| {
                if !rule(key) {
                    return Ok(());
                }
                let limit = if key.ends_with(".btake") {
                    MAX_TAKE_BYTES
                } else {
                    MAX_BYTES
                };
                ensure!(
                    key.len() <= 512
                        && !key.chars().any(char::is_control)
                        && document_path(key).is_ok()
                        && flags == 0
                        && size > 0
                        && size <= limit as u64,
                    "音乐规则路径、长度或标志无效：{key}"
                );
                total += size;
                ensure!(
                    entries.len() < MAX_FILES && total <= MAX_TOTAL,
                    "包内音乐规则超过 1024 份或 16 MiB"
                );
                ensure!(seen.insert(key.to_lowercase()), "重复的音乐规则：{key}");
                ensure!(
                    self.rules.contains_key(key),
                    "音乐规则不在导出快照中：{key}"
                );
                entries.insert(key.to_owned(), (at, size));
                Ok(())
            },
        )?;
        let mut audit = Audit::default();
        let catalog = provenance::Catalog::load()?;
        for (path, (at, size)) in entries {
            reader.seek(SeekFrom::Start(at))?;
            let mut raw = vec![0; size as usize];
            reader.read_exact(&mut raw)?;
            let sha256 = digest(&raw);
            ensure!(self.rules[&path] == sha256, "与导出快照不符：{path}");
            let text = std::str::from_utf8(&raw).with_context(|| format!("不是 UTF-8：{path}"))?;
            let take = path.ends_with(".btake");
            if take {
                Session::replay(text).with_context(|| format!("演奏记录无效：{path}"))?;
            } else {
                Song::compile(text).with_context(|| format!("乐谱无效：{path}"))?;
            }
            audit
                .comparisons
                .insert(path.clone(), catalog.compare(text, take)?);
            audit.rules.push(Record {
                path,
                bytes: size,
                sha256,
            });
        }
        Ok(audit)
    }
}

#[cfg(test)]
#[path = "music_delivery_tests.rs"]
mod tests;
