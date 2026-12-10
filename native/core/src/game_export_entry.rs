//! Optional launch-path advice for an already authorized frozen export.
use crate::{
    files::{Files, Snapshot},
    game_export::Target,
    godot_bundle::preset_syntax,
    object_version_manifest::valid_asset_path,
};
use sha2::{Digest, Sha256};
use std::{fs::File, io::Read, path::Path};

const SETTINGS_LIMIT: u64 = 256 * 1024;
const MAIN_SCENE: &str = "run/main_scene";

fn frozen_settings(files: &Files, snapshot: &Snapshot) -> Option<String> {
    let hash = snapshot.get("project.godot")?;
    let file = File::open(files.blob(hash).ok()?).ok()?;
    let metadata = file.metadata().ok()?;
    if !metadata.is_file() || metadata.len() > SETTINGS_LIMIT {
        return None;
    }
    let mut data = Vec::new();
    file.take(SETTINGS_LIMIT + 1).read_to_end(&mut data).ok()?;
    if data.len() as u64 > SETTINGS_LIMIT || format!("{:x}", Sha256::digest(&data)) != *hash {
        return None;
    }
    String::from_utf8(data).ok()
}

fn plain_path(value: &str) -> Option<&str> {
    literal_scene_path(value.strip_prefix("\"res://")?.strip_suffix('"')?)
}

fn literal_scene_path(path: &str) -> Option<&str> {
    let ext = Path::new(path).extension()?.to_str()?;
    (path.len() <= 240
        && path
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'/' | b'.' | b'-' | b'_' | b' '))
        && valid_asset_path(path)
        && ["tscn", "scn"]
            .iter()
            .any(|name| name.eq_ignore_ascii_case(ext)))
    .then_some(path)
}

fn explicit_root_entry(config: &str) -> Option<&str> {
    let mut lines = config
        .lines()
        .map(preset_syntax)
        .filter(|line| !line.is_empty());
    let (name, value) = lines.next()?.split_once('=')?;
    if name.trim() != "config_version" || value.trim() != "5" {
        return None;
    }
    let mut seen_application = false;
    let mut in_application = false;
    let mut entry = None;
    for line in lines {
        if line.starts_with('[') {
            let section = line.strip_prefix('[')?.strip_suffix(']')?;
            in_application = section == "application";
            if section == "editor_plugins" || section.starts_with("application/") {
                return None;
            }
            if in_application {
                if seen_application {
                    return None;
                }
                seen_application = true;
            }
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            if in_application {
                return None;
            }
            continue;
        };
        let key = key.trim();
        let direct = key == MAIN_SCENE;
        if key.starts_with("application/run/main_scene")
            || key.starts_with("application/config/project_settings_override")
            || (in_application
                && (key.starts_with("run/main_scene.")
                    || key.starts_with("config/project_settings_override")
                    || key.starts_with("run/main_loop_type")))
        {
            return None;
        }
        if direct {
            if !in_application || entry.is_some() {
                return None;
            }
            entry = Some(plain_path(value.trim())?);
        }
    }
    entry
}

/// Only describe the frozen spelling; do not predict execution or rewrite a source.
pub fn formal_startup_case_warning(files: &Files, snapshot: &Snapshot) -> Option<String> {
    let config = frozen_settings(files, snapshot)?;
    case_warning(snapshot, explicit_root_entry(&config)?)
}

fn case_warning(snapshot: &Snapshot, declared: &str) -> Option<String> {
    if snapshot.contains_key(declared) {
        return None;
    }
    let remap = format!("{declared}.remap");
    let import = format!("{declared}.import");
    let mut actual = None;
    for path in snapshot.keys() {
        if [
            "override.cfg",
            "project.binary",
            remap.as_str(),
            import.as_str(),
        ]
        .iter()
        .any(|ambiguous| ambiguous.eq_ignore_ascii_case(path))
        {
            return None;
        }
        if path.eq_ignore_ascii_case(declared) && actual.replace(path.as_str()).is_some() {
            return None;
        }
    }
    let actual = actual?;
    Some(format!(
        "冻结启动场景的大小写不同：设置使用 res://{declared}，快照文件是 res://{actual}。建议统一后重新导出；已校验包完整性，未验证启动。"
    ))
}

/// Only advise for an exact, literal desktop exclusion in an unambiguous preset.
/// This neither emulates export-filter globbing nor grants an input path.
pub(crate) fn excluded_entry(config: &str, chosen: &str, target: &Target) -> Option<String> {
    if target.entry != "Game.exe" {
        return None;
    }
    let (mut section, mut seen) = ("", false);
    let (mut filter, mut include, mut exclude) = (None, None, None);
    for line in config.lines().map(preset_syntax) {
        if line.starts_with('[') {
            section = line;
            if line == chosen && std::mem::replace(&mut seen, true) {
                return None;
            }
        } else if section == chosen {
            let Some((key, value)) = line.split_once('=') else {
                if !line.is_empty() {
                    return None;
                }
                continue;
            };
            let item = match key.trim() {
                "export_filter" => &mut filter,
                "include_filter" => &mut include,
                "exclude_filter" => &mut exclude,
                _ => continue,
            };
            let value = value.trim().strip_prefix('"')?.strip_suffix('"')?;
            if item.replace(value).is_some() {
                return None;
            }
        }
    }
    let path = exclude?;
    let path = literal_scene_path(path.strip_prefix("res://").unwrap_or(path))?;
    (filter == Some("all_resources") && include.is_none_or(str::is_empty) && simple_labels(config))
        .then(|| path.to_owned())
}

