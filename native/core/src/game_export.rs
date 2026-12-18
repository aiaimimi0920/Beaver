use crate::{
    export_bundle,
    files::{safe_path, Files, Snapshot},
    game_export_entry::excluded_entry,
    godot_bundle::{preset_label, preset_syntax},
    process,
};
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::Read,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
    time::Duration,
};

#[path = "game_export_diagnostics.rs"]
mod diagnostics;
use diagnostics::{check_stage, require_import_support};

pub struct Target {
    pub name: String,
    pub platform: String,
    pub entry: &'static str,
}

struct ConfiguredTarget<'a> {
    section: &'a str,
    target: Target,
}

fn configured_targets(config: &str) -> Vec<ConfiguredTarget<'_>> {
    let header = regex::Regex::new(r"^\[preset\.\d+\]$").unwrap();
    let mut rows = Vec::new();
    let mut current: Option<(&str, String, String)> = None;
    for line in config.lines().chain(std::iter::once("[end]")) {
        let line = preset_syntax(line);
        if line.starts_with('[') {
            if let Some((section, name, platform)) = current.take() {
                let entry = match platform.as_str() {
                    "Windows Desktop" => "Game.exe",
                    "Linux" => "Game.x86_64",
                    "macOS" => "Game.zip",
                    _ => "",
                };
                rows.push(ConfiguredTarget {
                    section,
                    target: Target {
                        name,
                        platform,
                        entry,
                    },
                });
            }
            if header.is_match(line) {
                current = Some((line, String::new(), String::new()));
            }
        } else if let Some((_, name, platform)) = &mut current {
            if let Some((key, value)) = line.split_once('=') {
                if let Some(value) = preset_label(value) {
                    match key.trim() {
                        "name" => *name = value,
                        "platform" => *platform = value,
                        _ => {}
                    }
                }
            }
        }
    }
    rows
}

pub fn targets(config: &str) -> Vec<Target> {
    configured_targets(config)
        .into_iter()
        .map(|preset| preset.target)
        .collect()
}

fn unique_target<'a>(config: &'a str, name: &str) -> Result<Option<ConfiguredTarget<'a>>> {
    let mut candidates = configured_targets(config)
        .into_iter()
        .filter(|preset| preset.target.name == name);
    let selected = candidates.next();
    // Godot exports the first matching name; the same name must not resolve
    // to another preset's template or dependencies in Beaver.
    anyhow::ensure!(
        candidates.next().is_none(),
        "Godot 导出预设重名，请为预设指定唯一名称：{name}"
    );
    Ok(selected)
}

fn config_bytes(source: impl Read) -> Result<Vec<u8>> {
    const LIMIT: u64 = 4 * 1024 * 1024;
    let mut bytes = Vec::new();
    source.take(LIMIT + 1).read_to_end(&mut bytes)?;
    anyhow::ensure!(bytes.len() as u64 <= LIMIT, "导出预设文件过大");
    Ok(bytes)
}

fn config(root: &Path) -> Result<String> {
    let file = fs::File::open(safe_path(root, "export_presets.cfg")?)?;
    String::from_utf8(config_bytes(file)?).context("导出预设不是 UTF-8")
}
pub fn presets(root: &Path) -> Result<Vec<String>> {
    match config(root) {
        Ok(value) => Ok(targets(&value)
            .into_iter()
            .map(|target| target.name)
            .filter(|name| !name.is_empty())
            .collect()),
        Err(error) => {
            if error
                .downcast_ref::<std::io::Error>()
                .is_some_and(|error| error.kind() == std::io::ErrorKind::NotFound)
            {
                Ok(Vec::new())
            } else {
                Err(error)
            }
        }
    }
}
pub struct Prepared {
    workspace: tempfile::TempDir,
    music: crate::music_runtime::Delivery,
    parent: PathBuf,
    target: Target,
    project: String,
    template_directory: Option<PathBuf>,
    requires_windows_pck: bool,
    /// Exact frozen filter hint, never release evidence or execution input.
    pub startup_exclusion: Option<String>,
    provenance: Value,
}

impl Prepared {
    pub fn uses_custom_template(&self) -> bool {
        self.template_directory.is_some()
    }

    pub fn with_provenance(mut self, provenance: Value) -> Self {
        self.provenance = provenance;
        self
    }

    fn bind_bundle(&mut self, bundle: &crate::godot_bundle::Bundle) -> Result<()> {
        let config = bundle.preset(
            &config(self.workspace.path())?,
            &self.target.name,
            self.workspace.path(),
        )?;
        fs::write(self.workspace.path().join("export_presets.cfg"), config)?;
        self.template_directory = Some(bundle.directory.clone());
        Ok(())
    }
}

