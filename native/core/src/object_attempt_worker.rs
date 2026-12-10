use crate::{
    executor::Control,
    files::Files,
    object_attempt::{self, Attempt, Lease, State},
    object_attempt_launch::{Factory, Launch},
    object_attempt_rpc,
    object_run_preparation::PreparationClaim,
    project_runtime::ProjectRuntime,
    rpc::Rpc,
};
use std::path::Path;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};
use tokio::sync::mpsc;

pub(crate) async fn execute(
    runtime: ProjectRuntime,
    claim: PreparationClaim,
    factory: Factory,
    cancelled: Arc<AtomicBool>,
    controls: mpsc::Receiver<Control>,
    changed: Arc<dyn Fn() + Send + Sync>,
) -> Result<(), String> {
    let prepare_runtime = runtime.clone();
    let lease = tokio::task::spawn_blocking(move || object_attempt::start(&prepare_runtime, claim))
        .await
        .map_err(|_| "OBJECT_ATTEMPT_PREPARATION_WORKER_FAILED")?
        .map_err(|error| error.to_string())?;
    changed();
    let Some(lease) = lease else {
        return Ok(());
    };
    execute_lease(runtime, lease, factory, cancelled, controls).await
}

async fn inspect_lease<T: Send + 'static>(
    lease: Lease,
    failure: &'static str,
    inspect: impl FnOnce(&Attempt) -> T + Send + 'static,
) -> Result<(Lease, T), String> {
    // The worker only reads the attempt; return the same writer to its caller
    // rather than deep-copying its frozen file maps for a short inspection.
    tokio::task::spawn_blocking(move || {
        let result = inspect(lease.record());
        (lease, result)
    })
    .await
    .map_err(|_| failure.into())
}

pub(crate) async fn execute_lease(
    runtime: ProjectRuntime,
    lease: Lease,
    factory: Factory,
    cancelled: Arc<AtomicBool>,
    mut controls: mpsc::Receiver<Control>,
) -> Result<(), String> {
    let launch_runtime = runtime.clone();
    let stop = cancelled.clone();
    let (lease, launch) = inspect_lease(
        lease,
        "OBJECT_ATTEMPT_LAUNCH_WORKER_FAILED",
        move |record| {
            if stop.load(Ordering::SeqCst) {
                return Ok(None);
            }
            factory(record, &launch_runtime).map(Some)
        },
    )
    .await?;
    let (lease, (state, error)) = match launch {
        Ok(Some(launch)) if !cancelled.load(Ordering::SeqCst) => {
            run_with_preflight(
                &runtime,
                lease,
                launch,
                &cancelled,
                &mut controls,
                workspace_input_matches,
            )
            .await?
        }
        Ok(_) => (
            lease,
            (
                State::Interrupted,
                Some("OBJECT_ATTEMPT_INTERRUPTED".into()),
            ),
        ),
        Err(_) => (
            lease,
            (State::Failed, Some("OBJECT_ATTEMPT_LAUNCH_FAILED".into())),
        ),
    };
    // The RPC path returns only after close succeeds; a failed close deliberately
    // keeps the attempt running and stops the scheduler without a checkpoint.
    tokio::task::spawn_blocking(move || {
        object_attempt::finish(&runtime, lease, state, error, &cancelled)
    })
    .await
    .map_err(|_| "OBJECT_ATTEMPT_CHECKPOINT_WORKER_FAILED")?
    .map_err(|error| error.to_string())
}

pub(crate) fn workspace_input_matches(files: &Files, record: &Attempt) -> anyhow::Result<bool> {
    let path = files.resolve_workspace(
        &record.preparation.run.id,
        Path::new(&record.preparation.workspace),
    )?;
    Ok(files.capture(&path)? == record.input)
}