fn simple_labels(config: &str) -> bool {
    fn simple(label: &str) -> bool {
        !label.is_empty()
            && label
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_.-/".contains(&b))
    }

    config.lines().map(preset_syntax).all(|line| {
        if let Some(section) = line.strip_prefix('[') {
            return section.strip_suffix(']').is_some_and(simple);
        }
        line.split_once('=')
            .is_none_or(|(key, _)| simple(key.trim()))
    })
}

/// The result only describes existing frozen settings. It is not runtime evidence.
pub fn formal_startup_warning(
    files: &Files,
    snapshot: &Snapshot,
    excluded: Option<&str>,
) -> Option<String> {
    let config = frozen_settings(files, snapshot)?;
    let declared = explicit_root_entry(&config)?;
    if !snapshot.contains_key(declared) {
        return case_warning(snapshot, declared);
    }
    if excluded != Some(declared) || !simple_labels(&config) {
        return None;
    }
    let remap = format!("{declared}.remap");
    let import = format!("{declared}.import");
    if snapshot.keys().any(|path| {
        (path != declared && path.eq_ignore_ascii_case(declared))
            || ["override.cfg", "project.binary", &remap, &import]
                .iter()
                .any(|ambiguous| ambiguous.eq_ignore_ascii_case(path))
    }) {
        return None;
    }
    Some(format!(
        "冻结导出预设显式排除了启动场景 res://{declared}。移除该排除项后重新导出；包完整性已校验，启动未验证。"
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use anyhow::{Context, Result};
    use std::{fs, path::PathBuf};

    const LOWER: &str = "run/main_scene=\"res://scenes/main.tscn\"";
    const UPPER: &str = "run/main_scene=\"res://scenes/Main.tscn\"";

    fn config(setting: &str) -> String {
        format!("; Godot fixture\nconfig_version=5\n\n[application]\n{setting}\n")
    }

    fn project(temp: &tempfile::TempDir) -> Result<(PathBuf, Files)> {
        let path = temp.path().join("project");
        fs::create_dir_all(path.join("scenes"))?;
        fs::write(path.join("scenes/Main.tscn"), "[gd_scene format=3]")?;
        Ok((path, Files::new(temp.path().join("content"))))
    }

    #[test]
    fn explicit_selected_exclusion_only_warns_for_verified_frozen_entry() -> Result<()> {
        use crate::game_export;
        use serde_json::json;
        let temp = tempfile::tempdir()?;
        let (root, files) = project(&temp)?;
        let scratch = temp.path().join("scratch");
        let dest = temp.path().join("dest");
        fs::create_dir(&scratch)?;
        fs::create_dir(&dest)?;
        let settings = config(UPPER);
        let path = root.join("project.godot");
        fs::write(&path, &settings)?;
        let presets = "[preset.0]\nname=\"Desktop\"\nplatform=\"Windows Desktop\"\n\
                       export_filter=\"all_resources\"\ninclude_filter=\"\"\n\
                       exclude_filter=\"res://scenes/Main.tscn\"\n";
        let target = "Desktop";
        let prepare = |settings: &str, raw: &str| -> Result<_> {
            fs::write(&path, settings)?;
            fs::write(root.join("export_presets.cfg"), raw)?;
            let snapshot = files.capture(&root)?;
            let job = game_export::prepare_snapshot(
                &files,
                &scratch,
                &json!({"path": root}),
                &dest,
                target,
                &snapshot,
            )?;
            Ok((snapshot, job))
        };
        let (snapshot, job) = prepare(&settings, presets)?;
        assert_eq!(job.startup_exclusion.as_deref(), Some("scenes/Main.tscn"));
        let warning = formal_startup_warning(&files, &snapshot, job.startup_exclusion.as_deref())
            .context("missing exact exclusion advice")?;
        assert!(warning.contains("排除") && warning.contains("res://scenes/Main.tscn"));
        for extra in [
            "override.cfg",
            "PROJECT.BINARY",
            "scenes/Main.tscn.remap",
            "scenes/Main.tscn.import",
            "scenes/MAIN.tscn",
        ] {
            let mut ambiguous = snapshot.clone();
            ambiguous.insert(extra.into(), "not read for advice".into());
            assert!(
                formal_startup_warning(&files, &ambiguous, job.startup_exclusion.as_deref())
                    .is_none(),
                "{extra}"
            );
        }
        let (case, job) = prepare(&config(LOWER), presets)?;
        assert_eq!(
            formal_startup_warning(&files, &case, job.startup_exclusion.as_deref()),
            formal_startup_case_warning(&files, &case)
        );
        let (escaped, job) = prepare(
            &config(&format!("{UPPER}\n\"run/main_scene\"=\"res://other.tscn\"")),
            presets,
        )?;
        assert!(
            formal_startup_warning(&files, &escaped, job.startup_exclusion.as_deref()).is_none()
        );
        for raw in [
            presets.replace("\"res://scenes/Main.tscn\"", "\"\""),
            presets.replace("\"res://scenes/Main.tscn\"", "\"scenes/*.tscn\""),
            presets.replace("include_filter=\"\"", "include_filter=\"*.tscn\""),
            presets.replace("all_resources", "scenes"),
            format!("{presets}exclude_filter=\"res://scenes/Main.tscn\"\n"),
            format!("{presets}\"exclude_filter\"=\"other.tscn\"\n"),
            format!("{presets}[preset.0]\nname=\"Other\"\n"),
            format!(
                "{}[preset.1]\nname=\"Other\"\nexclude_filter=\"res://scenes/Main.tscn\"\n",
                presets.replace("\"res://scenes/Main.tscn\"", "\"\"")
            ),
        ] {
            let (snapshot, job) = prepare(&settings, &raw)?;
            assert!(job.startup_exclusion.is_none(), "{raw}");
            assert!(
                formal_startup_warning(&files, &snapshot, None).is_none(),
                "{raw}"
            );
        }
        Ok(())
    }

    #[test]
    fn diagnoses_one_frozen_case_alias_not_current_workspace() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let (root, files) = project(&temp)?;
        fs::write(
            root.join("project.godot"),
            config(&format!("{LOWER} ; comment")),
        )?;
        let frozen = files.capture(&root)?;
        let warning = formal_startup_case_warning(&files, &frozen).unwrap();
        assert!(
            warning.contains("res://scenes/main.tscn")
                && warning.contains("res://scenes/Main.tscn")
        );
        fs::write(root.join("project.godot"), config(UPPER))?;
        assert_eq!(formal_startup_case_warning(&files, &frozen), Some(warning));
        assert!(formal_startup_case_warning(&files, &files.capture(&root)?).is_none());
        Ok(())
    }

    #[test]
    fn skips_ambiguous_override_metadata_and_nonstandard_settings() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let (root, files) = project(&temp)?;
        for setting in [
            format!("{LOWER}\n{UPPER}"),
            format!("{LOWER}\nrun/main_scene.windows=\"res://scenes/Main.tscn\""),
            format!("{LOWER}\nconfig/project_settings_override=\"user://override.cfg\""),
            format!("{LOWER}\nrun/main_loop_type=\"CustomTree\""),
            format!("{LOWER}\n[editor_plugins]\nenabled=PackedStringArray(\"res://addons/example/plugin.cfg\")"),
            format!("{LOWER}\n[application]\n{UPPER}"),
            "run/main_scene=\"uid://synthetic\"".into(),
            "run/main_scene=\"res://scenes/../scenes/main.tscn\"".into(),
            "run/main_scene=\"res://scenes/%6Dain.tscn\"".into(),
            "run/main_scene=\"res://scenes/maïn.tscn\"".into(),
            "run/main_scene=\"res://scenes/missing.tscn\"".into(),
        ] {
            fs::write(root.join("project.godot"), config(&setting))?;
            assert!(formal_startup_case_warning(&files, &files.capture(&root)?).is_none(), "{setting}");
        }
        fs::write(root.join("project.godot"), config(LOWER))?;
        let snapshot = files.capture(&root)?;
        for extra in [
            "override.CFG",
            "project.binary",
            "scenes/main.tscn.remap",
            "scenes/main.tscn.import",
            "scenes/MAIN.TSCN",
        ] {
            let mut ambiguous = snapshot.clone();
            ambiguous.insert(extra.into(), "not read for advice".into());
            assert!(
                formal_startup_case_warning(&files, &ambiguous).is_none(),
                "{extra}"
            );
        }
        Ok(())
    }

    #[test]
    fn does_not_derive_advice_from_unverified_or_oversized_configuration() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let (root, files) = project(&temp)?;
        fs::write(root.join("project.godot"), config(LOWER))?;
        let snapshot = files.capture(&root)?;
        fs::write(
            files.blob(&snapshot["project.godot"])?,
            config(&format!("{LOWER} ; different bytes")),
        )?;
        assert!(formal_startup_case_warning(&files, &snapshot).is_none());
        fs::write(
            root.join("project.godot"),
            format!("{};{}", config(LOWER), " ".repeat(SETTINGS_LIMIT as usize)),
        )?;
        let oversized = files.capture(&root)?;
        assert!(formal_startup_case_warning(&files, &oversized).is_none());
        Ok(())
    }
}
