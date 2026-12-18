use super::{model::Run, repository::run_dir};
use crate::{
    files::{checked_asset_metadata, linked, safe_path, Files},
    process,
};
use anyhow::{bail, Context, Result};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs,
    io::{Cursor, Read},
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
    time::Duration,
};

mod godot_diagnostics;

const GUT: &[u8] = include_bytes!("../../../../resources/validation/gut-9.4.0.zip");
const HASH: &str = "c54428c250f55a2945282ce462f1aecffac0133a7af2c459ac2ed286ddd0b83e";

const GUT_JUNIT_EXPORTER: &str = "addons/gut/junit_xml_export.gd";
const GUT_JUNIT_HASH: &str = "89f1181513ef0d9cd204a478409801d9e24a0998115c9654937cb366e33de46d";

pub struct Sandbox {
    _temporary: tempfile::TempDir,
    pub project: PathBuf,
    pub output: PathBuf,
    pub environment: BTreeMap<String, String>,
}

pub fn engine_path(path: &Path) -> String {
    let text = path.to_string_lossy();
    if let Some(unc) = text.strip_prefix(r"\\?\UNC\") {
        format!(r"\\{unc}")
    } else {
        text.strip_prefix(r"\\?\")
            .unwrap_or(&text)
            .replace('\\', "/")
    }
}

impl Sandbox {
    pub fn prepare(files: &Files, run: &Run) -> Result<Self> {
        let output = run_dir(files, &run.id)?;
        Self::prepare_at(files, run, output)
    }

    pub(crate) fn prepare_at(files: &Files, run: &Run, output: PathBuf) -> Result<Self> {
        fs::create_dir_all(&output)?;
        let temporary = tempfile::Builder::new()
            .prefix("workspace-")
            .tempdir_in(&output)?;
        let project = files.restore_validation_workspace(&run.snapshot, &temporary)?;
        if run.kind == "objectPreview" && !project.join("project.godot").exists() {
            fs::write(project.join("project.godot"), "config_version=5\n")?;
        }
        if !project.join("project.godot").is_file() {
            bail!("Godot project.godot is missing");
        }
        let user = output.join("user");
        fs::create_dir_all(&user)?;
        let environment = [
            "APPDATA",
            "LOCALAPPDATA",
            "XDG_DATA_HOME",
            "XDG_CONFIG_HOME",
            "HOME",
            "USERPROFILE",
        ]
        .into_iter()
        .map(|key| (key.into(), engine_path(&user)))
        .collect();
        let mut overrides = fs::read_to_string(project.join("override.cfg")).unwrap_or_default();
        overrides.push_str(&format!("\n[application]\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name=\"BeaverValidation/{}\"\n", run.id));
        fs::write(project.join("override.cfg"), overrides)?;
        Ok(Self {
            _temporary: temporary,
            project,
            output,
            environment,
        })
    }

    pub fn install_gut(&self) -> Result<()> {
        if format!("{:x}", Sha256::digest(GUT)) != HASH {
            bail!("Bundled GUT checksum mismatch");
        }
        let reuse_existing = safe_path(&self.project, "addons/gut").is_ok_and(|path| path.is_dir());
        let mut archive = zip::ZipArchive::new(Cursor::new(GUT))?;
        let mut junit_seen = false;
        for index in 0..archive.len() {
            let mut entry = archive.by_index(index)?;
            let name = entry.name().replace('\\', "/");
            if entry.is_dir() {
                continue;
            }
            if !name.starts_with("addons/gut/") || entry.size() > 20 * 1024 * 1024 {
                bail!("Invalid bundled GUT archive member");
            }
            let path = safe_path(&self.project, &name)?;
            fs::create_dir_all(path.parent().context("Archive member parent missing")?)?;
            if name == GUT_JUNIT_EXPORTER {
                anyhow::ensure!(!junit_seen, "Duplicate pinned GUT JUnit exporter");
                let size = entry.size();
                let mut upstream = Vec::new();
                entry.take(size + 1).read_to_end(&mut upstream)?;
                anyhow::ensure!(
                    upstream.len() as u64 == size,
                    "Invalid bundled GUT member size"
                );
                let patched = pinned_gut_junit_exporter(&upstream)?;
                let patched_size = patched.len() as u64;
                let retained = reuse_existing
                    && writable_gut_member(&path, patched_size).is_some_and(|mut existing| {
                        same_gut_member(&mut existing, patched.as_bytes())
                            && checked_asset_metadata(&self.project, &name).is_ok_and(|current| {
                                gut_member_still_at_path(&existing, &current, patched_size)
                            })
                    });
                if !retained {
                    fs::write(safe_path(&self.project, &name)?, patched)?;
                }
                junit_seen = true;
                continue;
            }
            if reuse_existing {
                let size = entry.size();
                if let Some(mut existing) = writable_gut_member(&path, size) {
                    let mut decoded = Vec::new();
                    entry.take(size + 1).read_to_end(&mut decoded)?;
                    anyhow::ensure!(
                        decoded.len() as u64 == size,
                        "Invalid bundled GUT member size"
                    );
                    if same_gut_member(&mut existing, &decoded)
                        && checked_asset_metadata(&self.project, &name).is_ok_and(|current| {
                            gut_member_still_at_path(&existing, &current, size)
                        })
                    {
                        continue;
                    }
                    drop(existing);
                    fs::write(safe_path(&self.project, &name)?, decoded)?;
                    continue;
                }
            }
            std::io::copy(&mut entry, &mut fs::File::create(path)?)?;
        }
        anyhow::ensure!(junit_seen, "Pinned GUT JUnit exporter missing");
        // Apply the tracked compatibility overlay only to this disposable copy.
        fs::write(
            self.project.join("addons/gut/gut_loader.gd"),
            include_str!("../../../../resources/validation/gut_loader.gd"),
        )?;
        Ok(())
    }

    pub fn execute(
        &self,
        engine: &Path,
        args: &[&str],
        seconds: u64,
        cancelled: &AtomicBool,
    ) -> Result<process::Output> {
        self.execute_logged(
            engine,
            args,
            seconds,
            cancelled,
            &format!("process-{}.log", uuid::Uuid::new_v4()),
        )
    }

    fn execute_logged(
        &self,
        engine: &Path,
        args: &[&str],
        seconds: u64,
        cancelled: &AtomicBool,
        log: &str,
    ) -> Result<process::Output> {
        process::run_cancellable_env_logged(
            engine,
            args,
            Some(&self.project),
            Duration::from_secs(seconds),
            cancelled,
            &self.environment,
            &self.output.join(log),
        )
    }

    pub fn import(&self, engine: &Path, cancelled: &AtomicBool) -> Result<String> {
        crate::music_runtime::prepare_host(&self.project)?;
        let output = self.execute_logged(
            engine,
            &["--headless", "--path", ".", "--import"],
            180,
            cancelled,
            "import.log",
        )?;
        check_output(&output)?;
        Ok(output.text)
    }
}

pub(super) fn pinned_gut_junit_exporter(upstream: &[u8]) -> Result<String> {
    // The ZIP is authenticated first. Pin the exact producer source as well so
    // future archive updates must explicitly reconsider this compatibility fix.
    anyhow::ensure!(
        format!("{:x}", Sha256::digest(upstream)) == GUT_JUNIT_HASH,
        "Unsupported pinned GUT JUnit exporter"
    );
    let source = std::str::from_utf8(upstream)?;
    const ORIGINAL: &str = r#"return str(name, '="', value, '" ')"#;
    const ESCAPED: &str = r#"return str(name, '="', str(value).xml_escape(true), '" ')"#;
    anyhow::ensure!(
        source.matches(ORIGINAL).count() == 1,
        "Pinned GUT JUnit attribute writer changed"
    );
    Ok(source.replacen(ORIGINAL, ESCAPED, 1))
}

fn eligible_gut_member(metadata: &fs::Metadata, size: u64) -> bool {
    metadata.is_file()
        && !linked(metadata)
        && !metadata.permissions().readonly()
        && metadata.len() == size
}

fn gut_member_still_at_path(file: &fs::File, current: &fs::Metadata, size: u64) -> bool {
    if !eligible_gut_member(current, size) {
        return false;
    }
    let Ok(opened) = file.metadata() else {
        return false;
    };
    if !eligible_gut_member(&opened, size) {
        return false;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        opened.dev() == current.dev() && opened.ino() == current.ino() && current.nlink() == 1
    }
    #[cfg(not(unix))]
    {
        // On Windows the comparison handle is exclusive and not share-delete.
        opened
            .modified()
            .ok()
            .zip(current.modified().ok())
            .is_some_and(|(a, b)| a == b)
    }
}

fn writable_gut_member(path: &Path, size: u64) -> Option<fs::File> {
    // Keep the original write-access requirement. Only compare a regular,
    // non-linked file from one non-truncating handle in this disposable copy.
    if !eligible_gut_member(&fs::symlink_metadata(path).ok()?, size) {
        return None;
    }
    let mut options = fs::OpenOptions::new();
    options.read(true).write(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        options.share_mode(0).custom_flags(0x00200000); // FILE_FLAG_OPEN_REPARSE_POINT
    }
    let file = options.open(path).ok()?;
    eligible_gut_member(&file.metadata().ok()?, size).then_some(file)
}

fn same_gut_member(file: &mut fs::File, expected: &[u8]) -> bool {
    let mut block = [0; 8192];
    for part in expected.chunks(block.len()) {
        let available = &mut block[..part.len()];
        if file.read_exact(available).is_err() || available != part {
            return false;
        }
    }
    file.read(&mut block[..1]).ok() == Some(0)
}

pub(super) fn reports_engine_error(text: &str) -> bool {
    godot_diagnostics::reports_error(text)
}

pub fn check_output(output: &process::Output) -> Result<()> {
    if let Some(detail) = godot_diagnostics::failure_detail(output.code, &output.text) {
        bail!("Godot failed (exit {}): {detail}", output.code);
    }
    Ok(())
}
