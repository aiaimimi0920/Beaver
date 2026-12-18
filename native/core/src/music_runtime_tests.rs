use super::startup::SCENE_HEADER;
use super::*;
use crate::{media::Media, task_actions};

const SCORE: &str = include_str!("../../../resources/music/harbor.bmus");
const PROJECT: &str = "config_version=5\n[application]\nconfig/name=\"Contract\"\n";
const PRESETS: &str = include_str!("../../../resources/templates/blank/export_presets.cfg");
const THEME: &str = "main.bmus";

#[test]
fn game_plugin_does_not_import_host_crt_math() -> Result<()> {
    use object::Object;
    if LIBRARY.is_empty() {
        return Ok(());
    }
    let plugin = object::read::pe::PeFile64::parse(LIBRARY)?;
    let imports = plugin.imports()?;
    assert!(!imports.is_empty());
    for symbol in imports {
        let library = std::str::from_utf8(symbol.library())?.to_ascii_lowercase();
        let name = std::str::from_utf8(symbol.name())?;
        assert!(
            !library.contains("crt")
                && !matches!(name, "sinf" | "cosf" | "expf" | "exp2f" | "exp2"),
            "unexpected dynamic math dependency {library}!{name}"
        );
    }
    Ok(())
}

#[test]
fn notices_are_specific_to_the_plugin_and_never_overwrite_an_export() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().join("project");
    let out = tmp.path().join("export");
    project(&root)?;
    fs::create_dir(&out)?;
    include_notices(&root, &out)?;
    assert!(!out.join(NOTICE_NAME).exists());
    if LIBRARY.is_empty() {
        return Ok(());
    }
    install(&root, THEME)?;
    include_notices(&root, &out)?;
    let text = fs::read_to_string(out.join(NOTICE_NAME))?;
    assert!(text.contains("Mozilla Public License Version 2.0"));
    assert!(text.contains("/godot/godot-0.5.6.crate"));
    assert!(text.contains("LICENSE-UNICODE"));
    let plugin = out.join("beaver_music_godot.dll");
    fs::write(&plugin, LIBRARY)?;
    verify_plugin(&crate::export_bundle::capture(&out)?)?;
    fs::write(&plugin, "mismatched plugin")?;
    let error = verify_plugin(&crate::export_bundle::capture(&out)?).unwrap_err();
    assert!(error.to_string().contains("音乐运行库"));
    fs::write(out.join(NOTICE_NAME), "different")?;
    assert!(include_notices(&root, &out).is_err());
    let records = crate::export_bundle::capture(&out)?;
    let error = verify_plugin(&records).unwrap_err();
    assert!(error.to_string().contains("许可声明"));
    assert_eq!(fs::read_to_string(out.join(NOTICE_NAME))?, "different");
    Ok(())
}

fn project(root: &Path) -> Result<()> {
    fs::create_dir(root)?;
    fs::write(root.join(THEME), SCORE)?;
    fs::write(root.join("project.godot"), PROJECT)?;
    fs::write(root.join("export_presets.cfg"), PRESETS)?;
    Ok(())
}

#[test]
fn startup_binding_requires_a_canonical_project_score() -> Result<()> {
    for bad in [
        "../bad.bmus",
        "/evil.bmus",
        "music//bad.bmus",
        "break\n.bmus",
        "C:/other.bmus",
        "voice.wav",
    ] {
        let scene = format!(
            "{SCENE_HEADER}{}\n",
            serde_json::to_string(&format!("res://{bad}"))?
        );
        assert!(Startup::parse(scene.as_bytes()).is_err());
    }
    let scene = format!("{SCENE_HEADER}\"res://music/星港.bmus\"\n");
    assert_eq!(Startup::parse(scene.as_bytes())?.path, "music/星港.bmus");
    assert!(Startup::parse(format!("{scene}volume_db=9\n").as_bytes()).is_err());
    Ok(())
}

