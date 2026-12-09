use crate::files::{file_hash, list_files, safe_path, Snapshot};
use anyhow::{Context, Result};
use std::{fs, path::Path};

/// Normalize only changed text sources with a recognized BOM. Invalid input is
/// preserved and blocks merge; binaries and unchanged legacy files are untouched.
pub fn normalize(root: &Path, baseline: &Snapshot) -> Result<Vec<String>> {
    let mut normalized = Vec::new();
    for relative in list_files(root)? {
        let ext = Path::new(&relative)
            .extension()
            .and_then(|v| v.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        if !crate::code_structure::is_source(&relative)
            && ![
                "gd", "tscn", "tres", "godot", "cfg", "md", "json", "toml", "yaml", "yml",
            ]
            .contains(&ext.as_str())
        {
            continue;
        }
        let path = safe_path(root, &relative)?;
        if file_hash(&path)?.as_ref() == baseline.get(&relative) {
            continue;
        }
        let bytes = fs::read(&path)?;
        let text = crate::task_resources::decoded_text(&bytes)
            .with_context(|| format!("源文件编码无效：{relative}"))?;
        if text.as_bytes() != bytes {
            fs::write(&path, text.as_bytes())?;
            normalized.push(relative);
        }
    }
    Ok(normalized)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sources_normalize_without_touching_binary_or_invalid_bytes() -> Result<()> {
        let dir = tempfile::tempdir()?;
        fs::write(dir.path().join("main.tscn"), "\u{feff}[gd_scene]\n")?;
        fs::write(dir.path().join("audio.wav"), [0xff, 0xfe, 0])?;
        assert_eq!(normalize(dir.path(), &Snapshot::new())?, vec!["main.tscn"]);
        assert_eq!(fs::read(dir.path().join("main.tscn"))?, b"[gd_scene]\n");
        assert_eq!(fs::read(dir.path().join("audio.wav"))?, vec![0xff, 0xfe, 0]);
        fs::write(
            dir.path().join("shader.gdshader"),
            "\u{feff}shader_type spatial;\n",
        )?;
        assert_eq!(
            normalize(dir.path(), &Snapshot::new())?,
            vec!["shader.gdshader"]
        );
        assert_eq!(
            fs::read(dir.path().join("shader.gdshader"))?,
            b"shader_type spatial;\n"
        );
        fs::write(dir.path().join("bad.gd"), [0xff])?;
        assert!(normalize(dir.path(), &Snapshot::new()).is_err());
        assert_eq!(fs::read(dir.path().join("bad.gd"))?, vec![0xff]);
        Ok(())
    }

    #[test]
    fn normalization_keeps_utf8_line_endings_and_only_rewrites_required_files() -> Result<()> {
        use std::time::{Duration, UNIX_EPOCH};

        let dir = tempfile::tempdir()?;
        let root = dir.path();
        let utf8 = root.join("01-scene.tscn");
        let content = "[gd_scene format=3]\r\n\r\n; 世界 🎨\r\n";
        fs::write(&utf8, content)?;
        fs::File::options().write(true).open(&utf8)?.set_times(
            fs::FileTimes::new().set_modified(UNIX_EPOCH + Duration::from_secs(1600000000)),
        )?;
        let modified = fs::metadata(&utf8)?.modified()?;
        let unchanged = root.join("02-historical.gd");
        let invalid = [0xff, 0x81];
        fs::write(&unchanged, invalid)?;
        let baseline =
            Snapshot::from([("02-historical.gd".into(), file_hash(&unchanged)?.unwrap())]);

        // UTF-16LE has a file BOM, an extra decoded BOM, and surrogate pairs.
        let utf16 = root.join("03-material.tres");
        let material = "[gd_resource type=\"Resource\"]\r\n; 🦫";
        let mut raw = [0xff, 0xfe].to_vec();
        for ch in format!("\u{feff}{material}").encode_utf16() {
            raw.extend_from_slice(&ch.to_le_bytes());
        }
        fs::write(&utf16, raw)?;
        assert_eq!(normalize(root, &baseline)?, vec!["03-material.tres"]);
        assert_eq!(fs::read_to_string(utf16)?, material);
        assert_eq!(fs::read(&utf8)?, content.as_bytes());
        assert_eq!(fs::metadata(utf8)?.modified()?, modified);
        assert_eq!(fs::read(unchanged)?, invalid);
        assert!(normalize(root, &baseline)?.is_empty());
        Ok(())
    }
}
