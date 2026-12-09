use super::{runner, sandbox, test_support::Fixture};
use anyhow::{bail, Context, Result};
use std::{fs, io::Read, path::Path, sync::atomic::AtomicBool};

#[test]
fn gut_overlay_is_sandbox_only_and_preserves_other_upstream_files() -> Result<()> {
    let f = Fixture::new()?;
    let original = f.files.capture(&f.project)?;
    let run = f.run(None)?;
    let sandbox = sandbox::Sandbox::prepare(&f.files, &run)?;
    sandbox.install_gut()?;
    sandbox.install_gut()?;
    let bytes = include_bytes!("../../../../resources/validation/gut-9.4.0.zip");
    let mut archive = zip::ZipArchive::new(std::io::Cursor::new(bytes))?;
    let mut loader_found = false;
    let mut junit_found = false;
    for index in 0..archive.len() {
        let mut entry = archive.by_index(index)?;
        if entry.is_dir() {
            continue;
        }
        let name = entry.name().replace('\\', "/");
        let installed = fs::read(sandbox.project.join(&name))?;
        let mut upstream = Vec::new();
        entry.read_to_end(&mut upstream)?;
        if name == "addons/gut/gut_loader.gd" {
            assert_ne!(installed, upstream);
            assert_eq!(
                installed,
                include_bytes!("../../../../resources/validation/gut_loader.gd")
            );
            loader_found = true;
        } else if name == "addons/gut/junit_xml_export.gd" {
            let patched = String::from_utf8(installed)?;
            let before = String::from_utf8(upstream)?;
            assert_eq!(patched.matches("str(value).xml_escape(true)").count(), 1);
            assert_eq!(
                patched.replacen("str(value).xml_escape(true)", "value", 1),
                before
            );
            let mut changed = before.into_bytes();
            changed[0] ^= 1;
            assert!(sandbox::pinned_gut_junit_exporter(&changed).is_err());
            junit_found = true;
        } else {
            assert_eq!(installed, upstream, "Unexpected upstream change: {name}");
        }
    }
    assert!(loader_found && junit_found);
    assert_eq!(f.files.capture(&f.project)?, original);
    assert!(!f.project.join("addons/gut").exists());
    Ok(())
}

#[test]
fn successful_exit_does_not_hide_engine_errors() {
    for text in [
        "SCRIPT ERROR: Trying to assign value of type 'Nil' to a variable of type 'bool'.",
        "13 passed\nERROR: fixture failure",
    ] {
        assert!(sandbox::check_output(&crate::process::Output {
            code: 0,
            text: text.into(),
        })
        .is_err());
    }
}

#[cfg(unix)]
#[test]
fn cancelled_import_keeps_diagnostics_and_repair_log_reference() -> Result<()> {
    use std::{
        os::unix::fs::PermissionsExt,
        sync::atomic::Ordering,
        time::{Duration, Instant},
    };

    let f = Fixture::new()?;
    let engine = f._temp.path().join("fixture-engine");
    fs::write(
        &engine,
        "#!/bin/sh\nif [ \"$1\" = --version ]; then echo 4.4.1.stable; exit 0; fi\nprintf 'import stdout\\n'\nprintf 'import stderr\\n' >&2\nprintf ready > \"$HOME/import-ready\"\nwhile :; do sleep 1; done\n",
    )?;
    fs::set_permissions(&engine, fs::Permissions::from_mode(0o755))?;
    let mut run = f.run(None)?;
    let original = f.files.capture(&f.project)?;
    let output = super::repository::run_dir(&f.files, &run.id)?;
    let log = output.join("import.log");
    let cancelled = AtomicBool::new(false);
    let ready = std::thread::scope(|scope| {
        let waiter = scope.spawn(|| {
            let deadline = Instant::now() + Duration::from_secs(5);
            let ready = output.join("user/import-ready");
            while !ready.exists() && Instant::now() < deadline {
                std::thread::sleep(Duration::from_millis(10));
            }
            cancelled.store(true, Ordering::SeqCst);
            ready.exists()
        });
        runner::execute(&f.files, &engine, None, &mut run, &cancelled, |_| {});
        waiter.join().unwrap()
    });
    assert!(ready, "Import must write both streams before cancellation");
    assert_eq!(run.status, "cancelled");
    assert_eq!(run.verdict, "needsReview");
    assert!(run.error.as_deref().unwrap().contains("工具操作已取消"));
    assert!(run.log.contains(log.to_str().unwrap()));
    assert!(!run.log.contains("import stderr"));
    assert_eq!(fs::read_to_string(&log)?, "import stdout\nimport stderr\n");
    assert!(run.code.is_none());
    assert!(!output.join("gut.log").exists());
    assert_eq!(f.files.capture(&f.project)?, original);
    let repair = f._temp.path().join("repair");
    fs::create_dir_all(&repair)?;
    super::feedback_context::freeze_repair(&f.files, &repair, &run, &serde_json::json!({}))?;
    let frozen = repair.join(format!(
        ".beaver-context/validation/repairs/{}/run.log",
        run.id
    ));
    assert_eq!(fs::read_to_string(frozen)?, run.log);
    Ok(())
}

