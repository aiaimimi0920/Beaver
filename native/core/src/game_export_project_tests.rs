use super::*;
use crate::{project_runtime::ProjectRuntime, project_storage::ProjectStore};

const PRESETS: &str = "[preset.0]\nname=\"Desktop\"\nplatform=\"Windows Desktop\"\n";

#[test]
fn sibling_binding_changes_only_execution_copy_and_retains_dependency_directory() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    let snapshot = files.capture(&fixture.root)?;
    let bundle = crate::godot_bundle::Bundle {
        directory: fixture._temp.path().to_owned(),
        debug: fixture._temp.path().join(crate::godot_bundle::DEBUG),
        release: fixture._temp.path().join(crate::godot_bundle::RELEASE),
        version: "4.8.dev.custom_build.38b6ddee7".into(),
    };
    let mut job = fixture.prepare(&snapshot)?;
    job.bind_bundle(&bundle)?;
    assert!(
        fs::read_to_string(job.workspace.path().join("export_presets.cfg"))?
            .contains(crate::godot_bundle::RELEASE)
    );
    assert_eq!(job.template_directory, Some(bundle.directory.clone()));
    assert_eq!(
        fs::read_to_string(fixture.root.join("export_presets.cfg"))?,
        PRESETS
    );
    assert_eq!(files.capture(&fixture.root)?, snapshot);
    assert_eq!(
        fs::read_to_string(files.blob(&snapshot["export_presets.cfg"])?)?,
        PRESETS
    );
    Ok(())
}

struct Fixture {
    runtime: ProjectRuntime,
    root: PathBuf,
    scratch: PathBuf,
    destination: PathBuf,
    _temp: tempfile::TempDir,
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let root = temp.path().join("project");
        let scratch = temp.path().join("host");
        let destination = temp.path().join("exports");
        for path in [&root, &scratch, &destination] {
            fs::create_dir(path)?;
        }
        fs::write(root.join("project.godot"), "config_version=5\n")?;
        fs::write(root.join("export_presets.cfg"), PRESETS)?;
        fs::write(root.join("scene.tscn"), "frozen scene")?;
        let runtime = ProjectStore::initialize(&root, "p")?.into_runtime();
        Ok(Self {
            runtime,
            root,
            scratch,
            destination,
            _temp: temp,
        })
    }

    fn project(&self) -> Value {
        json!({"id":"p", "name":"Game", "path":self.root})
    }

    fn prepare(&self, snapshot: &Snapshot) -> Result<Prepared> {
        prepare_snapshot(
            &self.runtime.files(),
            &self.scratch,
            &self.project(),
            &self.destination,
            "Desktop",
            snapshot,
        )
    }
}

#[test]
fn requires_a_sidecar_only_for_the_selected_frozen_windows_explicit_false() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    let path = fixture.root.join("export_presets.cfg");
    for (platform, options, required) in [
        (
            "Windows Desktop",
            "binary_format/embed_pck=false ; external",
            true,
        ),
        ("Windows Desktop", "binary_format/embed_pck=true", false),
        (
            "Windows Desktop",
            "binary_format/embed_pck=false\nbinary_format/embed_pck=true",
            false,
        ),
        (
            "Windows Desktop",
            "binary_format/embed_pck=\"false\"",
            false,
        ),
        ("Windows Desktop", "", false),
        ("Linux", "binary_format/embed_pck=false", false),
        ("macOS", "binary_format/embed_pck=false", false),
    ] {
        fs::write(&path, format!(
            "[preset.0]\nname=\"Desktop\"\nplatform=\"{platform}\"\n[preset.0.options]\n{options}\n\
             [preset.1]\nname=\"Different\"\nplatform=\"Windows Desktop\"\n[preset.1.options]\nbinary_format/embed_pck=false\n"
        ))?;
        let frozen = files.capture(&fixture.root)?;
        // Selection must come from the authorized snapshot, not today's editor.
        fs::write(
            &path,
            format!(
                "{PRESETS}[preset.0.options]\nbinary_format/embed_pck={}\n",
                required
            ),
        )?;
        let job = fixture.prepare(&frozen)?;
        assert_eq!(job.requires_windows_pck, required, "{platform}: {options}");
    }
    Ok(())
}

#[test]
fn captured_payload_requires_the_exact_nonempty_root_pack_before_manifest() -> Result<()> {
    let fixture = Fixture::new()?;
    let root = &fixture.destination;
    fs::write(root.join("Game.exe"), "temporary entry marker")?;
    let interrupted = export_bundle::capture(root)?;
    let failure = check_required_pack(&interrupted, true)
        .unwrap_err()
        .to_string();
    assert!(failure.contains("Game.pck") && failure.contains("未生成交付清单"));
    check_required_pack(&interrupted, false)?;

    fs::create_dir(root.join("nested"))?;
    fs::write(root.join("nested/Game.pck"), "nested copy")?;
    fs::write(root.join("Renamed.pck"), "different entry")?;
    assert!(check_required_pack(&export_bundle::capture(root)?, true).is_err());

    let exact = root.join("Game.pck");
    fs::write(&exact, [])?;
    assert!(check_required_pack(&export_bundle::capture(root)?, true).is_err());
    fs::write(&exact, "nonempty pack fixture")?;
    check_required_pack(&export_bundle::capture(root)?, true)?;
    Ok(())
}

