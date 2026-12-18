//! A live score follows subsequent edits. A published take is opt-in and
//! pinned to the exact self-contained performance the user confirmed.
use crate::documents;
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use std::path::Path;

pub(super) const SCENE_HEADER: &str = r#"[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://addons/beaver_music/player.gd" id="1"]

[node name="BeaverMusic" type="AudioStreamPlayer"]
script = ExtResource("1")
score_path = "#;

#[derive(Clone, Copy, Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum StartupMode {
    #[default]
    Score,
    Take,
}

impl StartupMode {
    pub(super) fn check(self, path: &str) -> Result<()> {
        documents::document_path(path)?;
        ensure!(
            path.len() <= 512
                && !path.chars().any(char::is_control)
                && !path.contains(['\\', ':', '"'])
                && !path.split('/').any(str::is_empty),
            "需要项目内的音乐路径"
        );
        match self {
            Self::Score => ensure!(path.ends_with(".bmus"), "动态配乐需要 .bmus 路径"),
            Self::Take => ensure!(
                path.ends_with(".btake")
                    && path.trim() == path
                    && !path.contains([',', '*', '?', '[', ']']),
                "固定演奏需要 .btake 路径，不能包含逗号、通配符、方括号或首尾空白"
            ),
        }
        Ok(())
    }
}

pub(super) struct Startup {
    pub path: String,
    pub take_sha256: Option<String>,
}

impl Startup {
    pub fn from_project(root: &Path, path: &str, mode: StartupMode) -> Result<Self> {
        mode.check(path)?;
        // read_document validates takes with Session::replay before returning
        // a digest of those same bytes. Score drafts additionally need compilation.
        let doc = documents::read_document(root, path)?;
        let take_sha256 = match mode {
            StartupMode::Score => {
                beaver_music::Song::compile(doc["text"].as_str().context("乐谱文本无效")?)?;
                None
            }
            StartupMode::Take => Some(doc["revision"].as_str().context("记录版本无效")?.into()),
        };
        Ok(Self {
            path: path.into(),
            take_sha256,
        })
    }

    pub fn scene(&self) -> Result<String> {
        let resource = serde_json::to_string(&format!("res://{}", self.path))?;
        let mut scene = format!("{SCENE_HEADER}{resource}\n");
        if let Some(sha) = &self.take_sha256 {
            scene.push_str(&format!("take_sha256 = \"{sha}\"\n"));
        }
        Ok(scene)
    }

    pub fn parse(raw: &[u8]) -> Result<Self> {
        let scene = std::str::from_utf8(raw)?;
        let mut lines = scene
            .strip_prefix(SCENE_HEADER)
            .context("已有音乐启动场景被修改，拒绝覆盖")?
            .lines();
        let resource: String = serde_json::from_str(lines.next().context("缺少启动路径")?)?;
        let path = resource
            .strip_prefix("res://")
            .context("启动音乐不是项目资源")?;
        let take_sha256 = if let Some(line) = lines.next() {
            StartupMode::Take.check(path)?;
            let sha = line
                .strip_prefix("take_sha256 = \"")
                .and_then(|s| s.strip_suffix('"'))
                .context("启动演奏版本无效")?;
            ensure!(
                sha.len() == 64
                    && sha
                        .bytes()
                        .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase()),
                "启动演奏摘要无效"
            );
            Some(sha.to_owned())
        } else {
            StartupMode::Score.check(path)?;
            None
        };
        let binding = Self {
            path: path.into(),
            take_sha256,
        };
        ensure!(
            binding.scene()? == scene,
            "已有音乐启动场景被修改，拒绝覆盖"
        );
        Ok(binding)
    }
}