struct ExportOptions {
    custom_template: Option<String>,
    requires_windows_pck: bool,
}

fn export_options(config: &str, preset: &ConfiguredTarget<'_>) -> Result<ExportOptions> {
    let options = format!("{}.options]", preset.section.trim_end_matches(']'));
    let mut section = "";
    let mut custom_template = None;
    let mut explicit_sidecar = false;
    for line in config.lines().map(preset_syntax) {
        if line.starts_with('[') {
            section = line;
        } else if let Some((key, value)) = line.split_once('=') {
            match key.trim() {
                "custom_template/release" if section == options => {
                    custom_template = Some(serde_json::from_str::<String>(value.trim())?);
                }
                "binary_format/embed_pck" if section == options => {
                    // Only the selected preset's explicit boolean false creates
                    // this requirement; do not guess an engine default.
                    explicit_sidecar = value.trim() == "false";
                }
                _ => {}
            }
        }
    }
    Ok(ExportOptions {
        custom_template: custom_template.filter(|path| !path.is_empty()),
        requires_windows_pck: preset.target.entry == "Game.exe" && explicit_sidecar,
    })
}

/// Caller holds the project write lock only while freezing this export snapshot.
pub fn prepare(
    files: &Files,
    scratch: &Path,
    project: &Value,
    destination: &Path,
    preset: &str,
) -> Result<Prepared> {
    let root = Path::new(project["path"].as_str().context("项目路径无效")?);
    let snapshot = files.capture(root)?;
    prepare_snapshot(files, scratch, project, destination, preset, &snapshot)
}

fn snapshot_config(files: &Files, snapshot: &Snapshot) -> Result<String> {
    let hash = snapshot
        .get("export_presets.cfg")
        .context("发布候选缺少导出预设")?;
    let blob = files.blob(hash)?;
    let bytes = config_bytes(fs::File::open(blob).context("导出预设快照损坏或缺失")?)?;
    // Parse the same bounded bytes that were verified, not a later reopen.
    anyhow::ensure!(
        format!("{:x}", Sha256::digest(&bytes)) == *hash,
        "导出预设快照损坏"
    );
    String::from_utf8(bytes).context("导出预设不是 UTF-8")
}

pub fn snapshot_preset(files: &Files, snapshot: &Snapshot, preset: &str) -> Result<()> {
    let config = snapshot_config(files, snapshot)?;
    anyhow::ensure!(
        unique_target(&config, preset)?
            .is_some_and(|configured| !configured.target.entry.is_empty()),
        "发布候选中没有对应的桌面导出预设"
    );
    Ok(())
}

/// Formal export supplies the already-validated candidate, never the live project.
pub fn prepare_snapshot(
    files: &Files,
    scratch: &Path,
    project: &Value,
    destination: &Path,
    preset: &str,
    snapshot: &Snapshot,
) -> Result<Prepared> {
    if preset.trim().is_empty() || preset.encode_utf16().count() > 200 {
        bail!("请选择有效的 Godot 导出预设");
    }
    let root = fs::canonicalize(project["path"].as_str().context("项目路径无效")?)?;
    let parent = fs::canonicalize(destination)?;
    if parent.starts_with(&root) {
        bail!("导出目录必须位于项目外，避免把构建产物重新导入资源");
    }
    let export_config = snapshot_config(files, snapshot)?;
    let chosen = unique_target(&export_config, preset)?.context("Godot 导出预设不存在")?;
    if chosen.target.entry.is_empty() {
        bail!("首版导出仅支持 Windows、Linux、macOS 桌面预设");
    }
    let options = export_options(&export_config, &chosen)?;
    // After restoration, the job owns its copy and no longer needs the content store.
    let workspace = tempfile::Builder::new()
        .prefix("export-workspace-")
        .tempdir_in(scratch)?;
    files.restore_copy(snapshot, workspace.path())?;
    let template_directory = options
        .custom_template
        .map(|path| -> Result<PathBuf> {
            let path = if let Some(relative) = path.strip_prefix("res://") {
                safe_path(workspace.path(), relative)?
            } else if Path::new(&path).is_absolute() {
                PathBuf::from(path)
            } else {
                safe_path(workspace.path(), &path)?
            };
            let path = fs::canonicalize(path).context("自定义导出模板不存在")?;
            if !path.is_file() {
                bail!("自定义导出模板不是文件");
            }
            Ok(path.parent().context("导出模板目录无效")?.to_owned())
        })
        .transpose()?;
    Ok(Prepared {
        music: crate::music_runtime::Delivery::freeze(snapshot)
            .prepare(workspace.path(), chosen.section)?,
        workspace,
        parent,
        startup_exclusion: excluded_entry(&export_config, chosen.section, &chosen.target),
        target: chosen.target,
        project: project["name"].as_str().unwrap_or("Game").to_owned(),
        template_directory,
        requires_windows_pck: options.requires_windows_pck,
        provenance: json!({"purpose":"internal"}),
    })
}

