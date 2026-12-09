use super::{Control, Execution, Outcome};
use crate::{call_log, execution_health::IdleLimits, files::Files, store::Store};
use anyhow::{ensure, Context, Result};
use fs2::FileExt;
use serde_json::{json, Value};
use std::{
    fs,
    io::{self, BufRead, Write},
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};
use tokio::{process::Command, sync::mpsc, time::timeout};

const FIXTURE: &str = "BEAVER_RECOVERED_WATCHDOG_FIXTURE";
const WORKSPACE: &str = "BEAVER_RECOVERED_WATCHDOG_WORKSPACE";
const PAUSE: Duration = Duration::from_millis(1200);
const WAIT: Duration = Duration::from_secs(12);
const THREAD: &str = "watchdog-thread";
const OLD: &str = "prior-turn";
const NEW: &str = "recovered-turn";

fn send(message: Value) -> Result<()> {
    let mut out = io::stdout().lock();
    writeln!(out, "{message}")?;
    out.flush()?;
    Ok(())
}

fn when_signalled(file: &'static str, message: Value) {
    std::thread::spawn(move || {
        let start = Instant::now();
        while start.elapsed() < WAIT {
            if Path::new(file).is_file() {
                let _ = send(message);
                return;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    });
}

fn terminal(turn: &str, status: &str, error: Option<&str>) -> Value {
    let error = error.map(|message| json!({"message": message}));
    json!({"method":"turn/completed","params":{
        "threadId":THREAD,"turnId":turn,"turn":{"id":turn,"status":status,"error":error}
    }})
}

#[test]
fn recovered_watchdog_pipe_fixture() -> Result<()> {
    let Some(mode) = std::env::var_os(FIXTURE) else {
        return Ok(());
    };
    let workspace = std::env::var_os(WORKSPACE).context("test workspace required")?;
    ensure!(
        fs::canonicalize(PathBuf::from(workspace))? == fs::canonicalize(std::env::current_dir()?)?,
        "must run in its synthetic workspace"
    );
    let process_lease = fs::File::create("fixture-process-lease")?;
    process_lease.lock_exclusive()?;
    let mut starts = 0;
    for line in io::stdin().lock().lines() {
        let request: Value = serde_json::from_str(&line?)?;
        let id = &request["id"];
        match request["method"].as_str() {
            Some("initialize") => send(json!({"id":id,"result":{}}))?,
            Some("initialized") => {}
            Some("thread/start" | "thread/resume") => {
                send(json!({"id":id,"result":{"thread":{"id":THREAD}}}))?;
            }
            Some("turn/start") => {
                starts += 1;
                writeln!(
                    fs::OpenOptions::new()
                        .create(true)
                        .append(true)
                        .open("starts.txt")?,
                    "{starts}"
                )?;
                match starts {
                    1 => {
                        send(json!({"id":id,"result":{"turn":{"id":OLD}}}))?;
                        send(json!({"method":"item/started","params":{
                            "threadId":THREAD,"turnId":OLD,
                            "item":{"id":"fixture-reported-tool","type":"commandExecution","status":"inProgress"}
                        }}))?;
                        when_signalled(
                            "fail-old",
                            terminal(OLD, "failed", Some("stream disconnected during fixture")),
                        );
                    }
                    2 => {
                        if mode != "hold-retry-ack" {
                            send(json!({"id":id,"result":{"turn":{"id":NEW}}}))?;
                        }
                        if mode == "complete" {
                            when_signalled("finish-new", terminal(NEW, "completed", None));
                        }
                    }
                    _ => anyhow::bail!("unexpected additional retry"),
                }
            }
            Some("turn/interrupt") => {
                fs::write(
                    "interrupted.txt",
                    request["params"]["turnId"]
                        .as_str()
                        .context("turn required")?,
                )?;
                send(json!({"id":id,"result":{}}))?;
                return Ok(());
            }
            method => anyhow::bail!("unexpected synthetic RPC method: {method:?}"),
        }
    }
    Ok(())
}

async fn wait_for(mut check: impl FnMut() -> Result<bool>) -> Result<()> {
    timeout(WAIT, async {
        while !check()? {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        Ok(())
    })
    .await?
}

fn prepare_case(temp: &Path, mode: &str) -> Result<(Execution, Command, PathBuf, PathBuf)> {
    let project = temp.join("project");
    fs::create_dir(&project)?;
    fs::write(project.join("project.godot"), "[application]\n")?;
    let data = temp.join("data");
    let store = Arc::new(Mutex::new(Store::open(&data)?));
    let files = Arc::new(Files::new(data));
    let baseline = files.capture(&project)?;
    let workspace = temp.join("workspace");
    files.restore_copy(&baseline, &workspace)?;
    let workspace = fs::canonicalize(workspace)?;
    store
        .lock()
        .unwrap()
        .put("project", "p", &json!({"id":"p","path":project}))?;
    store.lock().unwrap().put(
        "task", "t",
        &json!({"id":"t","projectId":"p","status":"running","workspace":workspace,"baseline":baseline}),
    )?;
    let execution = Execution {
        store: store.clone(),
        files,
        task_id: "t".into(),
        model: "offline fixture".into(),
        prompt: "synthetic transient recovery".into(),
        ask_user_tool: json!({"name":"beaver_ask_user"}),
        max_minutes: 0,
        secrets: Vec::new(),
    };
    let mut command = Command::new(std::env::current_exe()?);
    command
        .args([
            "--exact",
            "executor::recovery_health_tests::recovered_watchdog_pipe_fixture",
            "--nocapture",
        ])
        .env_clear()
        .env(FIXTURE, mode)
        .env(WORKSPACE, &workspace)
        .current_dir(&workspace);
    Ok((execution, command, project, workspace))
}

async fn run_case(mode: &str) -> Result<(Outcome, Option<String>)> {
    let temp = tempfile::tempdir()?;
    let (execution, command, project, workspace) = prepare_case(temp.path(), mode)?;
    let store = execution.store.clone();
    let (sender, controls) = mpsc::channel(4);
    let task = tokio::spawn(execution.run_with_limits(
        command,
        controls,
        IdleLimits {
            warning_after: Duration::from_millis(300),
            pause_after: PAUSE,
        },
    ));

    // Wait until the real executor observed the old tool, then age its
    // progress past the watchdog limit while that tool still belongs to it.
    wait_for(|| {
        let log = call_log::query(
            &store.lock().unwrap(),
            &json!({"taskId":"t","method":"commandExecution"}),
        )?;
        Ok(log["records"]
            .as_array()
            .is_some_and(|items| !items.is_empty()))
    })
    .await?;
    tokio::time::sleep(PAUSE).await;
    fs::write(
        workspace.join("fail-old"),
        "trigger a confirmed transient failure",
    )?;
    wait_for(|| {
        let state = store.lock().unwrap().get::<Value>("task", "t")?;
        Ok(state.is_some_and(|task| task["turnId"] == NEW && task["automaticRetries"] == 1))
    })
    .await?;

    if mode == "complete" {
        // A fresh warning/result barrier proves at least one heartbeat ran
        // before completion, without relying on an exact OS scheduling delay.
        wait_for(|| {
            Ok(store
                .lock()
                .unwrap()
                .events("t")?
                .iter()
                .any(|event| event.kind == "watchdog" && event.text.starts_with("AI 已连续")))
        })
        .await?;
        fs::write(workspace.join("finish-new"), "allow synthetic completion")?;
    } else if mode == "cancel" {
        sender.send(Control::Interrupt).await?;
    }

    let outcome = timeout(WAIT, task).await??;
    let starts = fs::read_to_string(workspace.join("starts.txt"))?;
    assert_eq!(starts.lines().collect::<Vec<_>>(), ["1", "2"]);
    let interrupted = fs::read_to_string(workspace.join("interrupted.txt")).ok();
    assert!(!project.join("starts.txt").exists());
    Ok((outcome, interrupted))
}

#[tokio::test]
async fn recovery_ack_starts_new_idle_budget_but_does_not_extend_silent_or_cancelled_work(
) -> Result<()> {
    assert_eq!(run_case("complete").await?, (Outcome::Completed, None));
    let (silent, interrupted) = run_case("silent").await?;
    assert!(matches!(silent, Outcome::Failed(ref error) if error.contains("AI 等待超时")));
    assert_eq!(interrupted.as_deref(), Some(NEW));
    assert_eq!(
        run_case("cancel").await?,
        (Outcome::Interrupted, Some(NEW.into()))
    );
    Ok(())
}

#[tokio::test]
async fn task_deadline_still_applies_while_the_automatic_retry_ack_is_pending() -> Result<()> {
    for (mode, manual, acknowledged, completed) in [
        ("hold-retry-ack", false, false, false),
        ("hold-retry-ack", true, false, false),
        ("silent", false, true, false),
        ("complete", false, true, true),
    ] {
        let temp = tempfile::tempdir()?;
        let (execution, command, project, workspace) = prepare_case(temp.path(), mode)?;
        let store = execution.store.clone();
        let (sender, mut controls) = mpsc::channel(4);
        let budget = if manual || completed {
            Duration::from_secs(4)
        } else {
            Duration::from_secs(2)
        };
        let worker = tokio::spawn(async move {
            execution
                .run_inner(
                    command,
                    &mut controls,
                    IdleLimits::default(),
                    None,
                    Some(budget),
                )
                .await
        });
        wait_for(|| {
            Ok(store.lock().unwrap().events("t")?.iter().any(|event| {
                event.kind == "execution" && event.text.contains("\"phase\":\"model\"")
            }))
        })
        .await?;
        fs::write(workspace.join("fail-old"), "trigger the one retry")?;
        wait_for(|| {
            Ok(fs::read_to_string(workspace.join("starts.txt"))
                .is_ok_and(|starts| starts.lines().count() == 2))
        })
        .await?;
        if manual {
            sender.send(Control::Interrupt).await?;
        }
        if completed {
            wait_for(|| {
                let state = store.lock().unwrap().get::<Value>("task", "t")?;
                Ok(state.is_some_and(|task| task["turnId"] == NEW))
            })
            .await?;
            fs::write(workspace.join("finish-new"), "complete valid retry")?;
        }
        assert_eq!(
            timeout(WAIT, worker).await??,
            if completed {
                Outcome::Completed
            } else {
                Outcome::Interrupted
            }
        );
        assert_eq!(
            fs::read_to_string(workspace.join("starts.txt"))?
                .lines()
                .count(),
            2
        );
        fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open(workspace.join("fixture-process-lease"))?
            .try_lock_exclusive()?;
        let interrupted = fs::read_to_string(workspace.join("interrupted.txt")).ok();
        assert_eq!(
            interrupted.as_deref(),
            (acknowledged && !completed).then_some(NEW)
        );
        let database = store.lock().unwrap();
        let task: Value = database.get("task", "t")?.unwrap();
        assert_eq!(task["turnId"], if acknowledged { NEW } else { OLD });
        assert_eq!(
            task["automaticRetries"],
            if acknowledged { json!(1) } else { Value::Null }
        );
        let limit_markers = database
            .events("t")?
            .into_iter()
            .filter(|event| event.kind == "system" && event.text == super::TASK_TIME_LIMIT)
            .count();
        assert_eq!(limit_markers, usize::from(!manual && !completed));
        assert!(!project.join("starts.txt").exists());
    }
    Ok(())
}

#[tokio::test]
async fn a_queued_interrupt_precedes_an_already_expired_retry_deadline() -> Result<()> {
    let (sender, mut controls) = mpsc::channel(1);
    sender.send(Control::Interrupt).await?;
    let future = async { panic!("a cancelled retry must not poll its request") };
    let result = super::retry_stage(future, &mut controls, Some(tokio::time::Instant::now()))
        .await
        .map_err(anyhow::Error::msg)?;
    assert!(matches!(result, super::RetryStage::Interrupted));
    Ok(())
}
