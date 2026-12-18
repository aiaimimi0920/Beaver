//! Read-only verification of unencrypted Godot 4 Windows packs. Layout reference:
//! godotengine/godot core/io/file_access_pack.cpp (PackedSourcePCK, v2-v4).
use anyhow::{ensure, Context, Result};
use std::{
    fs::File,
    io::{BufReader, Read, Seek, SeekFrom},
    path::Path,
};

fn word(reader: &mut impl Read) -> Result<u32> {
    let mut bytes = [0; 4];
    reader.read_exact(&mut bytes)?;
    Ok(u32::from_le_bytes(bytes))
}

fn wide(reader: &mut impl Read) -> Result<u64> {
    let mut bytes = [0; 8];
    reader.read_exact(&mut bytes)?;
    Ok(u64::from_le_bytes(bytes))
}

fn advance(a: u64, b: u64) -> Result<u64> {
    a.checked_add(b).context("PCK 偏移溢出")
}

pub(super) fn check(
    reader: &mut (impl Read + Seek),
    sidecar: bool,
    path: &str,
    expected: &[u8],
    mut entry: impl FnMut(&str, u64, u64, u32) -> Result<()>,
) -> Result<()> {
    let size = reader.seek(SeekFrom::End(0))?;
    let magic = u32::from_le_bytes(*b"GDPC");
    let (start, end) = if sidecar {
        (0, size)
    } else {
        let end = reader.seek(SeekFrom::End(-12))?;
        let length = wide(reader)?;
        ensure!(word(reader)? == magic, "未找到内嵌 PCK 尾标记");
        (end.checked_sub(length).context("内嵌 PCK 长度无效")?, end)
    };
    reader.seek(SeekFrom::Start(start))?;
    ensure!(word(reader)? == magic, "PCK 头无效");
    let version = word(reader)?;
    ensure!(
        (2..=4).contains(&version) && word(reader)? == 4,
        "不支持的 Godot PCK 版本"
    );
    reader.seek(SeekFrom::Current(8))?;
    let flags = word(reader)?;
    ensure!(flags & !2 == 0, "暂不支持加密、稀疏或未知 PCK");
    let relative = version >= 3 || flags & 2 != 0;
    let base = advance(wide(reader)?, if relative { start } else { 0 })?;
    let directory = if version >= 3 {
        advance(start, wide(reader)?)?
    } else {
        advance(start, 96)?
    };
    ensure!(
        directory < end && base >= start && base < end,
        "PCK 目录或数据区越界"
    );
    reader.seek(SeekFrom::Start(directory))?;
    let mut dir = reader.take((end - directory).min(64 * 1024 * 1024));
    let count = word(&mut dir)?;
    ensure!(count <= 500_000, "PCK 文件数超过核对上限");
    let mut name = [0; 4096];
    let mut found = None;
    for _ in 0..count {
        let length = word(&mut dir)? as usize;
        ensure!((1..=name.len()).contains(&length), "PCK 路径长度无效");
        dir.read_exact(&mut name[..length])?;
        let key = std::str::from_utf8(&name[..length])?.trim_end_matches('\0');
        let offset = wide(&mut dir)?;
        let bytes = wide(&mut dir)?;
        dir.read_exact(&mut [0; 16])?;
        let flags = word(&mut dir)?;
        let key = key.strip_prefix("res://").unwrap_or(key);
        ensure!(
            !key.contains(['\0', '\\', ':'])
                && !key.split('/').any(|p| matches!(p, "" | "." | "..")),
            "PCK 资源路径无效"
        );
        let location = advance(base, offset)?;
        ensure!(advance(location, bytes)? <= end, "PCK 资源位置越界");
        entry(key, location, bytes, flags)?;
        if key == path {
            ensure!(
                found.is_none() && bytes == expected.len() as u64 && flags == 0,
                "启动音乐文件重复、长度不符或不可读取：{path}"
            );
            found = Some(location);
        }
    }
    let at = found.with_context(|| {
        format!("包中没有启动音乐文件 {path}；请检查 include_filter 和 exclude_filter")
    })?;
    reader.seek(SeekFrom::Start(at))?;
    let mut actual = vec![0; expected.len()];
    reader.read_exact(&mut actual)?;
    ensure!(actual == expected, "导出音乐文件与项目快照不符：{path}");
    Ok(())
}

