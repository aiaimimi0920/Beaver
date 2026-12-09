use crate::files::{file_hash, safe_path};
use anyhow::{bail, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashSet},
    fs,
    io::Read,
    path::Path,
};

#[derive(Deserialize, Serialize, PartialEq, Debug)]
pub struct Record {
    pub path: String,
    pub bytes: u64,
    pub sha256: String,
}

pub fn capture(root: &Path) -> Result<Vec<Record>> {
    fn visit(root: &Path, prefix: &str, out: &mut Vec<Record>) -> Result<()> {
        let directory = if prefix.is_empty() {
            root.to_path_buf()
        } else {
            safe_path(root, prefix)?
        };
        for entry in fs::read_dir(directory)? {
            let entry = entry?;
            let name = entry
                .file_name()
                .into_string()
                .map_err(|_| anyhow::anyhow!("导出文件名不是 UTF-8"))?;
            let relative = if prefix.is_empty() {
                name
            } else {
                format!("{prefix}/{name}")
            };
            let path = safe_path(root, &relative)?;
            let metadata = fs::symlink_metadata(&path)?;
            if metadata.is_dir() {
                visit(root, &relative, out)?;
            } else if metadata.is_file() {
                if ["export-manifest.json", "export.log"].contains(&relative.as_str()) {
                    continue;
                }
                out.push(Record {
                    path: relative,
                    bytes: metadata.len(),
                    sha256: file_hash(&path)?.context("导出文件在读取时消失")?,
                });
                if out.len() > 100000 {
                    bail!("导出文件数量超出限制");
                }
            } else {
                bail!("导出包包含不支持的文件类型");
            }
        }
        Ok(())
    }
    let root = fs::canonicalize(root)?;
    let mut files = Vec::new();
    visit(&root, "", &mut files)?;
    files.sort_by(|a, b| a.path.cmp(&b.path));
    Ok(files)
}

#[derive(Deserialize)]
struct Manifest {
    version: u8,
    entry: String,
    platform: String,
    files: Vec<Record>,
    #[serde(default)]
    validation: Value,
}

// Validate redundant v2 metadata only after the original inventory and entry
// checks. This small view scans the same bounded JSON bytes, not the files again.
fn check_legacy_entry_digest(bytes: &[u8], expected: &str) -> Result<()> {
    #[derive(Deserialize)]
    struct LegacyEntry {
        #[serde(default, deserialize_with = "present_digest")]
        sha256: Option<[u8; 64]>,
    }

    fn present_digest<'de, D: serde::Deserializer<'de>>(
        source: D,
    ) -> Result<Option<[u8; 64]>, D::Error> {
        struct DigestVisitor;
        impl serde::de::Visitor<'_> for DigestVisitor {
            type Value = Option<[u8; 64]>;

            fn expecting(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
                out.write_str("a 64-character SHA-256 string")
            }

            fn visit_str<E: serde::de::Error>(self, text: &str) -> Result<Self::Value, E> {
                text.as_bytes()
                    .try_into()
                    .map(Some)
                    .map_err(|_| E::invalid_length(text.len(), &self))
            }
        }
        source.deserialize_str(DigestVisitor)
    }

    let legacy: LegacyEntry =
        serde_json::from_slice(bytes).context("导出清单中的入口摘要格式无效")?;
    if legacy
        .sha256
        .is_some_and(|digest| !digest.eq_ignore_ascii_case(expected.as_bytes()))
    {
        bail!("导出清单中的入口摘要与文件清单不一致");
    }
    Ok(())
}