fn check_required_pack(files: &[export_bundle::Record], required: bool) -> Result<()> {
    anyhow::ensure!(
        !required
            || files
                .iter()
                .any(|file| file.path == "Game.pck" && file.bytes > 0),
        "非内嵌 Windows 导出缺少可用的 Game.pck，未生成交付清单"
    );
    Ok(())
}

pub fn execute(mut job: Prepared, godot: &Path, cancelled: &AtomicBool) -> Result<Value> {
    if cancelled.load(Ordering::SeqCst) {
        bail!("应用正在退出");
    }
    let toolchain = if job.target.platform == "Windows Desktop" {
        if let Some(bundle) = crate::godot_bundle::discover(godot, cancelled)? {
            job.bind_bundle(&bundle)?;
            Some(bundle.receipt(godot))
        } else {
            None
        }
    } else {
        None
    };
    let folder = tempfile::Builder::new()
        .prefix("Beaver-game-")
        .tempdir_in(&job.parent)?
        .keep();
    let entry = folder.join(job.target.entry);
    let engine_entry = engine_path(&entry)?;
    let engine_workspace = engine_path(job.workspace.path())?;
    // Snapshots deliberately exclude .godot. Finish importing this exact snapshot
    // before export reads the generated script/resource caches.
    import_project_in_scope(
        godot,
        job.workspace.path(),
        &folder.join("import.log"),
        cancelled,
        true,
    )?;
    let result = process::run_cancellable(
        godot,
        &[
            "--headless",
            "--path",
            ".",
            "--export-release",
            &job.target.name,
            &engine_entry,
        ],
        Some(Path::new(&engine_workspace)),
        Duration::from_secs(180),
        cancelled,
    );
    let result = match result {
        Ok(result) => result,
        Err(error) => {
            fs::write(folder.join("export.log"), error.to_string())?;
            return Err(error);
        }
    };
    fs::write(folder.join("export.log"), &result.text)?;
    check_stage(
        "导出",
        result.code,
        &result.text,
        &folder.join("export.log"),
        Some(job.workspace.path()),
    )?;
    if cancelled.load(Ordering::SeqCst) {
        bail!("导出已取消，未写入成功清单");
    }
    if job.target.platform == "Windows Desktop" {
        if let Some(directory) = &job.template_directory {
            crate::export_dependencies::collect(&folder, job.target.entry, directory)?;
        }
    }
    if cancelled.load(Ordering::SeqCst) {
        bail!("导出已取消，未写入成功清单");
    }
    let files = job.music.capture(job.workspace.path(), &folder)?;
    if cancelled.load(Ordering::SeqCst) {
        bail!("导出已取消，未写入成功清单");
    }
    let file = files
        .iter()
        .find(|file| file.path == job.target.entry)
        .context("导出产物缺少入口程序")?;
    check_required_pack(&files, job.requires_windows_pck)?;
    let manifest = json!({"version":2,"project":job.project,"preset":job.target.name,"platform":job.target.platform,"entry":job.target.entry,"sha256":file.sha256,"files":files,"exportedAt":chrono::Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Millis,true),"runtimeVerified":false,"validation":job.provenance,"toolchain":toolchain});
    fs::write(
        folder.join("export-manifest.json"),
        serde_json::to_vec_pretty(&manifest)?,
    )?;
    if let Err(error) = export_bundle::verify(&folder) {
        fs::remove_file(folder.join("export-manifest.json"))?;
        return Err(error);
    }
    Ok(
        json!({"path":folder,"log":result.text,"bundleVerified":true,"runtimeVerified":false,"validation":job.provenance,"toolchain":toolchain}),
    )
}

pub fn import_project(godot: &Path, root: &Path, log: &Path, cancelled: &AtomicBool) -> Result<()> {
    import_project_in_scope(godot, root, log, cancelled, false)
}

