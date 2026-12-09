use super::*;

fn bundle(root: &Path) -> Result<Bundle> {
    for name in [DEBUG, RELEASE] {
        fs::write(root.join(name), "template")?;
    }
    Ok(Bundle {
        directory: root.to_owned(),
        debug: root.join(DEBUG),
        release: root.join(RELEASE),
        version: "4.8.dev.custom_build.38b6ddee7".into(),
    })
}

#[test]
fn matching_requires_full_custom_build_version() -> Result<()> {
    let version = "4.8.dev.custom_build.38b6ddee7";
    assert_eq!(crate::export_templates::version(version)?, "4.8.dev");
    assert!(crate::export_templates::release(version).is_err());
    require_version(version, version)?;
    for other in [
        "4.8.dev.custom_build.other",
        "4.5.1.stable.official.abc",
        "4.8.dev",
    ] {
        assert!(require_version(version, other).is_err());
    }
    Ok(())
}

#[test]
fn sibling_templates_never_fall_back_when_missing_or_invalid() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let cancelled = AtomicBool::new(false);
    assert!(discover(
        &temp.path().join("Godot_v4.5.1-stable_win64.exe"),
        &cancelled
    )?
    .is_none());
    let editor = temp.path().join("godot.windows.editor.x86_64.exe");
    assert!(discover(&editor, &cancelled)
        .unwrap_err()
        .to_string()
        .contains("缺失"));
    fs::write(temp.path().join(DEBUG), b"MZ")?;
    fs::write(temp.path().join(RELEASE), b"MZ")?;
    assert!(discover(&editor, &cancelled).is_err());
    Ok(())
}

#[test]
fn binding_only_rewrites_selected_options_and_adds_missing_options() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let bundle = bundle(temp.path())?;
    let config = "[preset.0]\nname=\"One\"\n[preset.0.options]\ncustom_template/release=\"other.exe\"\n[preset.1]\nname=\"Two\"\n[preset.1.options]\ncustom_template/debug=\"\"\ncustom_template/release=\"\"\nbinary_format/embed_pck=true\n";
    let output = bundle.preset(config, "Two", temp.path())?;
    assert!(output.contains("custom_template/release=\"other.exe\""));
    assert!(output.contains(DEBUG) && output.contains(RELEASE));
    assert!(output.contains("binary_format/embed_pck=true"));
    assert_eq!(output.matches("custom_template/release=").count(), 2);
    let missing = bundle.preset("[preset.0]\nname=\"Two\"\n", "Two", temp.path())?;
    assert!(missing.contains("[preset.0.options]"));
    assert_eq!(bundle.preset(&output, "Two", temp.path())?, output);
    Ok(())
}

#[test]
fn commented_sibling_binding_matches_exact_preset_and_preserves_other_lines() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let mut bundle = bundle(temp.path())?;
    bundle.release = temp.path().join("template; stable.exe");
    fs::write(&bundle.release, "fixture template")?;
    let name = r#"桌面; "fallback" \\ beta;"#;
    let quoted = serde_json::to_string(name)?;
    let unrelated =
        "[preset.1.options] ; other\ncustom_template/release=\"leave; this.exe\" ; untouched";
    let selected = "[preset.0.options] ; preserve section comment";
    let authored = "notes=\"literal; text\" ; preserve this option exactly";
    let config = format!(
        "[preset.0] ; release preset\nname={quoted} ; selected label\n\
         platform=\"Windows Desktop\" ; platform\n{selected}\n\
         custom_template/release=\"res://template; stable.exe\" ; already matches sibling\n\
         binary_format/architecture=\"x86_64\" ; explicit architecture\n{authored}\n\
         [preset.1]\nname=\"Other\"\n{unrelated}\n"
    );
    let output = bundle.preset(&config, name, temp.path())?;
    assert!(output.contains(unrelated) && output.contains(authored));
    let after_header = output.split_once(selected).unwrap().1;
    assert!(after_header.starts_with("\ncustom_template/debug="));
    assert!(after_header.contains("template; stable.exe"));
    assert!(output.contains("binary_format/architecture=\"x86_64\" ; explicit architecture"));
    assert_eq!(output.matches("custom_template/release=").count(), 2);
    assert_eq!(bundle.preset(&output, name, temp.path())?, output);
    let mismatch = config.replace(
        "custom_template/release=\"res://template; stable.exe\"",
        "custom_template/release=\"res://other.exe\"",
    );
    fs::write(temp.path().join("other.exe"), "unrelated")?;
    assert!(bundle.preset(&mismatch, name, temp.path()).is_err());
    let architecture = config.replace("\"x86_64\"", "\"arm64\"");
    assert!(bundle.preset(&architecture, name, temp.path()).is_err());
    let duplicate = format!("{config}[preset.2] ; duplicate\nname={quoted} ; duplicate\n");
    assert!(bundle.preset(&duplicate, name, temp.path()).is_err());
    Ok(())
}

