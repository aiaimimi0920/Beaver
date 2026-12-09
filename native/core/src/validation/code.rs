use super::{
    code_report::{read_report_file, verify_report, ReportEvidence},
    model::{CodeReport, Run},
    sandbox::{check_output, engine_path, Sandbox},
    GUT_VERSION,
};
use crate::{
    files::{safe_path, Files},
    process::Output,
};
use anyhow::{bail, ensure, Context, Result};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{fs, path::Path, sync::atomic::AtomicBool};

pub use super::code_report::parse_report;

pub fn directories(config: &Value, exists: impl Fn(&str) -> bool) -> Result<Vec<String>> {
    let explicit = !config["code"]["directories"].is_null();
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
        let directory = super::flow::relative(&value)?.to_owned();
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

pub(super) fn read_report(report: &Path, output: &Output) -> Result<ReportEvidence> {
    read_report_file(report).or_else(|report_error| {
        if let Err(engine_error) = check_output(output) {
            bail!("{engine_error}; {report_error}");
        }
        Err(report_error)
    })
}

pub fn execute(
    engine: &Path,
    sandbox: &Sandbox,
    run: &mut Run,
    cancelled: &AtomicBool,
    progress: &impl Fn(&Run),
) -> Result<()> {
    sandbox.install_gut()?;
    run.phase = "importing".into();
    progress(run);
    run.log = sandbox.import(engine, cancelled)?;
    let manifest = sandbox.project.join("beaver.validation.json");
    let config: Value = if manifest.exists() {
        serde_json::from_slice(&fs::read(manifest)?)?
    } else {
        Value::Null
    };
    let dirs = directories(&config, |s| sandbox.project.join(s).is_dir())?;
    let seconds = config["code"]["timeoutSeconds"]
        .as_u64()
        .unwrap_or(300)
        .clamp(10, 1800);
    let report = safe_path(&sandbox.output, "gut.xml")?;
    let directory = format!(
        "-gdir={}",
        dirs.iter()
            .map(|d| format!("res://{d}"))
            .collect::<Vec<_>>()
            .join(",")
    );
    let report_arg = format!("-gjunit_xml_file={}", engine_path(&report));
    run.phase = "testing".into();
    progress(run);
    let output = sandbox.execute(
        engine,
        &[
            "--headless",
            "--path",
            ".",
            "-s",
            "addons/gut/gut_cmdln.gd",
            "-gconfig=",
            "-gexit",
            "-gdisable_colors",
            "-ginclude_subdirs",
            &directory,
            &report_arg,
        ],
        seconds,
        cancelled,
    )?;
    fs::write(sandbox.output.join("gut.log"), &output.text)?;
    run.log.push_str(&output.text);
    // Recheck the local path after the test program has finished writing the report.
    let ReportEvidence {
        cases,
        reported_issues,
        sha256: report_sha256,
    } = read_report(&safe_path(&sandbox.output, "gut.xml")?, &output)?;
    let passed = cases
        .iter()
        .filter(|c| c.status == "pass" && c.assertions > 0)
        .count();
    let failed = cases
        .iter()
        .filter(|c| c.status == "fail" || (c.status == "pass" && c.assertions == 0))
        .count();
    let skipped = cases.len() - passed - failed;
    run.code = Some(CodeReport {
        gut_version: GUT_VERSION.into(),
        directories: dirs,
        cases,
        passed,
        failed,
        skipped,
        report_sha256,
        output_sha256: format!("{:x}", Sha256::digest(output.text.as_bytes())),
        exit_code: Some(output.code),
    });
    check_output(&output)?;
    if passed == 0 || failed > 0 || skipped > 0 {
        bail!("GUT: {passed} passed, {failed} failed, {skipped} skipped; all required tests must execute assertions and pass");
    }
    ensure!(
        !reported_issues,
        "GUT reported failed assertions, errors or pending results outside the testcase rows"
    );
    run.verdict = "autoPassed".into();
    Ok(())
}

pub fn green(run: &Run) -> bool {
    let Some(report) = &run.code else {
        return false;
    };
    run.kind == "code"
        && run.status == "completed"
        && run.verdict == "autoPassed"
        && run.error.is_none()
        && !run.engine_version.is_empty()
        && report.gut_version == GUT_VERSION
        && report.exit_code == Some(0)
        && report.passed > 0
        && report.passed == report.cases.len()
        && report.failed == 0
        && report.skipped == 0
        && !report.directories.is_empty()
        && report.cases.iter().all(|case| {
            case.status == "pass"
                && case.assertions > 0
                && !case.name.is_empty()
                && report
                    .directories
                    .iter()
                    .any(|dir| case.file.starts_with(&format!("{dir}/")))
        })
}

pub fn validate(files: &Files, run: &Run) -> Result<()> {
    ensure!(green(run), "Required GUT cases have not all passed");
    let report = run.code.as_ref().unwrap();
    let output = super::repository::run_dir(files, &run.id)?;
    ensure!(
        crate::files::file_hash(&safe_path(&output, "gut.log")?)?.as_ref()
            == Some(&report.output_sha256),
        "GUT artifact changed or is missing: gut.log"
    );
    verify_report(
        &safe_path(&output, "gut.xml")?,
        &report.report_sha256,
        &report.cases,
    )?;
    let config: Value = match run.snapshot.get("beaver.validation.json") {
        Some(hash) => serde_json::from_slice(&fs::read(files.blob(hash)?)?)?,
        None => Value::Null,
    };
    let expected = directories(&config, |dir| {
        run.snapshot
            .keys()
            .any(|path| path.starts_with(&format!("{dir}/")))
    })?;
    ensure!(
        expected == report.directories,
        "Required GUT scope differs from the candidate"
    );
    Ok(())
}
