//! Small, conservative changes to standard Godot 4 project and preset files.
use crate::godot_bundle::{preset_label, preset_syntax};
use anyhow::{ensure, Context, Result};

const START: &str = r#"BeaverMusic="*res://addons/beaver_music/startup.tscn""#;

pub(super) fn autoload(config: &str) -> Result<String> {
    let newline = if config.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut section = "";
    let mut insertion = None;
    let mut installed = false;
    let mut offset = 0;
    let mut version = false;
    for raw in config.split_inclusive('\n') {
        let line = preset_syntax(raw);
        offset += raw.len();
        if line.starts_with('[') {
            section = line;
            if line == "[autoload]" {
                ensure!(insertion.is_none(), "项目包含重复的 autoload 段");
                insertion = Some(offset);
            }
        } else if let Some((key, value)) = line.split_once('=') {
            let key = key.trim().trim_matches('"');
            if section.is_empty() && key == "config_version" {
                version = value.trim() == "5";
            }
            if key == "autoload/BeaverMusic" || (section == "[autoload]" && key == "BeaverMusic") {
                ensure!(
                    !installed && line == START,
                    "BeaverMusic 自动加载名称已被占用"
                );
                installed = true;
            }
        }
    }
    ensure!(version, "仅支持 Godot 4 的 config_version=5 项目");
    let mut result = config.to_owned();
    if !installed {
        if let Some(at) = insertion {
            let prefix = if config[..at].ends_with('\n') {
                ""
            } else {
                newline
            };
            result.insert_str(at, &format!("{prefix}{START}{newline}"));
        } else {
            result.push_str(&format!("{newline}[autoload]{newline}{START}{newline}"));
        }
    }
    Ok(result)
}

// A take is added only in the private export copy, never to the user's presets.
pub(super) fn presets(config: &str, take: Option<(&str, &str)>) -> Result<String> {
    let include = take.map_or("*.bmus", |(_, path)| path);
    let mut matched = false;
    let newline = if config.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut result = String::new();
    let mut groups = config.split_inclusive('\n').peekable();
    while let Some(header) = groups.next() {
        result.push_str(header);
        let Some(number) = preset_syntax(header)
            .strip_prefix("[preset.")
            .and_then(|s| s.strip_suffix(']'))
        else {
            continue;
        };
        if number.parse::<u32>().is_err() {
            continue;
        }
        let mut lines = Vec::new();
        let mut windows = false;
        let mut filter = None;
        while let Some(raw) = groups.next_if(|line| !preset_syntax(line).starts_with('[')) {
            let line = preset_syntax(raw);
            if let Some((key, value)) = line.split_once('=') {
                match key.trim() {
                    "platform" => {
                        windows = preset_label(value).as_deref() == Some("Windows Desktop")
                    }
                    "include_filter" => {
                        ensure!(filter.is_none(), "导出预设包含重复的 include_filter");
                        filter = Some((lines.len(), value.trim()));
                    }
                    _ => {}
                }
            }
            lines.push(raw);
        }
        if windows && take.is_none_or(|(target, _)| target == preset_syntax(header)) {
            ensure!(take.is_none() || !matched, "启动演奏的导出预设重复");
            matched = true;
            if let Some((index, literal)) = filter {
                let existing: String =
                    serde_json::from_str(literal).context("无法安全修改导出过滤器")?;
                if !existing.split(',').any(|item| item.trim() == include) {
                    let separator = if existing.is_empty() { "" } else { "," };
                    let replacement =
                        serde_json::to_string(&format!("{existing}{separator}{include}"))?;
                    for (i, line) in lines.into_iter().enumerate() {
                        if i == index {
                            result.push_str(&line.replacen(literal, &replacement, 1));
                        } else {
                            result.push_str(line);
                        }
                    }
                    continue;
                }
            } else {
                result.push_str(&format!(
                    "include_filter={}{newline}",
                    serde_json::to_string(include)?
                ));
            }
        }
        for line in lines {
            result.push_str(line);
        }
    }
    ensure!(
        take.is_none() || matched,
        "启动演奏需要 Windows Desktop 导出预设"
    );
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn config_updates_preserve_other_bindings_and_platforms() -> Result<()> {
        let base = "config_version=5\r\n[autoload]\r\nUser=\"*res://other.gd\"\r\n";
        let next = autoload(base)?;
        assert!(next.contains(&format!("[autoload]\r\n{START}\r\nUser=")));
        assert_eq!(autoload(&next)?, next);
        assert!(autoload(&base.replace("User=", "BeaverMusic=")).is_err());
        assert!(autoload(&format!("{base}[autoload]\n")).is_err());
        let cfg = "[preset.0]\nplatform=\"Linux\"\ninclude_filter=\"\"\n[preset.1]\nplatform=\"Windows Desktop\"\ninclude_filter=\"foo/*\" ; keep\n[preset.1.options]\nkey=42\n";
        let changed = presets(cfg, None)?;
        assert_eq!(changed, cfg.replace("foo/*", "foo/*,*.bmus"));
        assert_eq!(presets(&changed, None)?, changed);
        let cfg = format!("{cfg}[preset.2]\nplatform=\"Windows Desktop\"\n");
        let take = Some(("[preset.1]", "music/夜 航.btake"));
        let edited = presets(&cfg, take)?;
        assert_eq!(edited, cfg.replace("foo/*", "foo/*,music/夜 航.btake"));
        assert_eq!(presets(&edited, take)?, edited);
        assert!(presets(&cfg, Some(("[preset.0]", "test.btake"))).is_err());
        assert!(presets(&format!("{cfg}{cfg}"), take).is_err());
        Ok(())
    }
}
