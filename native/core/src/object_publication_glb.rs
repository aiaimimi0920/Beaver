//! Bounded structural checks and standard manifest extraction for GLB 2.0.
use super::model_document::Document;
use crate::{files::linked, project_runtime::ProjectRuntime};
use anyhow::{ensure, Context, Result};
use std::{
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    path::Path,
};

const JSON_LIMIT: u64 = 16 * 1024 * 1024;
const CHUNK_LIMIT: usize = 1024;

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

fn manifest(
    file: &mut File,
    length: u64,
    check: impl FnOnce(&[u8]) -> Result<()>,
) -> Result<Option<Document>> {
    // Still check the container layout for large manifests; don't allocate or parse them here.
    if length > JSON_LIMIT {
        return Ok(None);
    }
    let mut json = vec![0; length as usize];
    file.read_exact(&mut json).context("JSON 区块不完整")?;
    check(&json)?;
    let document: Document = serde_json::from_slice(&json).context("JSON 区块无法解析")?;
    ensure!(
        document
            .version()
            .and_then(|version| version.split_once('.'))
            .is_some_and(|(major, minor)| major == "2"
                && !minor.is_empty()
                && minor.bytes().all(|b| b.is_ascii_digit())),
        "JSON 区块的资源版本不是 glTF 2.x"
    );
    Ok(Some(document))
}

pub(crate) fn inspect_checked(
    path: &Path,
    check: impl FnOnce(&[u8]) -> Result<()>,
) -> Result<Option<Document>> {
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
    let document = manifest(&mut file, json_len, check)?;
    let expected_bin = match &document {
        Some(document) => document.binary_buffer_length()?,
        None => None,
    };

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
    Ok(document)
}

pub(super) fn read_model(runtime: &ProjectRuntime, hash: &str) -> Result<Option<Document>> {
    inspect_checked(&runtime.files().blob(hash)?, |_| Ok(()))
}
