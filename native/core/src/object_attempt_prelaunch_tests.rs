use super::attempt_fixture::{attempts, fixture, interrupt_request, start, workspace};
use crate::{
    object_attempt::{self, State},
    object_attempt_control as control,
    object_attempt_launch::{Factory, Launch},
    object_attempt_worker::{execute_lease, run_with_preflight, workspace_input_matches},
    object_catalog_test_fixture::Fixture,
    object_task_queue,
};
use anyhow::Result;
use std::{
    fs,
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, AtomicUsize, Ordering},
        mpsc as blocking, Arc,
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
    let lease = start(&fixture)?;
    let input = lease.record().input.clone();
    let original_id = lease.record().id.as_ptr() as usize;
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
        lease,
        launch,
        &cancelled,
        &mut controls,
        move |files, record| {
            assert_eq!(record.id.as_ptr() as usize, original_id);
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
    let (lease, (state, error)) = attempt.map_err(anyhow::Error::msg)?;
    assert_eq!(lease.record().id.as_ptr() as usize, original_id);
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
    for case in ["drift", "capture-error", "capture-panic"] {
        let fixture = fixture()?;
        let lease = start(&fixture)?;
        let cwd = workspace(&fixture, lease.record())?;
        if case == "drift" {
            fs::write(cwd.join("drift.txt"), "not in frozen input")?;
        }
        let cancelled = AtomicBool::new(true);
        let (control_channel, mut controls) = mpsc::channel(1);
        let observed = run_with_preflight(
            &fixture.runtime,
            lease,
            absent_launch(&fixture, cwd),
            &cancelled,
            &mut controls,
            move |files, record| match case {
                "capture-error" => anyhow::bail!("synthetic input capture failed"),
                "capture-panic" => panic!("synthetic input capture panic"),
                _ => workspace_input_matches(files, record),
            },
        )
        .await;
        match case {
            "capture-error" => assert_eq!(
                observed.err().as_deref(),
                Some("synthetic input capture failed")
            ),
            "capture-panic" => assert_eq!(
                observed.err().as_deref(),
                Some("OBJECT_ATTEMPT_INPUT_WORKER_FAILED")
            ),
            _ => assert_eq!(
                observed.map_err(anyhow::Error::msg)?.1,
                (State::Failed, Some("OBJECT_ATTEMPT_INPUT_CHANGED".into()))
            ),
        }
        assert_eq!(attempts(&fixture, "head")?[0].state, State::Running);
        drop(control_channel);
    }
    Ok(())
}

#[tokio::test]
async fn launch_factory_reuses_owned_attempt_and_preserves_error_or_stop_checkpoint() -> Result<()>
{
    for (stopped, panics) in [(false, false), (false, true), (true, false)] {
        let fixture = fixture()?;
        let lease = start(&fixture)?;
        let expected = lease.record().clone();
        let original_id = lease.record().id.as_ptr() as usize;
        let observed = Arc::new(AtomicUsize::new(0));
        let seen = observed.clone();
        let factory: Factory = Arc::new(move |record, _| {
            seen.store(record.id.as_ptr() as usize, Ordering::SeqCst);
            if panics {
                panic!("synthetic factory panic");
            }
            Err("synthetic factory error".into())
        });
        let (input, controls) = mpsc::channel(1);
        let result = execute_lease(
            fixture.runtime.clone(),
            lease,
            factory,
            Arc::new(AtomicBool::new(stopped)),
            controls,
        )
        .await;
        assert_eq!(
            observed.load(Ordering::SeqCst),
            if stopped { 0 } else { original_id }
        );
        let mut history = attempts(&fixture, "head")?;
        assert_eq!(history.len(), 1);
        let record = history.pop().unwrap();
        if panics {
            assert_eq!(result.unwrap_err(), "OBJECT_ATTEMPT_LAUNCH_WORKER_FAILED");
            assert_eq!(record, expected);
        } else {
            result.map_err(anyhow::Error::msg)?;
            let (state, error) = if stopped {
                (State::Interrupted, "OBJECT_ATTEMPT_INTERRUPTED")
            } else {
                (State::Failed, "OBJECT_ATTEMPT_LAUNCH_FAILED")
            };
            assert_eq!(record.state, state);
            assert_eq!(record.error.as_deref(), Some(error));
            assert_eq!(record.id, expected.id);
            assert_eq!(record.input, expected.input);
            assert_eq!(record.output.as_ref(), Some(&expected.input));
            assert!(record.thread_id.is_none() && record.turn_id.is_none());
        }
        drop(input);
    }
    Ok(())
}
