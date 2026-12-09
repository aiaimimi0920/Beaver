use crate::files::{checked_asset_metadata, excluded_snapshot_name, linked};
use anyhow::{bail, Result};
use std::{fs, io::ErrorKind, path::Path};

pub(super) fn check_stage(
    stage: &str,
    code: i32,
    text: &str,
    log: &Path,
    frozen: Option<&Path>,
) -> Result<()> {
    if code != 0 || text.contains("SCRIPT ERROR") || text.contains("ERROR:") {
        let lines: Vec<_> = text
            .lines()
            .filter(|line| {
                line.contains("ERROR") || line.contains("WARNING") || line.contains(" at:")
            })
            .take(12)
            .collect();
        let hint = frozen
            .and_then(|root| frozen_missing_reference(root, &lines))
            .unwrap_or_default();
        let relevant = lines.join("\n").chars().take(2000).collect::<String>();
        bail!(
            "{stage}失败（退出码 {code}），未通过交付验证；日志：{}\n{relevant}{hint}",
            log.display(),
        );
    }
    Ok(())
}

fn missing_resource(line: &str) -> Option<&str> {
    let line = line.trim();
    let path = if let Some(path) = line.strip_prefix("ERROR: Failed loading resource: res://") {
        path.strip_suffix('.')?
    } else {
        let (path, kind) = line
            .strip_prefix("ERROR: Resource file not found: res://")?
            .rsplit_once(" (expected type: ")?;
        let kind = kind.strip_suffix(')')?;
        if !kind
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
        {
            return None;
        }
        path
    };
    // Don't reinterpret a quoted, altered, or overly long diagnostic as a path.
    if path.len() > 300
        || path.trim() != path
        || path
            .chars()
            .any(|c| c.is_control() || matches!(c, '"' | '\'' | '\u{fffd}'))
    {
        return None;
    }
    Some(path)
}

fn frozen_missing_reference(root: &Path, lines: &[&str]) -> Option<String> {
    let metadata = fs::symlink_metadata(root).ok()?;
    if !metadata.is_dir() || linked(&metadata) {
        return None;
    }
    for path in lines.iter().filter_map(|line| missing_resource(line)) {
        let Some((directory, _)) = path.rsplit_once('/') else {
            continue;
        };
        let Some(reserved) = directory
            .split('/')
            .find(|part| excluded_snapshot_name(part))
        else {
            continue;
        };
        // Cache-only and internal directory names need a different diagnosis.
        // This advice is for ordinary authored names that collide with output names.
        if !matches!(reserved, "target" | "release" | "exports") {
            continue;
        }
        // Only metadata in the temporary execution copy. Never inspect the
        // user's source tree or assume the named asset exists there.
        let missing = checked_asset_metadata(root, path)
            .err()
            .is_some_and(|error| {
                error
                    .downcast_ref::<std::io::Error>()
                    .is_some_and(|error| error.kind() == ErrorKind::NotFound)
            });
        if missing {
            return Some(format!(
                "\n冻结副本缺少 res://{path}；目录“{reserved}”会被 Beaver 的快照规则排除。\
                 如果这是要发布的资源，请移到普通目录并更新 Godot 引用后重新导出。"
            ));
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    const IMPORT: &str = "ERROR: Failed loading resource: res://assets/target/reticle.svg.";
    const RUNTIME: &str =
        "ERROR: Resource file not found: res://models/exports/shape.tscn (expected type: PackedScene)";

    #[test]
    fn frozen_failure_keeps_the_engine_diagnostic_and_adds_one_rename_hint() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let log = dir.path().join("import.log");
        let text = [
            IMPORT,
            "   at: _load (core/io/resource_loader.cpp:343)",
            RUNTIME,
        ]
        .join("\n");
        let original = check_stage("导入", 0, &text, &log, None)
            .unwrap_err()
            .to_string();
        assert!(original.contains(IMPORT) && original.contains(RUNTIME));
        let frozen = check_stage("导入", 0, &text, &log, Some(dir.path()))
            .unwrap_err()
            .to_string();
        assert!(frozen.starts_with(&original));
        assert_eq!(frozen.matches("快照规则").count(), 1);
        assert!(frozen.contains("目录“target”") && frozen.contains("更新 Godot 引用"));
        let runtime = check_stage("导出", 1, RUNTIME, &log, Some(dir.path()))
            .unwrap_err()
            .to_string();
        assert!(runtime.contains("目录“exports”"));
        assert!(!log.exists()); // Formatting doesn't write logs or stage files.
        Ok(())
    }

    #[test]
    fn hint_requires_an_absent_safe_path_with_a_recognized_export_name() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let root = dir.path();
        fs::create_dir_all(root.join("assets/target"))?;
        fs::write(root.join("assets/target/reticle.svg"), "present fixture")?;
        let long = format!(
            "ERROR: Failed loading resource: res://assets/target/{}.svg.",
            "a".repeat(320)
        );
        for text in [
            IMPORT,
            "ERROR: Failed loading resource: res://assets/ordinary/reticle.svg.",
            "ERROR: Failed loading resource: res://.godot/imported/reticle.res.",
            "ERROR: Failed loading resource: res://assets/target/\"reticle.svg\".",
            "ERROR: Failed loading resource: res://assets/target\\reticle.svg.",
            "ERROR: Failed loading resource: res://assets/target//reticle.svg.",
            "ERROR: Unknown resource problem: res://assets/target/unknown.svg.",
            "WARNING: Failed loading resource: res://assets/target/unknown.svg.",
            "ERROR: Resource file not found: res://assets/target/unknown.svg (expected type: incomplete",
            &long,
        ] {
            let log = root.join("export.log");
            let expected = check_stage("导出", 1, text, &log, None)
                .unwrap_err()
                .to_string();
            let actual = check_stage("导出", 1, text, &log, Some(root))
                .unwrap_err()
                .to_string();
            assert_eq!(actual, expected, "{text}");
        }
        assert!(check_stage("导入", 0, "WARNING: test", root, Some(root)).is_ok());
        assert!(frozen_missing_reference(&root.join("unknown-root"), &[IMPORT]).is_none());
        Ok(())
    }
}