#[test]
fn ambiguous_export_names_fail_before_preparing_a_workspace() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    let missing_scratch = fixture._temp.path().join("must-not-create-workspace");
    for (platform, comment) in [
        ("Windows Desktop", ""),
        ("Web", ""),
        ("Linux", " ; duplicate preset annotation"),
    ] {
        let config = format!(
            "{PRESETS}[preset.1]{comment}\nname=\"Desktop\"{comment}\nplatform=\"{platform}\"{comment}\n"
        );
        fs::write(fixture.root.join("export_presets.cfg"), &config)?;
        let snapshot = files.capture(&fixture.root)?;
        let preflight = snapshot_preset(&files, &snapshot, "Desktop")
            .err()
            .context("ambiguous frozen preset passed preflight")?;
        assert!(preflight.to_string().contains("预设重名"));
        let error = prepare_snapshot(
            &files,
            &missing_scratch,
            &fixture.project(),
            &fixture.destination,
            "Desktop",
            &snapshot,
        )
        .err()
        .context("ambiguous preset prepared an execution copy")?;
        assert_eq!(error.to_string(), preflight.to_string());
        assert!(!missing_scratch.exists());
        assert!(fs::read_dir(&fixture.destination)?.next().is_none());
        assert_eq!(
            fs::read_to_string(files.blob(&snapshot["export_presets.cfg"])?)?,
            config
        );
    }
    Ok(())
}

#[test]
fn annotated_windows_preset_freezes_exact_selection_and_template() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    let name = r#"出口; "fallback" \\ beta;"#;
    let quoted = serde_json::to_string(name)?;
    let config = format!(
        "{PRESETS}[preset.1] ; publisher route\nname={quoted} ; release label\n\
         platform=\"Windows Desktop\" ; target\n[preset.1.options] ; exported separately\n\
         custom_template/release=\"res://bin/template; stable.exe\" ; selected template\n\
         binary_format/embed_pck=false ; deliver Game.pck too\n\
         [preset.0.options] ; not selected\ncustom_template/release=\"unused.exe\" ; unchanged\n"
    );
    fs::create_dir(fixture.root.join("bin"))?;
    fs::write(fixture.root.join("bin/template; stable.exe"), "fixture")?;
    let path = fixture.root.join("export_presets.cfg");
    fs::write(&path, &config)?;
    assert_eq!(presets(&fixture.root)?, ["Desktop", name]);
    let snapshot = files.capture(&fixture.root)?;
    snapshot_preset(&files, &snapshot, name)?;
    // Live changes cannot override the requested frozen preset.
    fs::write(&path, PRESETS)?;
    let job = prepare_snapshot(
        &files,
        &fixture.scratch,
        &fixture.project(),
        &fixture.destination,
        name,
        &snapshot,
    )?;
    assert_eq!(job.target.name, name);
    assert_eq!(job.target.entry, "Game.exe");
    assert!(job.requires_windows_pck);
    assert_eq!(
        job.template_directory,
        Some(fs::canonicalize(job.workspace.path().join("bin"))?)
    );
    assert_eq!(
        fs::read_to_string(job.workspace.path().join("export_presets.cfg"))?,
        config
    );
    assert_eq!(
        fs::read_to_string(files.blob(&snapshot["export_presets.cfg"])?)?,
        config
    );
    assert_eq!(fs::read_to_string(&path)?, PRESETS);
    assert!(fs::read_dir(&fixture.destination)?.next().is_none());
    Ok(())
}

#[test]
fn annotated_preset_keeps_template_validation_failures() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    for template in [
        r#""unclosed ; comment"#,
        r#""invalid\q.exe" ; invalid escape"#,
        r#""res://missing.exe" ; not a local template"#,
    ] {
        let config =
            format!("{PRESETS}[preset.0.options] ; selected\ncustom_template/release={template}\n");
        fs::write(fixture.root.join("export_presets.cfg"), &config)?;
        let snapshot = files.capture(&fixture.root)?;
        assert!(fixture.prepare(&snapshot).is_err(), "{template}");
        assert!(fs::read_dir(&fixture.destination)?.next().is_none());
        assert!(fs::read_dir(&fixture.scratch)?.next().is_none());
        assert_eq!(
            fs::read_to_string(files.blob(&snapshot["export_presets.cfg"])?)?,
            config
        );
    }
    Ok(())
}

