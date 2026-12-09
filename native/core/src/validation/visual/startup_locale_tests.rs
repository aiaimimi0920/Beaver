use crate::validation::{flow::Config, repository, runner, test_support::Fixture, RUNNER_VERSION};
use anyhow::{Context, Result};
use serde_json::{json, Value};
use std::{fs, path::Path, sync::atomic::AtomicBool};

#[test]
#[ignore = "requires BEAVER_TEST_GODOT and a graphical Godot engine"]
fn real_visual_startup_locale_precedes_authored_autoloads() -> Result<()> {
    let engine = std::env::var("BEAVER_TEST_GODOT").context("Set BEAVER_TEST_GODOT")?;
    let config = concat!(
        "config_version=5\n[application]\nrun/main_scene=\"res://screen.tscn\"\n",
        "[autoload]\nLocaleCache=\"*res://locale_fixture.gd\"\n",
        "[display]\nwindow/size/viewport_width=320\nwindow/size/viewport_height=180\n",
        "window/size/initial_position_type=0\nwindow/size/initial_position=Vector2i(-32000,-32000)\n",
        "[internationalization]\nlocale/fallback=\"en\"\nlocale/test=\"en\"\n"
    );
    let mut default_digest = None;
    for (locale, kind) in [
        (None, "visual"),
        (Some("en"), "visual"),
        (Some("ja"), "visual"),
        (Some("ja_JP"), "visual"),
        (Some("ja"), "objectPreview"),
    ] {
        let mut fixture = Fixture::new()?;
        fs::write(fixture.project.join("project.godot"), config)?;
        fs::write(fixture.project.join("export_presets.cfg"), b"")?;
        fs::write(
            fixture.project.join("screen.tscn"),
            "[gd_scene format=3]\n[node name=\"Screen\" type=\"Node2D\"]\n",
        )?;
        fs::write(
            fixture.project.join("locale_fixture.gd"),
            include_str!("../../../../../resources/validation/tests/startup_locale_fixture.gd"),
        )?;
        let original = fixture.files.capture(&fixture.project)?;
        let mut flow = fixture.flow()?;
        let mut configured = json!({"width":320,"height":180});
        if let Some(locale) = locale {
            configured["locale"] = json!(locale);
        }
        flow.definition.config = serde_json::from_value::<Config>(configured)?;
        let expected_early = if kind == "visual" {
            super::super::flow::startup_locale(&flow.definition.config.locale).unwrap_or("en")
        } else {
            "en"
        };
        let expected_late = &flow.definition.config.locale;
        flow.definition.steps = serde_json::from_value(json!([
            {"id":"startup","kind":"waitFor","node":"/root/LocaleCache","property":"initialized_locale","equals":expected_early,"timeout":2},
            {"id":"enter","kind":"waitFor","node":"/root/LocaleCache","property":"entered_locale","equals":expected_early,"timeout":2},
            {"id":"ready","kind":"waitFor","node":"/root/LocaleCache","property":"ready_locale","equals":expected_late,"timeout":2},
            {"id":"frame","kind":"capture"}
        ]))?;
        let expected_runner = if kind == "visual" {
            super::super::flow::visual_runner_version(&flow.definition.config.locale)
        } else {
            RUNNER_VERSION
        };
        let japanese_early = expected_early.starts_with("ja");
        let japanese_late = expected_late.starts_with("ja");
        let mut run = fixture.run(Some(flow))?;
        run.kind = kind.into();
        // Production must derive the visual identity from its validated snapshot flow.
        if kind == "visual" {
            run.runner_version = "not-a-capture-receipt".into();
        }
        runner::execute(
            &fixture.files,
            Path::new(&engine),
            None,
            &mut run,
            &AtomicBool::new(false),
            |_| {},
        );
        assert_eq!(
            run.status, "completed",
            "{locale:?}, {kind}: {:?}\n{}",
            run.error, run.log
        );
        assert_eq!(run.runner_version, expected_runner);
        assert_eq!(run.completed_steps, 4);
        assert_eq!(run.evidence.len(), 1);
        let directory = repository::run_dir(&fixture.files, &run.id)?;
        let record: Value = serde_json::from_slice(&fs::read(directory.join("record.json"))?)?;
        assert_eq!(record["complete"], true);
        let pixels = image::open(directory.join(&run.evidence[0].file))?.to_rgba8();
        let expected = |jp| {
            if jp {
                [50, 205, 50, 255]
            } else {
                [205, 92, 92, 255]
            }
        };
        assert_eq!(pixels.get_pixel(80, 90).0, expected(japanese_early));
        assert_eq!(pixels.get_pixel(240, 90).0, expected(japanese_late));
        if !japanese_late {
            let digest = default_digest.get_or_insert_with(|| run.evidence[0].sha256.clone());
            assert_eq!(digest, &run.evidence[0].sha256);
        }
        assert_eq!(fixture.files.capture(&fixture.project)?, original);
    }
    println!("startup_locale_real_visual_fixture_ok: 5 captures with verified production identity");
    Ok(())
}