#[cfg(unix)]
#[test]
fn unrelated_engine_error_is_not_newly_copied_into_repair_log() -> Result<()> {
    use std::os::unix::fs::PermissionsExt;

    let f = Fixture::new()?;
    let engine = f._temp.path().join("fixture-engine");
    fs::write(
        &engine,
        "#!/bin/sh\nif [ \"$1\" = --version ]; then echo 4.4.1.stable; exit 0; fi\nprintf 'raw-output-sentinel\\n' >&2\nexit 1\n",
    )?;
    fs::set_permissions(&engine, fs::Permissions::from_mode(0o755))?;
    let mut run = f.run(None)?;
    runner::execute(
        &f.files,
        &engine,
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    assert_eq!(run.status, "failed");
    assert!(run
        .error
        .as_deref()
        .unwrap()
        .contains("raw-output-sentinel"));
    assert!(!run.log.contains("raw-output-sentinel"));
    let output = super::repository::run_dir(&f.files, &run.id)?;
    assert_eq!(
        fs::read_to_string(output.join("import.log"))?,
        "raw-output-sentinel\n"
    );
    assert!(run.code.is_none());
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT pointing to a real Godot editor"]
fn gut_overlay_real_engine_restores_legacy_and_directory_warning_policies() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    let f = Fixture::new()?;
    fs::write(
        f.project.join("project.godot"),
        "config_version=5\n[debug]\ngdscript/warnings/directory_rules={\"res://addons\":1,\"res://addons/custom\":1,\"res://scripts\":0}\n",
    )?;
    fs::write(
        f.project.join("tests/test_game.gd"),
        include_str!("../../../../resources/validation/tests/test_gut_loader.gd"),
    )?;
    // The editor requires a complete preset, unlike the shared metadata-only fixture.
    fs::write(
        f.project.join("export_presets.cfg"),
        "[preset.0]\nname=\"Windows Desktop\"\nplatform=\"Windows Desktop\"\nrunnable=true\nexport_filter=\"all_resources\"\ninclude_filter=\"\"\nexclude_filter=\"\"\n[preset.0.options]\nbinary_format/embed_pck=false\n",
    )?;
    let original = f.files.capture(&f.project)?;
    let mut run = f.run(None)?;
    runner::execute(
        &f.files,
        Path::new(&engine),
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    println!("Engine: {}", run.engine_version);
    if !super::code::green(&run) {
        let logs = super::repository::run_dir(&f.files, &run.id)?;
        for name in ["import.log", "gut.log"] {
            if let Ok(log) = fs::read_to_string(logs.join(name)) {
                let lines: Vec<_> = log.lines().collect();
                for (index, line) in lines.iter().enumerate() {
                    if line.contains("ERROR") {
                        eprintln!(
                            "{name}:{}\n{}",
                            index + 1,
                            lines[index..(index + 6).min(lines.len())].join("\n")
                        );
                    }
                }
            }
        }
        eprintln!("Validation logs: {}", logs.display());
        let retained = f._temp.keep();
        bail!(
            "Validation failed: {:?}; fixture kept at {}",
            run.error,
            retained.display()
        );
    }
    let report = run.code.as_ref().context("GUT report missing")?;
    assert_eq!(report.passed, 4);
    assert!(report.cases.iter().all(|case| case.assertions > 0));
    assert_eq!(f.files.capture(&f.project)?, original);
    Ok(())
}

#[test]
fn gut_reuse_keeps_exact_members_and_repairs_equal_length_changes() -> Result<()> {
    let fixture = Fixture::new()?;
    let original = fixture.files.capture(&fixture.project)?;
    let run = fixture.run(None)?;
    let sandbox = sandbox::Sandbox::prepare(&fixture.files, &run)?;
    sandbox.install_gut()?;

    let unchanged = sandbox
        .project
        .join("addons/gut/fonts/LobsterTwo-Regular.ttf");
    let changed = sandbox
        .project
        .join("addons/gut/fonts/LobsterTwo-Italic.ttf");
    let original_contents = fs::read(&changed)?;
    let mut corrupted = original_contents.clone();
    corrupted[0] ^= 0x17;
    fs::write(&changed, corrupted)?;
    fs::File::options()
        .write(true)
        .open(&unchanged)?
        .set_times(
            fs::FileTimes::new()
                .set_modified(std::time::UNIX_EPOCH + std::time::Duration::from_secs(946_684_800)),
        )?;
    let timestamp = fs::metadata(&unchanged)?.modified()?;

    sandbox.install_gut()?;
    assert_eq!(fs::metadata(&unchanged)?.modified()?, timestamp);
    assert_eq!(fs::read(&changed)?, original_contents);
    assert_eq!(
        fs::read(sandbox.project.join("addons/gut/gut_loader.gd"))?,
        include_bytes!("../../../../resources/validation/gut_loader.gd")
    );
    assert_eq!(fixture.files.capture(&fixture.project)?, original);
    Ok(())
}

#[cfg(windows)]
#[test]
fn gut_reuse_does_not_skip_readonly_or_nonregular_members() -> Result<()> {
    let fixture = Fixture::new()?;
    let run = fixture.run(None)?;
    let sandbox = sandbox::Sandbox::prepare(&fixture.files, &run)?;
    sandbox.install_gut()?;
    let member = sandbox
        .project
        .join("addons/gut/fonts/LobsterTwo-Regular.ttf");
    let original = fs::metadata(&member)?.permissions();
    let mut readonly = original.clone();
    readonly.set_readonly(true);
    fs::set_permissions(&member, readonly)?;
    let result = sandbox.install_gut();
    let still_readonly = fs::metadata(&member)?.permissions().readonly();
    fs::set_permissions(&member, original)?;
    assert!(result.is_err() && still_readonly);

    fs::rename(&member, sandbox.output.join("original_test_member"))?;
    fs::create_dir(&member)?;
    assert!(sandbox.install_gut().is_err());
    assert!(fs::metadata(&member)?.is_dir());
    Ok(())
}

#[cfg(unix)]
#[test]
fn gut_reuse_retains_the_existing_symbolic_link_rejection() -> Result<()> {
    let fixture = Fixture::new()?;
    let run = fixture.run(None)?;
    let sandbox = sandbox::Sandbox::prepare(&fixture.files, &run)?;
    sandbox.install_gut()?;
    let member = sandbox
        .project
        .join("addons/gut/fonts/LobsterTwo-Regular.ttf");
    let other = sandbox.output.join("known_test_member");
    fs::rename(&member, &other)?;
    let contents = fs::read(&other)?;
    std::os::unix::fs::symlink(&other, &member)?;
    assert!(sandbox.install_gut().is_err());
    assert_eq!(fs::read(&other)?, contents);
    Ok(())
}

#[test]
#[ignore = "requires BEAVER_TEST_GODOT pointing to a real Godot editor"]
fn gut_junit_real_engine_preserves_exact_escaped_script_paths() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    let f = Fixture::new()?;
    // This fixture does not export a game or need the metadata-only preset.
    fs::remove_file(f.project.join("export_presets.cfg"))?;
    let scripts = [
        ("tests/UI & Audio", "test_motion.gd"),
        ("tests/普通", "test_control.gd"),
    ];
    for (directory, name) in scripts {
        fs::create_dir_all(f.project.join(directory))?;
        fs::write(
            f.project.join(directory).join(name),
            "extends GutTest\nfunc test_case() -> void:\n\tassert_eq(2 + 2, 4)\n",
        )?;
    }
    fs::write(
        f.project.join("beaver.validation.json"),
        r#"{"code":{"directories":["tests/UI & Audio","tests/普通"]}}"#,
    )?;
    let original = f.files.capture(&f.project)?;
    let mut run = f.run(None)?;
    runner::execute(
        &f.files,
        Path::new(&engine),
        None,
        &mut run,
        &AtomicBool::new(false),
        |_| {},
    );
    anyhow::ensure!(
        super::code::green(&run),
        "GUT did not accept the exact escaped source: {:?}",
        run.error
    );
    super::code::validate(&f.files, &run)?;
    let report = run.code.as_ref().context("GUT report missing")?;
    assert_eq!(report.passed, 2);
    let mut actual: Vec<_> = report.cases.iter().map(|case| case.file.as_str()).collect();
    actual.sort_unstable();
    assert_eq!(
        actual,
        [
            "tests/UI & Audio/test_motion.gd",
            "tests/普通/test_control.gd"
        ]
    );
    let output = super::repository::run_dir(&f.files, &run.id)?;
    let raw = fs::read_to_string(output.join("gut.xml"))?;
    assert!(raw.contains(r#"classname="tests/UI &amp; Audio/test_motion.gd""#));
    assert_eq!(f.files.capture(&f.project)?, original);
    Ok(())
}

#[test]
fn validation_workspace_keeps_verified_bytes_private_and_refuses_missing_or_corrupt_blobs(
) -> Result<()> {
    let fixture = Fixture::project()?;
    let run = fixture.run(None)?;
    let destination = super::repository::run_dir(&fixture.files, &run.id)?;
    let hash = &run.snapshot["game.gd"];
    let blob = fixture.files.blob(hash)?;
    let expected = fs::read(&blob)?;
    let sandbox = sandbox::Sandbox::prepare(&fixture.files, &run)?;
    let project = sandbox.project.clone();
    assert_eq!(fs::read(project.join("game.gd"))?, expected);
    assert_eq!(fs::read(fixture.project.join("game.gd"))?, expected);
    assert_eq!(
        crate::files::file_hash(&project.join("game.gd"))?.as_ref(),
        Some(hash)
    );

    // Cancellation stays at the original pre-spawn boundary, even after the
    // disposable workspace is fully prepared.
    let cancelled = sandbox.execute(
        &sandbox.output.join("this-engine-does-not-exist"),
        &["--version"],
        1,
        &AtomicBool::new(true),
    );
    assert!(cancelled
        .err()
        .context("cancelled engine unexpectedly ran")?
        .to_string()
        .contains("工具操作已取消"));

    fs::write(project.join("game.gd"), b"scratch edit")?;
    assert_eq!(fs::read(&blob)?, expected);
    let receipt = destination.join("completed-evidence.log");
    fs::write(&receipt, b"retained evidence")?;
    drop(sandbox);
    assert!(!project.exists());
    assert_eq!(fs::read(&receipt)?, b"retained evidence");

    let mut broken = expected.clone();
    broken[0] ^= 1;
    fs::write(&blob, broken)?;
    for missing in [false, true] {
        if missing {
            fs::remove_file(&blob)?;
        }
        let error = sandbox::Sandbox::prepare(&fixture.files, &run)
            .err()
            .context("invalid historical bytes must not produce a sandbox")?;
        assert_eq!(error.to_string(), "快照内容缺失或损坏");
        for item in fs::read_dir(&destination)? {
            assert!(!item?
                .file_name()
                .to_string_lossy()
                .starts_with("workspace-"));
        }
        assert_eq!(fs::read(&receipt)?, b"retained evidence");
    }
    Ok(())
}

#[test]
fn validation_workspace_refuses_to_populate_an_already_existing_child() -> Result<()> {
    let fixture = Fixture::project()?;
    let run = fixture.run(None)?;
    let temporary = tempfile::Builder::new()
        .prefix("dedicated-workspace-")
        .tempdir_in(fixture._temp.path())?;
    let project = temporary.path().join("project");
    fs::create_dir(&project)?;
    let sentinel = project.join("already-present.txt");
    fs::write(&sentinel, b"keep this")?;
    let error = fixture
        .files
        .restore_validation_workspace(&run.snapshot, &temporary)
        .expect_err("creating the private input path must be exclusive");
    assert_eq!(
        error
            .downcast_ref::<std::io::Error>()
            .map(std::io::Error::kind),
        Some(std::io::ErrorKind::AlreadyExists)
    );
    assert_eq!(fs::read(sentinel)?, b"keep this");
    assert_eq!(fs::read_dir(project)?.count(), 1);
    Ok(())
}