#[test]
fn stringname_preset_metadata_keeps_exact_desktop_selection() -> Result<()> {
    use crate::{files::Files, game_export};
    let temp = tempfile::tempdir()?;
    let project = temp.path().join("project");
    let scratch = temp.path().join("host");
    let dest = temp.path().join("exports");
    for path in [&project, &scratch, &dest] {
        fs::create_dir(path)?;
    }
    let path = project.join("export_presets.cfg");
    let files = Files::new(temp.path().join("store"));
    let project_record = json!({"path": project});
    let capture = |config: &str| -> Result<_> {
        fs::write(&path, config)?;
        files.capture(&project)
    };
    let name = "设计; Release";
    for (label, platform) in [
        (r#""设计; Release""#, r#""Windows Desktop""#),
        (r#"&"设计; Release""#, r#""Windows Desktop""#),
        (r#""设计; Release""#, r#"&"Windows Desktop""#),
        (r#"&"设计; Release""#, r#"&"Windows Desktop""#),
    ] {
        let config = format!(
            "[preset.0] ; selected\nname={label} ; exact label\nplatform={platform}\n\
             [preset.0.options]\ncustom_template/release=\"\"\n"
        );
        let targets = game_export::targets(&config);
        assert_eq!(
            (targets[0].name.as_str(), targets[0].entry),
            (name, "Game.exe")
        );
        let snapshot = capture(&config)?;
        game_export::snapshot_preset(&files, &snapshot, name)?;
        assert!(game_export::snapshot_preset(&files, &snapshot, "设计; Release ").is_err());
        let prepared = game_export::prepare_snapshot(
            &files,
            &scratch,
            &project_record,
            &dest,
            name,
            &snapshot,
        )?;
        assert!(!prepared.uses_custom_template());
        let workspace = fs::read_dir(&scratch)?
            .next()
            .context("missing export workspace")??;
        assert_eq!(
            fs::read(workspace.path().join("export_presets.cfg"))?,
            config.as_bytes()
        );
    }
    let config = "[preset.0]\nname=&\"设计; Release\"\nplatform=&\"Windows Desktop\"\n";
    let duplicate = format!("{config}[preset.1]\nname=\"设计; Release\"\nplatform=\"Linux\"\n");
    assert!(
        game_export::snapshot_preset(&files, &capture(&duplicate)?, name)
            .unwrap_err()
            .to_string()
            .contains("预设重名")
    );
    let wrong_case = config.replace("Windows Desktop", "windows desktop");
    assert!(game_export::snapshot_preset(&files, &capture(&wrong_case)?, name).is_err());
    let template = format!("{config}[preset.0.options]\ncustom_template/release=&\"\"\n");
    let invalid_path = capture(&template)?;
    assert!(game_export::prepare_snapshot(
        &files,
        &scratch,
        &project_record,
        &dest,
        name,
        &invalid_path,
    )
    .is_err());
    for value in [
        "42",
        "false",
        r#"&["设计; Release"]"#,
        r#"&&"设计; Release""#,
        r#"& "设计; Release""#,
        r#"&"设计\q; Release""#,
        r#"&"设计; Release" true"#,
    ] {
        let malformed = format!("[preset.0]\nname={value}\nplatform=&\"Windows Desktop\"\n");
        assert!(
            game_export::snapshot_preset(&files, &capture(&malformed)?, name).is_err(),
            "{value}"
        );
    }
    let literal = "[preset.0]\nname=\"&Desktop\"\nplatform=\"Windows Desktop\"\n";
    let snapshot = capture(literal)?;
    game_export::snapshot_preset(&files, &snapshot, "&Desktop")?;
    assert!(game_export::snapshot_preset(&files, &snapshot, "Desktop").is_err());
    Ok(())
}

#[test]
fn stringname_focus_keeps_sibling_template_binding_strict() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let bundle = bundle(temp.path())?;
    let config = "[preset.0] ; selected\nname=&\"设计; Release\" ; label\n\
                  platform=&\"Windows Desktop\"\n[preset.0.options]\n\
                  custom_template/release=\"\"\nbinary_format/architecture=\"x86_64\"\n\
                  [preset.1]\nname=\"Other\"\n[preset.1.options]\n\
                  custom_template/release=\"leave; other.exe\" ; untouched\n";
    let name = "设计; Release";
    let output = bundle.preset(config, name, temp.path())?;
    assert!(output.contains("name=&\"设计; Release\" ; label"));
    assert!(output.contains("platform=&\"Windows Desktop\""));
    assert!(output.contains("custom_template/release=\"leave; other.exe\" ; untouched\n"));
    assert!(output.contains("[preset.0.options]\ncustom_template/debug="));
    assert!(output.contains(DEBUG) && output.contains(RELEASE));
    let plain = config.replace("=&", "=");
    assert_eq!(
        output.replace("=&", "="),
        bundle.preset(&plain, name, temp.path())?
    );
    let duplicate = format!("{config}[preset.2]\nname=\"设计; Release\"\n");
    assert!(bundle.preset(&duplicate, name, temp.path()).is_err());
    let template = config.replace(
        "custom_template/release=\"\"",
        "custom_template/release=&\"\"",
    );
    assert!(bundle.preset(&template, name, temp.path()).is_err());
    let architecture = config.replace("architecture=\"x86_64\"", "architecture=\"arm64\"");
    assert!(bundle.preset(&architecture, name, temp.path()).is_err());
    Ok(())
}

#[test]
fn conflicting_templates_architectures_and_ambiguous_presets_are_rejected() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let bundle = bundle(temp.path())?;
    fs::write(temp.path().join("other.exe"), "old template")?;
    let base = "[preset.0]\nname=\"Desktop\"\n[preset.0.options]\n";
    assert!(bundle
        .preset(
            &format!("{base}custom_template/release=\"res://other.exe\"\n"),
            "Desktop",
            temp.path()
        )
        .is_err());
    assert!(bundle
        .preset(
            &format!("{base}binary_format/architecture=\"arm64\"\n"),
            "Desktop",
            temp.path()
        )
        .is_err());
    assert!(bundle
        .preset(
            &format!("{base}[preset.1]\nname=\"Desktop\"\n"),
            "Desktop",
            temp.path()
        )
        .is_err());
    assert!(bundle.preset(base, "Missing", temp.path()).is_err());
    assert_eq!(
        fs::read_to_string(temp.path().join("other.exe"))?,
        "old template"
    );
    Ok(())
}

#[test]
fn bare_beta_custom_build_requires_exact_template_version() -> Result<()> {
    let editor = "4.8.beta.custom_build.aa99fb9b9";
    assert_eq!(crate::export_templates::version(editor)?, "4.8.beta");
    require_version(editor, editor)?;
    for other in [
        "4.8.beta.custom_build.other",
        "4.8.beta1.custom_build.aa99fb9b9",
        "4.8.stable.official.aa99fb9b9",
    ] {
        assert!(require_version(editor, other).is_err());
    }
    for value in [
        editor,
        "4.8.beta.official.aa99fb9b9",
        "4.8.stable.custom_build.aa99fb9b9",
    ] {
        assert!(crate::export_templates::release(value).is_err());
    }
    assert!(crate::export_templates::version("4.8.betamax.custom_build.x").is_err());
    assert!(crate::export_templates::release("4.8.stable.official.aa99fb9b9").is_ok());
    Ok(())
}