fn import_project_in_scope(
    godot: &Path,
    root: &Path,
    log: &Path,
    cancelled: &AtomicBool,
    frozen: bool,
) -> Result<()> {
    let result = (|| -> Result<_> {
        let help =
            process::run_cancellable(godot, &["--help"], None, Duration::from_secs(15), cancelled)?;
        require_import_support(help.code, &help.text)?;
        crate::music_runtime::prepare_host(root)?;
        let root = engine_path(root)?;
        process::run_cancellable(
            godot,
            &["--headless", "--path", ".", "--import"],
            Some(Path::new(&root)),
            Duration::from_secs(180),
            cancelled,
        )
    })();
    match result {
        Ok(imported) => {
            fs::write(log, &imported.text)?;
            check_stage(
                "导入",
                imported.code,
                &imported.text,
                log,
                frozen.then_some(root),
            )
        }
        Err(error) => {
            fs::write(log, error.to_string())?;
            bail!("导入未完成；日志：{}；{}", log.display(), error);
        }
    }
}

fn engine_path(path: &Path) -> Result<String> {
    let text = path.to_str().context("导出路径编码无效")?;
    // std::fs canonical paths carry Windows namespaces. Godot resource paths do
    // not accept those prefixes; filesystem validation still uses the original.
    Ok(if let Some(unc) = text.strip_prefix(r"\\?\UNC\") {
        format!(r"\\{unc}")
    } else {
        text.strip_prefix(r"\\?\").unwrap_or(text).to_owned()
    })
}

pub fn delivery_record(result: &std::result::Result<Value, String>) -> Value {
    let mut record = json!({"checkedAt":chrono::Utc::now().to_rfc3339(),"scope":"export-snapshot","runtimeVerified":false});
    match result {
        Ok(value) => {
            record["status"] = json!("verified");
            record["path"] = value["path"].clone();
        }
        Err(error) => {
            record["status"] = json!("failed");
            record["message"] = json!(error);
        }
    }
    record
}

#[cfg(test)]
#[path = "game_export_project_tests.rs"]
mod project_tests;

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn old_editors_fail_before_import_instead_of_hanging() {
        assert!(require_import_support(0, "--editor --quit").is_err());
        assert!(require_import_support(1, "--import").is_err());
        assert!(require_import_support(0, "--import Starts the editor").is_ok());
        assert!(require_import_support(0, "\u{1b}[92m--import\u{1b}[0m Starts the editor").is_ok());
    }
    #[test]
    fn engine_paths_remove_only_windows_namespace_prefix() -> Result<()> {
        assert_eq!(
            engine_path(Path::new(r"\\?\C:\out\Game.exe"))?,
            r"C:\out\Game.exe"
        );
        assert_eq!(
            engine_path(Path::new(r"\\?\UNC\server\share\Game.exe"))?,
            r"\\server\share\Game.exe"
        );
        assert_eq!(engine_path(Path::new("/tmp/Game"))?, "/tmp/Game");
        Ok(())
    }
    #[test]
    fn import_errors_remain_failures_and_delivery_never_claims_runtime() {
        assert!(check_stage(
            "import",
            0,
            "WARNING: headless cursor",
            Path::new("import.log"),
            None,
        )
        .is_ok());
        let failure = check_stage(
            "import",
            0,
            "ERROR: missing .godot/global_script_class_cache.cfg",
            Path::new("import.log"),
            None,
        )
        .unwrap_err()
        .to_string();
        assert!(failure.contains("global_script_class_cache"));
        let record = delivery_record(&Err(failure));
        assert_eq!(record["status"], "failed");
        let record = delivery_record(&Ok(json!({"path":"bundle"})));
        assert_eq!(record["scope"], "export-snapshot");
        assert_eq!(record["runtimeVerified"], false);
    }
    #[test]
    fn preset_sections_do_not_confuse_options_or_platforms() {
        let parsed=targets("[preset.0]\nname=\"Windows Desktop\"\nplatform=\"Windows Desktop\"\n[preset.0.options]\nname=\"ignored\"\n[preset.1]\nname=\"Web\"\nplatform=\"Web\"\n");
        assert_eq!(parsed.len(), 2);
        assert_eq!(parsed[0].entry, "Game.exe");
        assert_eq!(parsed[0].name, "Windows Desktop");
        assert_eq!(parsed[1].entry, "");
    }

    #[test]
    fn custom_template_belongs_to_selected_preset() -> Result<()> {
        let config = "[preset.0]\nname=\"One\"\n[preset.0.options]\ncustom_template/release=\"res://one.exe\"\n[preset.1]\nname=\"Two\"\n[preset.1.options]\ncustom_template/release=\"\"\n";
        let one = unique_target(config, "One")?.context("missing preset One")?;
        let two = unique_target(config, "Two")?.context("missing preset Two")?;
        assert_eq!(
            export_options(config, &one)?.custom_template,
            Some("res://one.exe".into())
        );
        assert_eq!(export_options(config, &two)?.custom_template, None);
        assert!(unique_target(config, "Missing")?.is_none());
        Ok(())
    }
}
