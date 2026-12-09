use crate::files::safe_path;
use anyhow::{ensure, Context, Result};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Write},
    path::Path,
};

const CONFIG: &str = "project.godot";
const BOOTSTRAP: &str = "beaver_validation_runtime/initial_save_bootstrap.gd";

pub(super) fn stage(project: &Path, declarations: &[String]) -> Result<()> {
    if declarations.is_empty() {
        return Ok(());
    }
    let config = safe_path(project, CONFIG)?;
    ensure!(
        fs::symlink_metadata(&config)?.is_file(),
        "Visual initial saves require a regular project.godot"
    );
    let bootstrap = safe_path(project, BOOTSTRAP)?;
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&bootstrap)?
        .write_all(include_bytes!(
            "../../../../../resources/validation/initial_save_bootstrap.gd"
        ))?;
    reject_bootstrap_source(project, &bootstrap, declarations)?;

    // Godot reads the global fully qualified key before authored autoloads.
    // Leave every original byte (including an optional BOM) and setting order
    // untouched after this new line. The entry is not a global singleton.
    let mut original = File::open(&config)?;
    let mut updated = tempfile::NamedTempFile::new_in(project)?;
    writeln!(
        updated,
        "autoload/BeaverValidationSeed{}=\"res://{BOOTSTRAP}\"",
        crate::validation::repository::id().replace('-', "")
    )?;
    io::copy(&mut original, &mut updated)?;
    drop(original);
    updated
        .persist(config)
        .context("Cannot install initial save startup in validation copy")?;
    Ok(())
}
fn reject_bootstrap_source(
    project: &Path,
    bootstrap: &Path,
    declarations: &[String],
) -> Result<()> {
    let boot = fs::canonicalize(bootstrap)?;
    let root = fs::canonicalize(project)?;
    // Use the same ordinary path spelling as Godot on Windows: drive
    // namespace paths would not resolve Win32 aliases (e.g. trailing dots).
    #[cfg(windows)]
    let root = std::path::PathBuf::from(crate::validation::sandbox::engine_path(&root));
    for declaration in declarations {
        let relative = crate::validation::flow::relative(declaration)?;
        if fs::canonicalize(root.join(relative)).is_ok_and(|path| path == boot) {
            anyhow::bail!("Initial save source is a Beaver-generated runtime file: {relative}");
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn project(source: &[u8]) -> Result<tempfile::TempDir> {
        let temporary = tempfile::tempdir()?;
        fs::create_dir(temporary.path().join("beaver_validation_runtime"))?;
        fs::write(temporary.path().join(CONFIG), source)?;
        Ok(temporary)
    }

    #[test]
    fn stage_only_adds_an_early_autoload_for_declared_saves() -> Result<()> {
        // The source suffix is opaque, even for BOM, CRLF and authored autoloads.
        let authored = b"\xef\xbb\xbfconfig_version=5\r\n[autoload]\r\nBeaverValidationSeed=\"*res://original.gd\"\r\n";
        let fixture = project(authored)?;
        let path = fixture.path();
        stage(path, &[])?;
        assert_eq!(fs::read(path.join(CONFIG))?, authored);
        assert!(!path.join(BOOTSTRAP).exists());

        // A missing save still gets the renderer's normal terminal failure.
        stage(path, &["missing.save".into()])?;
        let installed = fs::read(path.join(CONFIG))?;
        let line = installed.iter().position(|&byte| byte == b'\n').unwrap();
        assert_eq!(&installed[line + 1..], authored);
        let (key, resource) = std::str::from_utf8(&installed[..line])?
            .split_once('=')
            .unwrap();
        let nonce = key.strip_prefix("autoload/BeaverValidationSeed").unwrap();
        assert_eq!(nonce.len(), 32);
        assert!(nonce.bytes().all(|byte| byte.is_ascii_hexdigit()));
        assert_eq!(
            resource,
            "\"res://beaver_validation_runtime/initial_save_bootstrap.gd\""
        );
        assert!(path.join(BOOTSTRAP).is_file());
        Ok(())
    }

    #[test]
    fn stage_rejects_generated_save_aliases_and_never_replaces_existing_runtime() -> Result<()> {
        let authored = b"config_version=5";
        let canonical = [
            BOOTSTRAP,
            "res://beaver_validation_runtime/initial_save_bootstrap.gd",
        ];
        #[cfg(windows)]
        let aliases = [
            "BEAVER_VALIDATION_RUNTIME/INITIAL_SAVE_BOOTSTRAP.GD",
            "beaver_validation_runtime./initial_save_bootstrap.gd.",
            "res://beaver_validation_runtime/initial_save_bootstrap.gd. ",
        ];
        #[cfg(not(windows))]
        let aliases: [&str; 0] = [];
        for name in canonical.into_iter().chain(aliases) {
            let fixture = project(authored)?;
            let error = stage(fixture.path(), &[name.into()]).unwrap_err();
            assert!(
                error.to_string().contains("generated runtime file"),
                "{error:#}"
            );
            assert_eq!(fs::read(fixture.path().join(CONFIG))?, authored);
        }

        let fixture = project(authored)?;
        let existing = fixture.path().join(BOOTSTRAP);
        fs::write(&existing, b"existing sandbox entry")?;
        assert!(stage(fixture.path(), &["ordinary.save".into()]).is_err());
        assert_eq!(fs::read(&existing)?, b"existing sandbox entry");
        assert_eq!(fs::read(fixture.path().join(CONFIG))?, authored);
        Ok(())
    }

    #[test]
    #[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
    fn real_visual_initial_saves_prepare_before_authored_autoloads() -> Result<()> {
        use crate::validation::{repository, runner, test_support::Fixture};
        use serde_json::{json, Value};
        use std::sync::atomic::AtomicBool;

        let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
        let mut successful_frame = None;
        for (label, bom, has_saves, missing) in [
            ("seeded", false, true, false),
            ("seeded-with-bom", true, true, false),
            ("no-saves", false, false, false),
            ("missing", false, true, true),
        ] {
            let mut fixture = Fixture::new()?;
            let root = &fixture.project;
            let cfg = concat!(
                "config_version=5\n[application]\nrun/main_scene=\"res://startup_fixture.tscn\"\n",
                "[autoload]\nSaveFirst=\"*res://initial_saves_startup_fixture.gd\"\n",
                "[display]\nwindow/size/viewport_width=320\nwindow/size/viewport_height=180\n",
                "window/size/initial_position_type=0\nwindow/size/initial_position=Vector2i(-32000,-32000)\n"
            );
            fs::write(
                root.join(CONFIG),
                if bom {
                    format!("\u{feff}{cfg}")
                } else {
                    cfg.into()
                },
            )?;
            // Keep an authored autoload from override.cfg as the second consumer.
            fs::write(
                root.join("override.cfg"),
                "[autoload]\nSaveSecond=\"*res://initial_saves_startup_fixture.gd\"\n",
            )?;
            fs::write(root.join("export_presets.cfg"), "")?;
            fs::write(
                root.join("initial_saves_startup_fixture.gd"),
                include_str!(
                    "../../../../../resources/validation/tests/initial_saves_startup_fixture.gd"
                ),
            )?;
            fs::write(
                root.join("startup_fixture.tscn"),
                "[gd_scene format=3]\n[node name=\"ReplayRoot\" type=\"Node2D\"]\n",
            )?;
            fs::create_dir(root.join("nested"))?;
            fs::write(root.join("nested/empty.bin"), b"")?;
            if !missing {
                fs::write(root.join("profile.save"), b"authored seed")?;
            }
            let original = fixture.files.capture(root)?;
            let mut flow = fixture.flow()?;
            flow.definition.config.width = 320;
            flow.definition.config.height = 180;
            flow.definition.config.seed = 725;
            flow.definition.config.locale = "ja".into();
            if has_saves {
                flow.definition.config.saves =
                    vec!["profile.save".into(), "res://nested/empty.bin".into()];
            }
            let first = if has_saves { "authored seed" } else { "absent" };
            let second = if has_saves {
                "mutated by startup"
            } else {
                "absent"
            };
            flow.definition.steps = serde_json::from_value(json!([
                {"id":"first-sees-seed","kind":"waitFor","node":"/root/SaveFirst","property":"initial","equals":first,"timeout":2},
                {"id":"second-sees-mutation","kind":"waitFor","node":"/root/SaveSecond","property":"initial","equals":second,"timeout":2},
                {"id":"first-order","kind":"waitFor","node":"/root/SaveFirst","property":"ordinal","equals":0,"timeout":2},
                {"id":"second-order","kind":"waitFor","node":"/root/SaveSecond","property":"ordinal","equals":1,"timeout":2},
                {"id":"zero-seed","kind":"waitFor","node":"/root/SaveFirst","property":"empty_exists","equals":has_saves,"timeout":2},
                {"id":"late-locale","kind":"waitFor","node":"/root/SaveFirst","property":"ready_locale","equals":"ja","timeout":2},
                {"id":"save-not-replaced","kind":"waitFor","node":"/root/SaveFirst","property":"ready_save","equals":second,"timeout":2},
                {"id":"result","kind":"capture"}
            ]))?;
            let mut run = fixture.run(Some(flow))?;
            runner::execute(
                &fixture.files,
                Path::new(&engine),
                None,
                &mut run,
                &AtomicBool::new(false),
                |_| {},
            );
            let record: Value = serde_json::from_slice(
                &fs::read(repository::run_dir(&fixture.files, &run.id)?.join("record.json"))
                    .with_context(|| format!("{label}: {:?}", run.error))?,
            )?;
            assert_eq!(
                fixture.files.capture(&fixture.project)?,
                original,
                "{label}"
            );
            if missing {
                assert_eq!(
                    run.status, "failed",
                    "{label}: {:?}\n{}",
                    run.error, run.log
                );
                assert_eq!(run.completed_steps, 0);
                assert!(run.evidence.is_empty());
                assert_eq!(record["complete"], false);
                assert_eq!(record["error"], "Cannot read initial save: profile.save");
                continue;
            }
            assert_eq!(
                run.status, "completed",
                "{label}: {:?}\n{}",
                run.error, run.log
            );
            assert_eq!(run.completed_steps, 8);
            assert_eq!(record["complete"], true);
            assert_eq!(run.evidence.len(), 1);
            let frame = &run.evidence[0];
            assert_eq!(frame.point, "result:capture");
            let expected = successful_frame.get_or_insert_with(|| frame.sha256.clone());
            assert_eq!(expected.as_str(), frame.sha256.as_str());
        }
        println!("initial_saves_startup_fixture_ok: four graphical runner cases");
        Ok(())
    }
}
