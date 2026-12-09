//! Bounded structural checks on newly authored GLB 2.0 deliverables.
use super::Preview;
use crate::{files::linked, project_runtime::ProjectRuntime};
use anyhow::{anyhow, ensure, Context, Result};
use serde::Deserialize;
use std::{
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    path::Path,
};

const JSON_LIMIT: u64 = 16 * 1024 * 1024;
const CHUNK_LIMIT: usize = 1024;

#[derive(Deserialize)]
struct Document {
    asset: Asset,
    #[serde(default)]
    buffers: Vec<Buffer>,
}

#[derive(Deserialize)]
struct Asset {
    version: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Buffer {
    uri: Option<String>,
    byte_length: u64,
}

fn word(file: &mut File) -> Result<[u8; 4]> {
    let mut bytes = [0; 4];
    file.read_exact(&mut bytes)
        .context("文件头或区块头不完整")?;
    Ok(bytes)
}

fn chunk(file: &mut File, start: u64, total: u64) -> Result<([u8; 4], u64, u64)> {
    ensure!(start + 8 <= total, "区块头不完整");
    let length = u64::from(u32::from_le_bytes(word(file)?));
    let kind = word(file)?;
    let end = start + 8 + length;
    ensure!(length % 4 == 0 && end <= total, "区块长度不对或内容被截断");
    Ok((kind, length, end))
}

fn embedded_bytes(file: &mut File, length: u64) -> Result<Option<u64>> {
    // Still check the container layout for large manifests; don't allocate or parse them here.
    if length > JSON_LIMIT {
        return Ok(None);
    }
    let mut json = vec![0; length as usize];
    file.read_exact(&mut json).context("JSON 区块不完整")?;
    let document: Document = serde_json::from_slice(&json).context("JSON 区块无法解析")?;
    ensure!(
        document
            .asset
            .version
            .split_once('.')
            .is_some_and(|(major, minor)| major == "2"
                && !minor.is_empty()
                && minor.bytes().all(|b| b.is_ascii_digit())),
        "JSON 区块的资源版本不是 glTF 2.x"
    );
    let length = document
        .buffers
        .first()
        .filter(|buffer| buffer.uri.is_none())
        .map(|buffer| buffer.byte_length);
    ensure!(length != Some(0), "内嵌缓冲的声明长度不能为零");
    Ok(length)
}

fn inspect(path: &Path) -> Result<()> {
    let metadata = fs::symlink_metadata(path).context("候选模型文件不可读")?;
    ensure!(
        metadata.is_file() && !linked(&metadata),
        "候选模型不是普通文件"
    );
    let total = metadata.len();
    let mut file = File::open(path).context("无法读取候选模型")?;
    ensure!(&word(&mut file)? == b"glTF", "不是 GLB 文件");
    ensure!(
        u32::from_le_bytes(word(&mut file)?) == 2,
        "GLB 容器版本不是 2"
    );
    ensure!(
        u64::from(u32::from_le_bytes(word(&mut file)?)) == total,
        "文件长度与 GLB 文件头不符"
    );
    let (kind, json_len, mut cursor) = chunk(&mut file, 12, total)?;
    ensure!(&kind == b"JSON" && json_len > 0, "首个区块不是非空 JSON");
    let expected_bin = embedded_bytes(&mut file, json_len)?;

    let mut bin_len = None;
    let mut index = 1;
    while cursor < total {
        ensure!(index < CHUNK_LIMIT, "GLB 区块数量超过检查上限");
        // Check every extent, but skip binary data and unrecognized payload types.
        file.seek(SeekFrom::Start(cursor))?;
        let (kind, length, end) = chunk(&mut file, cursor, total)?;
        match &kind {
            b"JSON" => anyhow::bail!("GLB 文件含有重复 JSON 区块"),
            b"BIN\0" => {
                ensure!(index == 1, "BIN 区块重复或不在 JSON 区块之后");
                bin_len = Some(length);
            }
            _ => {}
        }
        cursor = end;
        index += 1;
    }
    if let Some(expected) = expected_bin {
        ensure!(
            bin_len.is_some_and(|actual| (expected..=expected.saturating_add(3)).contains(&actual)),
            "内嵌缓冲声明为 {expected} 字节，实际 BIN 区块缺失或长度不符"
        );
    }
    Ok(())
}

pub(super) fn check(runtime: &ProjectRuntime, preview: &Preview) -> Result<()> {
    for model in &preview.paths {
        let Some(hash) = &model.after else { continue };
        if model.before == model.after
            || !Path::new(&model.path)
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("glb"))
        {
            continue;
        }
        inspect(&runtime.files().blob(hash)?).map_err(|error| {
            anyhow!(
                "OBJECT_PUBLICATION_GLB_INVALID: {}。请重新导出 GLB 2.0 并更新候选：{error:#}",
                model.path
            )
        })?;
    }
    Ok(())
}
