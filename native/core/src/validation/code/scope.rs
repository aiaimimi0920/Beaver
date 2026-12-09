use crate::files::Snapshot;
use anyhow::{bail, ensure, Context, Result};
use serde_json::Value;

use super::super::{flow::relative, model::CodeCase};

pub(super) fn explicit(config: &Value) -> bool {
    !config["code"]["directories"].is_null()
}

pub fn directories(config: &Value, exists: impl Fn(&str) -> bool) -> Result<Vec<String>> {
    let explicit = explicit(config);
    let values: Vec<String> = if explicit {
        serde_json::from_value(config["code"]["directories"].clone())
            .context("Invalid required GUT directories")?
    } else {
        vec!["tests".into(), "test".into()]
    };
    ensure!(
        !values.is_empty() && values.len() <= 100,
        "No required GUT suites configured"
    );
    let mut dirs = vec![];
    for value in values {
        let directory = relative(&value)?.to_owned();
        // GUT's command-line parser splits -gdir values on '=' and then ','.
        ensure!(
            !directory.contains([',', '=']) && !directory.chars().any(char::is_control),
            "GUT 测试目录不能含逗号、等号或控制字符：{directory}"
        );
        ensure!(
            !dirs.contains(&directory),
            "Duplicate GUT directory: {directory}"
        );
        if exists(&directory) {
            dirs.push(directory);
        } else if explicit {
            bail!("Required GUT directory is missing: {directory}");
        }
    }
    ensure!(
        !dirs.is_empty(),
        "尚未建立代码验收：请在 tests/ 添加有意义的 GUT test_*.gd 用例"
    );
    Ok(dirs)
}

pub(super) fn frozen(config: &Value, snapshot: &Snapshot) -> Result<Vec<String>> {
    directories(config, |directory| {
        let prefix = format!("{directory}/");
        snapshot
            .range(prefix.clone()..)
            .next()
            .is_some_and(|(path, _)| path.starts_with(&prefix))
    })
}

fn source_in<'a>(classname: &'a str, snapshot: &Snapshot) -> Option<&'a str> {
    if relative(classname).ok()? != classname || classname.chars().any(char::is_control) {
        return None;
    }
    if classname.ends_with(".gd") && snapshot.contains_key(classname) {
        return Some(classname);
    }
    // Pinned GUT writes script.gd.InnerClass for an inner test class, stripping
    // res://. Only that exact source script in the frozen candidate may count.
    let (stem, inner) = classname.rsplit_once(".gd.")?;
    if inner.is_empty() || inner.contains(['/', '.']) {
        return None;
    }
    let script = &classname[..stem.len() + ".gd".len()];
    snapshot.contains_key(script).then_some(script)
}

pub(super) fn verify(
    directories: &[String],
    cases: &[CodeCase],
    snapshot: &Snapshot,
    require_each: bool,
) -> Result<()> {
    ensure!(!cases.is_empty(), "GUT 没有执行任何用例");
    let mut covered = vec![false; directories.len()];
    for (index, case) in cases.iter().enumerate() {
        ensure!(!case.name.is_empty(), "GUT 第 {} 条用例缺少名称", index + 1);
        let source = source_in(&case.file, snapshot).with_context(|| {
            format!(
                "GUT 第 {} 条用例在冻结的候选项目中找不到对应测试脚本",
                index + 1
            )
        })?;
        let mut in_scope = false;
        for (dir, seen) in directories.iter().zip(&mut covered) {
            if source
                .strip_prefix(dir)
                .is_some_and(|suffix| suffix.starts_with('/'))
            {
                in_scope = true;
                *seen = true;
            }
        }
        ensure!(in_scope, "GUT 测试脚本不在本次登记的范围：{source}");
    }
    if require_each {
        let missing: Vec<_> = directories
            .iter()
            .zip(covered)
            .filter_map(|(dir, seen)| (!seen).then_some(dir.as_str()))
            .collect();
        ensure!(
            missing.is_empty(),
            "GUT 未在必测目录执行用例：{}",
            missing.join("、")
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn snapshot(paths: &[&str]) -> Snapshot {
        paths
            .iter()
            .map(|p| ((*p).into(), "fixture".into()))
            .collect()
    }

    fn row(file: &str) -> CodeCase {
        CodeCase {
            file: file.into(),
            name: "test_behavior".into(),
            status: "pass".into(),
            assertions: 1,
            ..Default::default()
        }
    }

    #[test]
    fn explicit_scopes_require_rows_from_all_directories_but_discovery_does_not() {
        let snapshot = snapshot(&[
            "tests/test_main.gd",
            "test/helpers.gd",
            "integrations/test_io.gd",
        ]);
        let selected = ["tests".into(), "integrations".into()];
        let main = row("tests/test_main.gd");
        let error = verify(&selected, &[main.clone()], &snapshot, true).unwrap_err();
        assert_eq!(error.to_string(), "GUT 未在必测目录执行用例：integrations");
        assert!(verify(
            &selected,
            &[main.clone(), row("integrations/test_io.gd")],
            &snapshot,
            true,
        )
        .is_ok());
        let discovered = frozen(&Value::Null, &snapshot).unwrap();
        assert_eq!(discovered, ["tests", "test"]);
        assert!(verify(&discovered, &[main], &snapshot, false).is_ok());
    }

    #[test]
    fn reported_inner_class_maps_to_the_exact_frozen_source_and_boundary() {
        let snapshot = snapshot(&[
            "tests/unit/test_main.gd",
            "tests/unit-extra/test_io.gd",
            "tests/unit/fixture.gd.txt",
        ]);
        let dirs = ["tests".into(), "tests/unit".into()];
        assert!(verify(
            &dirs,
            &[row("tests/unit/test_main.gd.TestOuter")],
            &snapshot,
            true,
        )
        .is_ok());
        for file in [
            "tests/unit/missing.gd.TestOuter",
            "tests/unit/test_main.gd..",
            "tests/unit/fixture.gd.txt",
            "tests/../test_main.gd",
            "res://tests/unit/test_main.gd",
        ] {
            assert!(
                verify(&dirs, &[row(file)], &snapshot, true).is_err(),
                "{file}"
            );
        }
        let error = verify(
            &["tests/unit".into()],
            &[row("tests/unit-extra/test_io.gd")],
            &snapshot,
            true,
        )
        .unwrap_err();
        assert!(error.to_string().contains("不在本次登记的范围"));
    }

    #[test]
    fn freezing_rejects_directory_names_the_pinned_gut_cli_would_split() {
        for directory in ["tests,other", "tests=other"] {
            let config = json!({"code":{"directories":[directory]}});
            let candidate = format!("{directory}/test_game.gd");
            let error = frozen(&config, &snapshot(&[&candidate])).unwrap_err();
            assert!(error.to_string().contains(directory));
        }
    }
}
