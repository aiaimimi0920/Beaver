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

mod scope;

pub use super::code_report::parse_report;
pub use scope::directories;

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
    // Load the restored candidate's selection before the engine runs any
    // editor/import scripts that could change files in the sandbox.
    let config: Value = if run.snapshot.contains_key("beaver.validation.json") {
        let manifest = sandbox.project.join("beaver.validation.json");
        serde_json::from_slice(&fs::read(manifest)?).context("Invalid validation manifest")?
    } else {
        Value::Null
    };
    let dirs = scope::frozen(&config, &run.snapshot)?;
    sandbox.install_gut()?;
    run.phase = "importing".into();
    progress(run);
    run.log = sandbox.import(engine, cancelled)?;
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
    let report = run.code.as_ref().context("GUT results are unavailable")?;
    scope::verify(
        &report.directories,
        &report.cases,
        &run.snapshot,
        scope::explicit(&config),
    )?;
    run.verdict = "autoPassed".into();
    Ok(())
}

pub fn green(run: &Run) -> bool {
    run.code.as_ref().is_some_and(|report| {
        green_report(run, report)
            && scope::verify(&report.directories, &report.cases, &run.snapshot, false).is_ok()
    })
}

fn green_report(run: &Run, report: &CodeReport) -> bool {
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
        && report
            .cases
            .iter()
            .all(|case| case.status == "pass" && case.assertions > 0 && !case.name.is_empty())
}

pub fn validate(files: &Files, run: &Run) -> Result<()> {
    let report = run
        .code
        .as_ref()
        .context("Required GUT cases have not all passed")?;
    ensure!(
        green_report(run, report),
        "Required GUT cases have not all passed"
    );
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
        Some(hash) => {
            let bytes = fs::read(files.blob(hash)?)?;
            ensure!(
                format!("{:x}", Sha256::digest(&bytes)) == *hash,
                "Frozen validation manifest changed"
            );
            serde_json::from_slice(&bytes)?
        }
        None => Value::Null,
    };
    let expected = scope::frozen(&config, &run.snapshot)?;
    ensure!(
        expected == report.directories,
        "Required GUT scope differs from the candidate"
    );
    scope::verify(
        &expected,
        &report.cases,
        &run.snapshot,
        scope::explicit(&config),
    )
}