pub fn verify(directory: &Path) -> Result<Value> {
    let root = fs::canonicalize(directory)?;
    let mut bytes = Vec::new();
    fs::File::open(safe_path(&root, "export-manifest.json")?)?
        .take(32 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() > 32 * 1024 * 1024 {
        bail!("导出清单过大");
    }
    let manifest: Manifest =
        serde_json::from_slice(&bytes).context("不是完整的 v2 导出清单，请重新导出")?;
    if manifest.version != 2
        || manifest.files.is_empty()
        || manifest.files.len() > 100000
        || !["Windows Desktop", "Linux", "macOS"].contains(&manifest.platform.as_str())
    {
        bail!("导出清单版本或目标平台无效");
    }
    let mut declared = HashSet::new();
    for record in &manifest.files {
        safe_path(&root, &record.path)?;
        let key = if cfg!(windows) {
            record.path.to_lowercase()
        } else {
            record.path.clone()
        };
        if !declared.insert(key) {
            bail!("导出清单包含重复路径");
        }
        if record.sha256.len() != 64
            || !record
                .sha256
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            bail!("导出摘要格式无效");
        }
    }
    let entry_record = manifest
        .files
        .iter()
        .find(|file| file.path == manifest.entry)
        .context("入口程序未包含在完整性清单中")?;
    let actual = capture(&root)?;
    let expected: BTreeMap<_, _> = manifest
        .files
        .iter()
        .map(|file| (&file.path, file))
        .collect();
    if actual.len() != expected.len() {
        bail!("导出文件数量发生变化，请恢复完整目录或重新导出");
    }
    for file in &actual {
        if expected.get(&file.path).copied() != Some(file) {
            bail!("导出文件缺失或内容改变：{}", file.path);
        }
    }
    let mut entry = fs::File::open(safe_path(&root, &manifest.entry)?)?;
    let mut magic = [0u8; 4];
    entry.read_exact(&mut magic)?;
    let valid = match manifest.platform.as_str() {
        "Windows Desktop" => magic[..2] == *b"MZ",
        "Linux" => magic == *b"\x7fELF",
        _ => magic == *b"PK\x03\x04",
    };
    if !valid || entry.metadata()?.len() < 1024 {
        bail!("入口文件不是有效的目标平台程序或归档");
    }
    check_legacy_entry_digest(&bytes, &entry_record.sha256)?;
    Ok(
        json!({"path":root,"entry":manifest.entry,"files":actual.len(),"bytes":actual.iter().map(|f|f.bytes).sum::<u64>(),"reportedValidation":manifest.validation}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn complete_bundle_rejects_missing_modified_extra_and_undeclared_entry() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let mut exe = vec![0u8; 2048];
        exe[..2].copy_from_slice(b"MZ");
        fs::write(root.join("Game.exe"), exe)?;
        fs::write(root.join("Game.pck"), "assets")?;
        let manifest = json!({"version":2,"entry":"Game.exe","platform":"Windows Desktop","files":capture(root)?});
        let write = |value: &Value| fs::write(root.join("export-manifest.json"), value.to_string());
        write(&manifest)?;
        assert_eq!(verify(root)?["files"], 2);
        fs::write(root.join("export.log"), "ignored build log")?;
        assert!(verify(root).is_ok());
        fs::write(root.join("Game.pck"), "changed")?;
        assert!(verify(root).is_err());
        fs::write(root.join("Game.pck"), "assets")?;
        fs::write(root.join("extra.dll"), "extra")?;
        assert!(verify(root).is_err());
        fs::remove_file(root.join("extra.dll"))?;
        let mut wrong = manifest.clone();
        wrong["entry"] = json!("../escape.exe");
        write(&wrong)?;
        assert!(verify(root).is_err());
        write(&manifest)?;
        fs::remove_file(root.join("Game.pck"))?;
        assert!(verify(root).is_err());
        Ok(())
    }

    #[test]
    fn complete_bundle_checks_the_optional_legacy_entry_digest() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let mut exe = vec![0u8; 2048];
        exe[..2].copy_from_slice(b"MZ");
        fs::write(root.join("Game.exe"), exe)?;
        fs::write(root.join("Game.pck"), b"pack")?;
        let files = capture(root)?;
        let manifest = json!({
            "version": 2, "entry": "Game.exe", "platform": "Windows Desktop", "files": files
        });
        let path = root.join("export-manifest.json");
        let write = |value: &Value| -> Result<()> {
            fs::write(&path, serde_json::to_vec(value)?)?;
            Ok(())
        };

        write(&manifest)?;
        let expected = verify(root)?;
        let digest = &files[0].sha256;
        for correct in [digest.clone(), digest.to_ascii_uppercase()] {
            let mut value = manifest.clone();
            value["sha256"] = json!(correct);
            write(&value)?;
            assert_eq!(verify(root)?, expected);
        }
        for bad in [
            json!("0".repeat(64)),
            json!("not a hash"),
            json!(7),
            json!({ "digest": digest }),
            Value::Null,
        ] {
            let mut value = manifest.clone();
            value["sha256"] = bad;
            write(&value)?;
            assert!(verify(root).is_err());
        }
        let raw = manifest.to_string();
        fs::write(
            &path,
            format!(
                "{},\"sha256\":\"{digest}\",\"sha256\":\"{digest}\"}}",
                raw.strip_suffix('}').unwrap()
            ),
        )?;
        assert!(verify(root).is_err());
        // Even malformed optional metadata must not replace the useful failure
        // for a missing or changed game file.
        let mut value = manifest;
        value["sha256"] = Value::Null;
        write(&value)?;
        fs::write(root.join("Game.pck"), b"Pack")?;
        let error = verify(root).unwrap_err().to_string();
        assert!(error.contains("导出文件缺失或内容改变：Game.pck"));
        Ok(())
    }
}