#[tokio::test]
async fn install_check_rebind_and_conflicts_are_explicit() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("project");
    project(&root)?;
    let media = Media::new(root.clone(), "{}")?;
    let input = json!({"path":THEME});
    assert!(media
        .call(NAME, json!({"path":THEME, "override":true}))
        .await
        .is_err());
    let first = media.call(NAME, input.clone()).await;
    if LIBRARY.is_empty() {
        assert!(first.unwrap_err().to_string().contains("未内嵌"));
        assert_eq!(fs::read_to_string(root.join("project.godot"))?, PROJECT);
        return Ok(());
    }
    let installed: Value = serde_json::from_str(&first?)?;
    assert_eq!(installed["runtimeVerified"], false);
    assert_eq!(installed["changed"].as_array().unwrap().len(), 6);
    let again: Value = serde_json::from_str(&media.call(NAME, input.clone()).await?)?;
    assert_eq!(again["changed"], json!([]));
    fs::write(root.join("other.bmus"), SCORE)?;
    assert_eq!(install(&root, "other.bmus")?, vec![SCENE]);
    fs::write(root.join(SCENE), "user scene")?;
    assert!(media.call(NAME, input).await.is_err());
    assert_eq!(fs::read_to_string(root.join(SCENE))?, "user scene");

    let conflict = temp.path().join("conflict");
    project(&conflict)?;
    fs::create_dir_all(conflict.join("addons/beaver_music"))?;
    fs::write(conflict.join(PLAYER), "user code")?;
    assert!(install(&conflict, THEME).is_err());
    let startup = Startup::from_project(&conflict, THEME, StartupMode::Score)?;
    assert!(install_checked(&conflict, startup, true).is_err());
    assert!(!conflict.join(DLL).exists());
    assert_eq!(fs::read_to_string(conflict.join(PLAYER))?, "user code");
    assert_eq!(fs::read_to_string(conflict.join("project.godot"))?, PROJECT);
    Ok(())
}

#[test]
fn rollback_restores_project_and_preserves_others_in_godot_cache() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("project");
    project(&root)?;
    let data = temp.path().join("data");
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    store.put("project", "p", &json!({"path":root}))?;
    let before = files.capture(&root)?;
    let apply = |s: &mut Store, revision: &str| attach(s, &files, "p", THEME, revision);
    assert!(apply(&mut store, &"0".repeat(64)).is_err());
    assert_eq!(before, files.capture(&root)?);
    let task = apply(&mut store, &before[THEME]);
    if LIBRARY.is_empty() {
        assert!(task.unwrap_err().to_string().contains("未内嵌"));
        return Ok(());
    }
    let task = task?;
    assert_eq!(task["baseline"][THEME], before[THEME]);
    assert!(verify_plugin(&[]).is_err());
    let list = root.join(".godot/extension_list.cfg");
    fs::create_dir(root.join(".godot"))?;
    let user = "res://custom.gdextension\r\n";
    fs::write(&list, user)?;
    prepare_host(&root)?;
    prepare_host(&root)?;
    assert_eq!(
        fs::read_to_string(&list)?,
        format!("{user}res://{EXTENSION}\n")
    );
    fs::write(root.join(DLL), "unrecognized")?;
    assert!(prepare_host(&root).is_err());
    let startup = Startup::from_project(&root, THEME, StartupMode::Score)?;
    assert!(install_checked(&root, startup, true).is_err());
    fs::write(root.join(DLL), LIBRARY)?;
    task_actions::rollback(&mut store, &files, task["id"].as_str().unwrap(), vec![])?;
    prepare_host(&root)?;
    assert_eq!(fs::read_to_string(list)?, user);
    assert_eq!(files.capture(&root)?, before);
    Ok(())
}