#[test]
fn unique_export_uses_only_its_exact_options_section() -> Result<()> {
    let fixture = Fixture::new()?;
    for name in ["chosen", "other"] {
        fs::create_dir(fixture.root.join(name))?;
        fs::write(
            fixture.root.join(name).join("template.exe"),
            "fixture template",
        )?;
    }
    let config = format!(
        "{PRESETS}[preset.0.options]\ncustom_template/release=\"res://chosen/template.exe\"\n\
         [irrelevant]\nname=\"Desktop\"\n[irrelevant.options]\ncustom_template/release=\"res://other/template.exe\"\n"
    );
    fs::write(fixture.root.join("export_presets.cfg"), &config)?;
    let files = fixture.runtime.files();
    let snapshot = files.capture(&fixture.root)?;
    snapshot_preset(&files, &snapshot, "Desktop")?;
    let job = fixture.prepare(&snapshot)?;
    assert_eq!(job.target.entry, "Game.exe");
    assert_eq!(
        job.template_directory,
        Some(fs::canonicalize(job.workspace.path().join("chosen"))?)
    );
    assert_eq!(
        fs::read_to_string(fixture.root.join("export_presets.cfg"))?,
        config
    );
    Ok(())
}

#[test]
fn missing_and_non_desktop_names_remain_distinct_prepare_errors() -> Result<()> {
    let fixture = Fixture::new()?;
    fs::write(
        fixture.root.join("export_presets.cfg"),
        format!("{PRESETS}[preset.1]\nname=\"Web target\"\nplatform=\"Web\"\n"),
    )?;
    let files = fixture.runtime.files();
    let snapshot = files.capture(&fixture.root)?;
    for (name, message) in [
        ("Missing", "预设不存在"),
        ("Web target", "仅支持 Windows、Linux、macOS"),
    ] {
        assert!(snapshot_preset(&files, &snapshot, name).is_err());
        let error = prepare_snapshot(
            &files,
            &fixture.scratch,
            &fixture.project(),
            &fixture.destination,
            name,
            &snapshot,
        )
        .err()
        .context("invalid preset unexpectedly prepared")?;
        assert!(error.to_string().contains(message));
    }
    assert!(fs::read_dir(&fixture.destination)?.next().is_none());
    Ok(())
}

#[test]
fn internal_export_freezes_project_content_in_separate_scratch() -> Result<()> {
    let fixture = Fixture::new()?;
    fs::create_dir(fixture.root.join("templates"))?;
    fs::write(fixture.root.join("templates/release.exe"), "template")?;
    fs::write(
        fixture.root.join("export_presets.cfg"),
        format!(
        "{PRESETS}[preset.0.options]\ncustom_template/release=\"res://templates/release.exe\"\n"
    ),
    )?;
    let files = fixture.runtime.files();
    let job = prepare(
        &files,
        &fixture.scratch,
        &fixture.project(),
        &fixture.destination,
        "Desktop",
    )?;
    fs::write(fixture.root.join("scene.tscn"), "new live scene")?;
    let workspace = job.workspace.path().to_owned();
    assert_eq!(
        fs::canonicalize(workspace.parent().unwrap())?,
        fs::canonicalize(&fixture.scratch)?
    );
    assert_eq!(
        fs::read_to_string(workspace.join("scene.tscn"))?,
        "frozen scene"
    );
    assert_eq!(
        job.template_directory,
        Some(fs::canonicalize(workspace.join("templates"))?)
    );
    assert!(!workspace.join(".beaver").exists());
    assert!(files
        .blob(&files.capture(&fixture.root)?["project.godot"])?
        .is_file());
    assert!(!fixture.scratch.join("blobs").exists());
    assert!(fs::read_dir(&fixture.destination)?.next().is_none());
    drop(job);
    assert!(!workspace.exists());
    Ok(())
}

#[test]
fn frozen_export_survives_relocation_and_ignores_live_presets() -> Result<()> {
    let fixture = Fixture::new()?;
    let snapshot = fixture.runtime.files().capture(&fixture.root)?;
    let Fixture {
        runtime,
        root,
        scratch,
        destination,
        _temp,
    } = fixture;
    drop(runtime);
    let moved = _temp.path().join("moved");
    fs::rename(root, &moved)?;
    let runtime = ProjectStore::open(&moved, "p")?.into_runtime();
    fs::write(moved.join("export_presets.cfg"), "invalid live preset")?;
    fs::write(moved.join("scene.tscn"), "new live scene")?;
    snapshot_preset(&runtime.files(), &snapshot, "Desktop")?;
    let job = prepare_snapshot(
        &runtime.files(),
        &scratch,
        &json!({"path":moved}),
        &destination,
        "Desktop",
        &snapshot,
    )?;
    drop(runtime);
    assert_eq!(job.target.name, "Desktop");
    assert_eq!(
        fs::read_to_string(job.workspace.path().join("scene.tscn"))?,
        "frozen scene"
    );
    assert_eq!(
        fs::read_to_string(job.workspace.path().join("export_presets.cfg"))?,
        PRESETS
    );
    assert!(!scratch.join("blobs").exists());
    Ok(())
}