pub(crate) async fn run_with_preflight(
    runtime: &ProjectRuntime,
    lease: Lease,
    launch: Launch,
    cancelled: &AtomicBool,
    controls: &mut mpsc::Receiver<Control>,
    verify_input: impl FnOnce(&Files, &Attempt) -> anyhow::Result<bool> + Send + 'static,
) -> Result<(Lease, (State, Option<String>)), String> {
    object_attempt::validate(runtime, &lease).map_err(|error| error.to_string())?;
    let files = runtime.files();
    let (mut lease, matches_input) =
        inspect_lease(lease, "OBJECT_ATTEMPT_INPUT_WORKER_FAILED", move |record| {
            verify_input(&files, record)
        })
        .await?;
    let matches_input = matches_input.map_err(|error| error.to_string())?;
    let outcome = run_verified_input(
        runtime,
        &mut lease,
        launch,
        cancelled,
        controls,
        matches_input,
    )
    .await?;
    Ok((lease, outcome))
}

async fn run_verified_input(
    runtime: &ProjectRuntime,
    lease: &mut Lease,
    launch: Launch,
    cancelled: &AtomicBool,
    controls: &mut mpsc::Receiver<Control>,
    matches_input: bool,
) -> Result<(State, Option<String>), String> {
    if !matches_input {
        return Ok((State::Failed, Some("OBJECT_ATTEMPT_INPUT_CHANGED".into())));
    }
    // A retry may faithfully match its frozen input while still inheriting a
    // foreign edit that this writer is not allowed to repair.
    let inherited_conflict = if cancelled.load(Ordering::SeqCst) {
        None
    } else {
        crate::object_attempt_callback::inherited_reference_conflict(lease.record())
    };
    // A stop accepted during preflight needs no process tree, only finalization.
    if cancelled.load(Ordering::SeqCst) {
        return Ok((
            State::Interrupted,
            Some("OBJECT_ATTEMPT_INTERRUPTED".into()),
        ));
    }
    if let Some(error) = inherited_conflict {
        return Ok((State::Failed, Some(error)));
    }
    let Launch {
        command,
        cwd,
        model,
        secrets,
        timeout,
        godot,
    } = launch;
    // A failed spawn/attach has no confirmed tree shutdown. Preserve ownership
    // without freezing output, even when the failure likely preceded execution.
    let (rpc, mut events) = Rpc::spawn_owned(command).map_err(|error| redact(&error, &secrets))?;
    let result = {
        let conversation =
            object_attempt_rpc::conversation(runtime, lease, &rpc, &mut events, &cwd, &model);
        tokio::pin!(conversation);
        let deadline = tokio::time::sleep(timeout);
        tokio::pin!(deadline);
        let root_exit = rpc.wait_for_exit();
        tokio::pin!(root_exit);
        loop {
            tokio::select! {
                biased;
                control = controls.recv() => match control {
                    None | Some(Control::Interrupt) => break (State::Interrupted, Some("OBJECT_ATTEMPT_INTERRUPTED".into())),
                    Some(Control::Steer { reply, .. }) => { let _ = reply.send(Err("OBJECT_ATTEMPT_DEFINITION_FROZEN".into())); }
                },
                _ = &mut deadline => break (State::Failed, Some("OBJECT_ATTEMPT_TIMEOUT".into())),
                result = &mut conversation => break match result {
                    Ok(()) => (State::AwaitingGate, None),
                    Err(error) => (State::Failed, Some(redact(&error, &secrets))),
                },
                result = &mut root_exit => break (State::Failed, Some(match result {
                    Ok(()) => "OBJECT_ATTEMPT_PROCESS_EXITED".into(),
                    Err(error) => redact(&error, &secrets),
                })),
            }
        }
    };
    rpc.close()
        .await
        .map_err(|error| redact(&error, &secrets))?;
    if cancelled.load(Ordering::SeqCst) {
        Ok((
            State::Interrupted,
            Some("OBJECT_ATTEMPT_INTERRUPTED".into()),
        ))
    } else if result.0 == State::AwaitingGate {
        if let Some(import) = godot {
            object_attempt::validate(runtime, lease).map_err(|error| error.to_string())?;
            let home = runtime
                .files()
                .codex_home(&lease.record().id)
                .map_err(|error| error.to_string())?;
            crate::object_attempt_godot::run(import, &cwd, &home, cancelled, controls).await
        } else {
            Ok(result)
        }
    } else {
        Ok(result)
    }
}

fn redact(message: &str, secrets: &[String]) -> String {
    secrets
        .iter()
        .filter(|secret| !secret.is_empty())
        .fold(message.into(), |text, secret| {
            text.replace(secret, "[REDACTED_SECRET]")
        })
}