#[test]
fn fixed_startup_is_not_a_score_or_a_glob() -> Result<()> {
    let path = "music/夜 航.btake";
    let hash = "f".repeat(64);
    let scene = format!("{SCENE_HEADER}\"res://{path}\"\ntake_sha256 = \"{hash}\"\n");
    let startup = Startup::parse(scene.as_bytes())?;
    assert_eq!(startup.path, path);
    assert_eq!(startup.take_sha256.as_deref(), Some(hash.as_str()));
    assert!(StartupMode::Score.check(path).is_err());
    for bad in [
        "x.bmus",
        "a,b.btake",
        "?.btake",
        "*.btake",
        "a[1].btake",
        " s.btake",
        "../s.btake",
        "a//s.btake",
        "a\nb.btake",
    ] {
        assert!(
            Startup::parse(scene.replace(path, bad).as_bytes()).is_err(),
            "{bad}"
        );
    }
    for bad in [
        scene.replace(&hash, "bad"),
        format!("{scene}take_sha256 = \"{hash}\"\n"),
        format!("{SCENE_HEADER}\"res://{path}\"\n"),
        scene.replace("res://", r"res:\/\/"),
    ] {
        assert!(Startup::parse(bad.as_bytes()).is_err());
    }
    Ok(())
}

#[test]
fn take_switch_and_rollback_only_select_the_confirmed_revision() -> Result<()> {
    const A: &str = "first.btake";
    const B: &str = "second.btake";
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("project");
    project(&root)?;
    let data = temp.path().join("data");
    let mut store = Store::open(&data)?;
    let files = Files::new(data);
    store.put("project", "p", &json!({"path":root}))?;
    let mut session = beaver_music::Session::live(SCORE)?;
    for path in [A, B] {
        session.render(&mut [[0.0; 2]; 127], |_| {});
        fs::write(root.join(path), session.snapshot()?)?;
    }
    let initial = files.capture(&root)?;
    let apply = |s: &mut Store, path: &str| {
        attach_startup(
            s,
            &files,
            "p",
            path,
            &initial[path],
            StartupMode::Take,
            false,
        )
    };
    assert!(install(&root, A).is_err());
    assert!(apply(&mut store, THEME).is_err());
    assert_eq!(initial, files.capture(&root)?);
    let first = apply(&mut store, A);
    if LIBRARY.is_empty() {
        assert!(first.unwrap_err().to_string().contains("未内嵌"));
        return Ok(());
    }
    let first = first?;
    let second = apply(&mut store, B)?;
    assert_eq!(second["changes"].as_array().unwrap().len(), 1);
    let current = || Startup::parse(&fs::read(root.join(SCENE))?);
    assert_eq!(current()?.path, B);
    assert_eq!(current()?.take_sha256.as_ref(), Some(&initial[B]));
    let prepare = || -> Result<String> {
        let snapshot = files.capture(&root)?;
        let work = tempfile::tempdir()?;
        files.restore_copy(&snapshot, work.path())?;
        Delivery::freeze(&snapshot).prepare(work.path(), "[preset.0]")?;
        Ok(fs::read_to_string(work.path().join("export_presets.cfg"))?)
    };
    let cfg = |name| PRESETS.replace("include_filter=\"\"", &format!("include_filter=\"{name}\""));
    assert_eq!(prepare()?, cfg(B));
    fs::copy(root.join(A), root.join(B))?;
    assert!(prepare().unwrap_err().to_string().contains("重新确认"));
    assert!(apply(&mut store, B).is_err());
    fs::write(root.join(B), session.snapshot()?)?;
    let live = attach(&mut store, &files, "p", THEME, &initial[THEME])?;
    assert_eq!(prepare()?, cfg("*.bmus"));
    for (task, expected) in [(live, cfg(B)), (second, cfg(A)), (first, PRESETS.into())] {
        task_actions::rollback(&mut store, &files, task["id"].as_str().unwrap(), vec![])?;
        assert_eq!(prepare()?, expected);
        assert_eq!(
            fs::read_to_string(root.join("export_presets.cfg"))?,
            PRESETS
        );
    }
    assert_eq!(initial, files.capture(&root)?);
    Ok(())
}