#[test]
fn missing_or_corrupt_project_blobs_never_fall_back_to_host_content() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    let snapshot = files.capture(&fixture.root)?;
    let legacy = Files::new(fixture.scratch.clone());
    assert_eq!(legacy.capture(&fixture.root)?, snapshot);
    for relative in ["scene.tscn", "export_presets.cfg"] {
        let blob = files.blob(&snapshot[relative])?;
        let original = fs::read(&blob)?;
        fs::remove_file(&blob)?;
        assert!(fixture.prepare(&snapshot).is_err());
        fs::write(&blob, "corrupt")?;
        assert!(fixture.prepare(&snapshot).is_err());
        fs::write(blob, original)?;
    }
    assert_eq!(fs::read_dir(&fixture.scratch)?.count(), 1);
    let job = fixture.prepare(&snapshot)?;
    assert_eq!(
        fs::read_to_string(job.workspace.path().join("scene.tscn"))?,
        "frozen scene"
    );
    Ok(())
}

#[test]
fn legacy_export_keeps_external_templates_and_destination_rules() -> Result<()> {
    let fixture = Fixture::new()?;
    let template = fixture._temp.path().join("release.exe");
    fs::write(&template, "external template")?;
    fs::write(
        fixture.root.join("export_presets.cfg"),
        format!(
            "{PRESETS}[preset.0.options]\ncustom_template/release={}\n",
            serde_json::to_string(&template)?
        ),
    )?;
    let files = Files::new(fixture.scratch.clone());
    let snapshot = files.capture(&fixture.root)?;
    let job = prepare(
        &files,
        &fixture.scratch,
        &fixture.project(),
        &fixture.destination,
        "Desktop",
    )?;
    assert_eq!(
        job.template_directory,
        Some(fs::canonicalize(fixture._temp.path())?)
    );
    assert!(!job.workspace.path().join("release.exe").exists());
    assert!(prepare_snapshot(
        &files,
        &fixture.scratch,
        &fixture.project(),
        &fixture.root,
        "Desktop",
        &snapshot
    )
    .is_err());
    assert_eq!(files.capture(&fixture.root)?, snapshot);
    assert_eq!(fs::read_to_string(template)?, "external template");
    Ok(())
}

#[test]
fn frozen_export_only_decodes_the_selected_release_template() -> Result<()> {
    let fixture = Fixture::new()?;
    let files = fixture.runtime.files();
    let preset_path = fixture.root.join("export_presets.cfg");
    let config = format!(
        "{PRESETS}runnable=true\nexport_filter=\"all_resources\"\ninclude_filter=\"\"\n\
         exclude_filter=\"\"\n[preset.0.options]\n\
         binary_format/embed_pck=false\ncustom_template/release=\"res://templates/win.exe\"\n\
         [preset.1]\nname=\"Other\"\nplatform=\"Linux\"\nrunnable=false\n\
         export_filter=\"all_resources\"\ninclude_filter=\"\"\nexclude_filter=\"\"\n\
         [preset.1.options]\ncustom_template/release=&\"\" ; Godot StringName\n"
    );
    fs::create_dir(fixture.root.join("templates"))?;
    fs::write(fixture.root.join("templates/win.exe"), "selected template")?;
    fs::write(&preset_path, &config)?;
    let frozen = files.capture(&fixture.root)?;
    fs::write(&preset_path, PRESETS)?;

    let job = fixture.prepare(&frozen)?;
    assert_eq!(job.target.entry, "Game.exe");
    assert!(job.requires_windows_pck);
    assert_eq!(
        job.template_directory,
        Some(fs::canonicalize(job.workspace.path().join("templates"))?)
    );
    assert_eq!(
        fs::read_to_string(job.workspace.path().join("export_presets.cfg"))?,
        config
    );
    assert_eq!(fs::read_to_string(&preset_path)?, PRESETS);

    let missing_scratch = fixture._temp.path().join("must-not-create-workspace");
    let failure = prepare_snapshot(
        &files,
        &missing_scratch,
        &fixture.project(),
        &fixture.destination,
        "Other",
        &frozen,
    )
    .err()
    .context("non-string selected template unexpectedly passed strict decoding")?;
    assert!(failure.downcast_ref::<serde_json::Error>().is_some());
    assert!(!missing_scratch.exists());
    assert!(fs::read_dir(&fixture.destination)?.next().is_none());
    Ok(())
}
