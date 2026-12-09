use super::attempt_fixture::{attempts, fixture, interrupt_request, start, workspace};
use crate::{
    object_attempt::{self, State},
    object_attempt_control as control,
    object_attempt_launch::Launch,
    object_attempt_worker::{run_with_preflight, workspace_input_matches},
    object_catalog_test_fixture::Fixture,
    object_task_queue,
};
use anyhow::Result;
use std::{
    fs,
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc as blocking,
    },
    time::Duration,
};
use tokio::{
    process::Command,
    sync::{mpsc, oneshot},
    time::timeout,
};

fn absent_launch(f: &Fixture, cwd: PathBuf) -> Launch {
    let executable = f.temp.path().join("must-not-start-after-stop.exe");
    assert!(!executable.exists());
    Launch {
        command: Command::new(executable),
        cwd,
        model: "fixture-only".into(),
        secrets: vec![],
        timeout: Duration::from_secs(2),
        godot: None,
    }
}

#[tokio::test]
async fn interruption_during_workspace_preflight_settles_exact_receipt_without_starting_rpc(
) -> Result<()> {
    let fixture = fixture()?;
    let mut lease = start(&fixture)?;
    let input = lease.record().input.clone();
    let request = interrupt_request(&fixture, "head")?;
    let launch = absent_launch(&fixture, workspace(&fixture, lease.record())?);
    let (control_channel, mut controls) = mpsc::channel(1);
    let (captured, waiting) = oneshot::channel();
    let (resume, paused) = blocking::channel();
    let cancelled = AtomicBool::new(false);
    let stop = async {
        waiting.await?;
        assert!(control::request(&fixture.runtime, &request, true)?);
        assert!(control::result(&fixture.runtime, &request).is_err());
        cancelled.store(true, Ordering::SeqCst);
        resume.send(())?;
        Ok::<_, anyhow::Error>(())
    };
    let execution = run_with_preflight(
        &fixture.runtime,
        &mut lease,
        launch,
        &cancelled,
        &mut controls,
        move |files, record| {
            let verified = workspace_input_matches(files, record)?;
            assert!(verified);
            captured
                .send(())
                .expect("fixture receives input verification");
            paused.recv_timeout(Duration::from_secs(5))?;
            Ok(verified)
        },
    );
    let (attempt, stopped) = timeout(Duration::from_secs(8), async {
        tokio::join!(execution, stop)
    })
    .await?;
    stopped?;
    let (state, error) = attempt.map_err(anyhow::Error::msg)?;
    assert_eq!(state, State::Interrupted);
    assert_eq!(error.as_deref(), Some("OBJECT_ATTEMPT_INTERRUPTED"));
    // Follow the same authoritative finish as execute_lease; the stop intent
    // must not be confused with a failed or potentially live attempt.
    object_attempt::finish(&fixture.runtime, lease, state, error, &cancelled)?;
    let receipt = control::result(&fixture.runtime, &request)?;
    assert_eq!(receipt.result.state, State::Interrupted);
    assert!(receipt.result.output_captured);
    assert_eq!(receipt.result.target, request.target);
    assert!(receipt.result.task_revision > request.expected_task_revision);
    assert!(!control::request(&fixture.runtime, &request, false)?);
    assert_eq!(control::result(&fixture.runtime, &request)?, receipt);
    let runs = attempts(&fixture, "head")?;
    assert_eq!(runs.len(), 1);
    assert_eq!(runs[0].output.as_ref(), Some(&input));
    assert!(runs[0].thread_id.is_none() && runs[0].turn_id.is_none());
    let queue = object_task_queue::list(&fixture.runtime, "project-1")?;
    assert_eq!(
        queue
            .iter()
            .find(|row| row.task_id == "head")
            .unwrap()
            .state,
        "failed"
    );
    drop(control_channel);
    Ok(())
}

#[tokio::test]
async fn stopped_preflight_does_not_hide_workspace_drift_or_capture_error() -> Result<()> {
    for inject_capture_error in [false, true] {
        let fixture = fixture()?;
        let mut lease = start(&fixture)?;
        let cwd = workspace(&fixture, lease.record())?;
        if !inject_capture_error {
            fs::write(cwd.join("drift.txt"), "not in frozen input")?;
        }
        let cancelled = AtomicBool::new(true);
        let (control_channel, mut controls) = mpsc::channel(1);
        let observed = run_with_preflight(
            &fixture.runtime,
            &mut lease,
            absent_launch(&fixture, cwd),
            &cancelled,
            &mut controls,
            move |files, record| {
                if inject_capture_error {
                    anyhow::bail!("synthetic input capture failed");
                }
                workspace_input_matches(files, record)
            },
        )
        .await;
        if inject_capture_error {
            assert_eq!(observed.unwrap_err(), "synthetic input capture failed");
        } else {
            assert_eq!(
                observed.unwrap(),
                (State::Failed, Some("OBJECT_ATTEMPT_INPUT_CHANGED".into()))
            );
        }
        assert_eq!(attempts(&fixture, "head")?[0].state, State::Running);
        drop(control_channel);
    }
    Ok(())
}
