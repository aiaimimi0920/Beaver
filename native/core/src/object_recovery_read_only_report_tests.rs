use super::{recovery, request, workspace, Fixture};
use crate::{
    object_attempt::{self, State},
    object_run_recovery::{disposition, resume, ContentStatus, Report},
};
use anyhow::{Context, Result};
use std::{
    fs::{self, File, FileTimes},
    io::Write,
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
};

#[derive(Clone, Copy)]
enum FollowUp {
    NewReport,
    Resume,
    RemoveWorkspace,
}

fn frozen_with_baseline() -> Result<(Fixture, PathBuf, PathBuf)> {
    use super::super::run_fixture;
    let f = run_fixture::fixture()?;
    let version = run_fixture::capture(&f, "hero", "report-baseline", "old model bytes", vec![])?;
    run_fixture::accept(&f, "hero", &version)?;
    let lease = super::start(&f)?;
    let blob = f.runtime.files().blob(&lease.record().input["hero.tscn"])?;
    let root = workspace(&f, lease.record())?;
    fs::write(root.join("new.gd"), "extends Node\n")?;
    object_attempt::finish(
        &f.runtime,
        lease,
        State::Interrupted,
        None,
        &AtomicBool::new(false),
    )?;
    let attempt = super::attempts(&f, "head")?
        .pop()
        .context("frozen attempt missing")?;
    assert_eq!(
        attempt.input["hero.tscn"],
        attempt.output.unwrap()["hero.tscn"]
    );
    Ok((f, blob, root))
}

fn first_report(f: &Fixture) -> Result<Report> {
    let report = recovery::verify(&f.runtime, &request(f, "report-first")?, false)?
        .result
        .context("verification did not produce a report")?;
    assert!(report.can_dispose(), "{report:?}");
    Ok(report)
}

#[test]
fn read_only_report_matches_stable_resume_and_disposition_reports() -> Result<()> {
    let (f, _, _) = frozen_with_baseline()?;
    let expected = first_report(&f)?;
    let view = recovery::get(&f.runtime, "project-1", "head")?.unwrap();
    let (resumed, lease) = resume::execute(
        &f.runtime,
        &resume::Request {
            project_id: "project-1".into(),
            request_id: "resume-stable".into(),
            target: view.target,
            verification_request_id: "report-first".into(),
            rework: None,
            advance: None,
        },
        &AtomicBool::new(false),
    )?;
    let Some(resume::Outcome::Started { report, .. }) = resumed.result else {
        anyhow::bail!("stable inputs did not grant a lease")
    };
    assert!(lease.is_some());
    assert_eq!(report, expected);

    let (f, _, root) = frozen_with_baseline()?;
    let expected = first_report(&f)?;
    let view = recovery::get(&f.runtime, "project-1", "head")?.unwrap();
    let disposed = disposition::dispose(
        &f.runtime,
        &disposition::Request {
            project_id: "project-1".into(),
            request_id: "retain-stable".into(),
            target: view.target,
            verification_request_id: "report-first".into(),
            choice: disposition::Choice::CancelAndKeep,
        },
        false,
    )?;
    let Some(disposition::Outcome::CancelledAndRetained { report, .. }) = disposed.result else {
        anyhow::bail!("stable inputs were not retained")
    };
    assert_eq!(report, expected);
    assert!(root.is_dir());
    Ok(())
}

fn change_bytes_with_same_size_and_mtime(path: &Path) -> Result<()> {
    let before = fs::metadata(path)?;
    let mut file = File::options().write(true).open(path)?;
    file.write_all(b"!")?;
    file.set_times(FileTimes::new().set_modified(before.modified()?))?;
    drop(file);
    let after = fs::metadata(path)?;
    assert_eq!(before.len(), after.len());
    assert_eq!(before.modified()?, after.modified()?);
    Ok(())
}

#[test]
fn retained_baseline_is_hashed_again_for_reports_resume_and_workspace_removal() -> Result<()> {
    for follow_up in [
        FollowUp::NewReport,
        FollowUp::Resume,
        FollowUp::RemoveWorkspace,
    ] {
        let (f, blob, root) = frozen_with_baseline()?;
        first_report(&f)?;
        let view = recovery::get(&f.runtime, "project-1", "head")?.unwrap();
        change_bytes_with_same_size_and_mtime(&blob)?;

        let invalid = match follow_up {
            FollowUp::NewReport => {
                recovery::verify(&f.runtime, &request(&f, "report-second")?, false)?
                    .result
                    .context("second report missing")?
            }
            FollowUp::Resume => {
                let (operation, lease) = resume::execute(
                    &f.runtime,
                    &resume::Request {
                        project_id: "project-1".into(),
                        request_id: "resume-damage".into(),
                        target: view.target,
                        verification_request_id: "report-first".into(),
                        rework: None,
                        advance: None,
                    },
                    &AtomicBool::new(false),
                )?;
                assert!(lease.is_none());
                let Some(resume::Outcome::Blocked { report }) = operation.result else {
                    anyhow::bail!("damaged baseline did not block resume")
                };
                report
            }
            FollowUp::RemoveWorkspace => {
                let operation = disposition::dispose(
                    &f.runtime,
                    &disposition::Request {
                        project_id: "project-1".into(),
                        request_id: "remove-damage".into(),
                        target: view.target,
                        verification_request_id: "report-first".into(),
                        choice: disposition::Choice::CancelAndRemoveWorkspace,
                    },
                    false,
                )?;
                let Some(disposition::Outcome::Blocked { report }) = operation.result else {
                    anyhow::bail!("damaged baseline did not block workspace removal")
                };
                report
            }
        };
        assert_eq!(invalid.content_status, ContentStatus::Invalid);
        assert!(invalid
            .issues
            .iter()
            .any(|issue| issue.contains("IMPORT_CONTENT_HASH_MISMATCH")));
        assert!(root.is_dir());
        assert_eq!(fs::read(root.join("hero.tscn"))?, b"old model bytes");
    }
    Ok(())
}