/// Strict inventory for the fixed blank-project contract only. This is not a
/// ban on unrelated assets in users' existing games or a runtime I/O trace.
pub fn contract_inventory(
    folder: &Path,
    path: &str,
    expected: &[u8],
    extra: Option<(&str, &[u8])>,
) -> Result<Vec<crate::export_bundle::Record>> {
    use sha2::{Digest, Sha256};
    use std::collections::BTreeMap;
    let sidecar = folder.join("Game.pck").try_exists()?;
    let mut reader = BufReader::new(File::open(folder.join(if sidecar {
        "Game.pck"
    } else {
        "Game.exe"
    }))?);
    let mut entries = BTreeMap::new();
    check(
        &mut reader,
        sidecar,
        path,
        expected,
        |key, at, size, flags| {
            let limit = if key == path && key.ends_with(".btake") {
                beaver_music::MAX_TAKE_BYTES
            } else {
                65536
            };
            ensure!(
                flags == 0 && size <= limit as u64 && entries.len() < 32,
                "无法审计 PCK 条目：{key}"
            );
            ensure!(
                entries.insert(key.to_string(), (at, size)).is_none(),
                "重复 PCK 路径"
            );
            Ok(())
        },
    )?;
    if let Some((other, _)) = extra {
        ensure!(
            other != path && entries.contains_key(other),
            "第二首谱未入包"
        );
    }
    // The score probe also preloads burst.gd. The opening-take probe
    // remains standalone; never accept half of the script/remap pair.
    let burst = entries.contains_key("burst.gdc");
    ensure!(
        burst == entries.contains_key("burst.gd.remap") && (!burst || path.ends_with(".bmus")),
        "探针压力脚本与重映射不匹配"
    );
    let mut records = Vec::new();
    for (key, (at, size)) in entries {
        reader.seek(SeekFrom::Start(at))?;
        let mut bytes = vec![0; size as usize];
        reader.read_exact(&mut bytes)?;
        ensure!(
            contract_entry(&key, &bytes, path, burst)
                || extra.is_some_and(|(other, raw)| key == other
                    && raw == bytes
                    && contract_entry(&key, &bytes, other, burst)),
            "探针出现未认可的内容：{key}"
        );
        records.push(crate::export_bundle::Record {
            path: key,
            bytes: size,
            sha256: format!("{:x}", Sha256::digest(&bytes)),
        });
    }
    Ok(records)
}

fn contract_entry(key: &str, bytes: &[u8], path: &str, burst: bool) -> bool {
    match key {
        take if take == path && path.ends_with(".btake") => {
            std::str::from_utf8(bytes).is_ok_and(|s| beaver_music::Session::replay(s).is_ok())
        }
        score if score == path => {
            std::str::from_utf8(bytes).is_ok_and(|s| beaver_music::Song::compile(s).is_ok())
        }
        "addons/beaver_music/beaver_music.gdextension" => bytes == super::MANIFEST,
        ".godot/extension_list.cfg" => std::str::from_utf8(bytes)
            .is_ok_and(|s| s.trim() == "res://addons/beaver_music/beaver_music.gdextension"),
        ".godot/global_script_class_cache.cfg" => bytes == b"list=[]\n",
        ".godot/uid_cache.bin" => {
            bytes.len() <= 1024 && bytes.starts_with(&[3 + u8::from(burst), 0, 0, 0])
        }
        "project.binary" => bytes.starts_with(b"ECFG") && bytes.len() <= 2048,
        "addons/beaver_music/player.gdc" | "probe.gdc" | "burst.gdc" => bytes.starts_with(b"GDSC"),
        "probe.gd.remap"
        | "burst.gd.remap"
        | "main.tscn.remap"
        | "addons/beaver_music/player.gd.remap"
        | "addons/beaver_music/startup.tscn.remap" => {
            bytes.starts_with(b"[remap]")
                && bytes.len() <= 256
                && std::str::from_utf8(bytes).is_ok()
        }
        scene
            if scene.starts_with(".godot/exported/")
                && (scene.ends_with("-main.scn") || scene.ends_with("-startup.scn")) =>
        {
            bytes.starts_with(b"RSRC") && bytes.len() <= 4096
        }
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn pack_requires_exact_music_bytes_and_valid_directory_offsets() -> Result<()> {
        let mut bytes = Vec::new();
        let name = b"res://main.bmus\0";
        for word in [u32::from_le_bytes(*b"GDPC"), 2, 4, 4, 0, 2] {
            bytes.extend(word.to_le_bytes());
        }
        bytes.extend(160_u64.to_le_bytes());
        bytes.resize(96, 0);
        bytes.extend(1_u32.to_le_bytes());
        bytes.extend((name.len() as u32).to_le_bytes());
        bytes.extend(name);
        bytes.extend(0_u64.to_le_bytes());
        bytes.extend(3_u64.to_le_bytes());
        bytes.resize(160, 0);
        bytes.extend(b"abc");
        let read = |b: &[u8], path: &str| {
            check(&mut Cursor::new(b), true, path, b"abc", |_, _, _, _| Ok(()))
        };
        read(&bytes, "main.bmus")?;
        assert!(read(&bytes, "missing.bmus").is_err());
        for len in 0..bytes.len() {
            assert!(read(&bytes[..len], "main.bmus").is_err());
        }
        bytes[161] = 0;
        assert!(read(&bytes, "main.bmus").is_err());
        bytes[120..128].fill(255);
        assert!(read(&bytes, "main.bmus").is_err());
        Ok(())
    }

    #[test]
    fn contract_rejects_an_unrecognized_or_disguised_resource() {
        for key in [
            "music/song.bmus",
            "other.bmus",
            "test.wav",
            "probe.gdc",
            "burst.gdc",
            "burst.gd.remap",
            "main.tscn.remap",
            "project.binary",
        ] {
            assert!(!contract_entry(key, b"OggS", "music/song.bmus", true));
        }
        assert!(!contract_entry(
            "extra.gdc",
            b"GDSC",
            "music/song.bmus",
            true
        ));
        assert!(!contract_entry(
            ".godot/uid_cache.bin",
            &[4, 0, 0, 0],
            "music/opening.btake",
            false
        ));
    }
}
