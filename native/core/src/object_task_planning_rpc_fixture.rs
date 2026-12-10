use crate::{
    object_task_planning_fixture as fixture,
    object_task_planning_launch::{ContextText, Launch},
};
use anyhow::Result;
use fs2::FileExt;
use serde_json::{json, Value};
use std::{
    fs::{File, OpenOptions},
    io::{BufRead, Write},
    path::Path,
    time::Duration,
};
use tokio::process::Command;

pub(crate) fn notify() -> crate::object_task_planning_executor::Notify {
    std::sync::Arc::new(|_| {})
}

pub(crate) const PRE_BIND_PROBE: usize = 900;
pub(crate) const PRE_BIND_REJECTION: &str =
    "Planning round is not ready; no execution is authorized";

pub(crate) fn launch(root: &Path, mode: &str, context: Value) -> Result<Launch> {
    let scratch = tempfile::tempdir()?;
    let mut command = Command::new(std::env::current_exe()?);
    command
        .args([
            "--exact",
            "object_task_planning_rpc_fixture::fake_server",
            "--nocapture",
        ])
        .env("BEAVER_PLANNING_FAKE_ROOT", root)
        .env("BEAVER_PLANNING_FAKE_MODE", mode)
        .current_dir(scratch.path());
    Ok(Launch {
        command,
        cwd: scratch.path().into(),
        model: "test-model".into(),
        context: ContextText::from_json(context)?,
        ask_tool: json!({"name":"beaver_ask_user"}),
        proposal_tool: json!({"name":"beaver_propose_object_tasks"}),
        secrets: vec!["test-provider-secret".into()],
        timeout: Duration::from_secs(10),
        scratch: Some(scratch),
    })
}

fn call(id: usize, tool: &str, arguments: Value) -> Value {
    json!({"id":id,"method":"item/tool/call","params":{
        "threadId":"thread","turnId":"turn","tool":tool,"arguments":arguments}})
}

fn script(mode: &str) -> Vec<Value> {
    let proposal = serde_json::to_value(fixture::proposal()).unwrap();
    match mode {
        "title" => vec![call(
            100,
            "beaver_suggest_task_title",
            json!({"title":"Add buffered dash"}),
        )],
        "title-correction" => {
            let mut wrong = call(
                100,
                "beaver_suggest_task_title",
                json!({"title":"Wrong turn"}),
            );
            wrong["params"]["turnId"] = json!("other-turn");
            vec![
                wrong,
                call(101, "exec_command", json!({"cmd":"forbidden"})),
                call(
                    102,
                    "beaver_suggest_task_title",
                    json!({"title":"Title","prompt":"rewritten"}),
                ),
                call(
                    103,
                    "beaver_suggest_task_title",
                    json!({"title":"x".repeat(49)}),
                ),
                call(
                    104,
                    "beaver_suggest_task_title",
                    json!({"title":"Add buffered dash"}),
                ),
            ]
        }
        "questions" => vec![call(
            100,
            "beaver_ask_user",
            json!({"questions":[fixture::question("style", 90)]}),
        )],
        "repeat-question" => vec![
            call(
                100,
                "beaver_ask_user",
                json!({"questions":[fixture::question("style", 90)]}),
            ),
            call(101, "beaver_propose_object_tasks", proposal),
        ],
        "fix-fine-criterion" => {
            let mut initial = proposal;
            initial["tasks"][0]["baseline"] = json!({"basePolicy":"empty"});
            initial["tasks"].as_array_mut().unwrap().push(json!({
                "id":"refine-left-eye","granularity":"fine","objectId":"hero",
                "parentTaskId":"make-hero","stageId":"face-mesh","title":"Refine left eye",
                "prompt":"Refine the left eye geometry","acceptance":"\u{3000}\n\u{feff}\u{200b}"
            }));
            let mut corrected = initial.clone();
            corrected["tasks"][1]["acceptance"] =
                json!("An editable mesh with two complete left-eyelid loops");
            vec![
                call(100, "beaver_propose_object_tasks", initial),
                call(101, "beaver_propose_object_tasks", corrected),
            ]
        }
        "automatic" => vec![
            call(
                100,
                "beaver_ask_user",
                json!({"questions":[fixture::question("style", 10)]}),
            ),
            call(101, "beaver_propose_object_tasks", proposal),
        ],
        "stage-order-correction" => {
            let corrected = serde_json::to_value(fixture::stage_order_proposal()).unwrap();
            let mut backwards = corrected.clone();
            backwards["tasks"][1]["position"] = json!(30);
            let mut own_medium = corrected.clone();
            own_medium["tasks"][2]["dependsOn"] = json!(["make-hero"]);
            vec![
                call(100, "beaver_propose_object_tasks", backwards),
                call(101, "beaver_propose_object_tasks", own_medium),
                call(102, "beaver_propose_object_tasks", corrected),
            ]
        }
        "correction" => {
            let mut wrong = call(100, "beaver_propose_object_tasks", proposal.clone());
            wrong["params"]["turnId"] = json!("other-turn");
            let mut namespaced = call(101, "beaver_propose_object_tasks", proposal.clone());
            namespaced["params"]["namespace"] = json!("execution");
            vec![
                wrong,
                namespaced,
                call(102, "exec_command", json!({"cmd":"forbidden"})),
                call(103, "beaver_propose_object_tasks", json!({"tasks":[{}]})),
                call(104, "beaver_propose_object_tasks", proposal),
            ]
        }
        "empty" => vec![json!({"method":"turn/completed","params":{
            "threadId":"thread","turn":{"id":"turn","status":"completed"}}})],
        "error" => vec![
            json!({"method":"error","params":{"threadId":"thread","turnId":"turn",
            "willRetry":false,"error":{"message":"Provider rejected test-provider-secret"}}}),
        ],
        "hang"
        | "initialize-hang"
        | "root-with-live-helper"
        | "early-provider"
        | "early-completed"
        | "early-bad-ack"
        | "early-no-ack" => vec![],
        _ => vec![call(100, "beaver_propose_object_tasks", proposal)],
    }
}

fn early_notifications(out: &mut impl Write, mode: &str) -> Result<()> {
    for event in [
        json!({"method":"error","params":{"threadId":"wrong-thread","turnId":"turn","error":{"message":"wrong thread"}}}),
        json!({"method":"error","params":{"threadId":"thread","turnId":"old-turn","error":{"message":"wrong turn"}}}),
        json!({"method":"turn/completed","params":{"threadId":"thread","turn":{"id":1}}}),
        json!({"method":"error","params":{"threadId":"thread","turnId":"turn","willRetry":true,"error":{"message":"retry in progress"}}}),
    ] {
        writeln!(out, "{event}")?;
    }
    if matches!(mode, "early-provider" | "early-bad-ack" | "early-no-ack") {
        writeln!(
            out,
            "{}",
            json!({"method":"error","params":{"threadId":"thread","turnId":"turn",
                "willRetry":false,"error":{"message":"Provider rejected test-provider-secret"}}})
        )?;
    }
    if matches!(mode, "early-provider" | "early-completed") {
        writeln!(
            out,
            "{}",
            json!({"method":"turn/completed","params":{"threadId":"thread",
                "turn":{"id":"turn","status":"completed"}}})
        )?;
    }
    // Wait for the real executor to reject this request before sending the
    // start response. FIFO proves the earlier notifications reached handshake.
    writeln!(
        out,
        "{}",
        call(
            PRE_BIND_PROBE,
            "beaver_propose_object_tasks",
            serde_json::to_value(fixture::proposal())?,
        )
    )?;
    Ok(())
}

#[test]
fn fake_server() -> Result<()> {
    let Some(root) = std::env::var_os("BEAVER_PLANNING_FAKE_ROOT") else {
        return Ok(());
    };
    let root = Path::new(&root);
    let lease = File::create(root.join("lease"))?;
    lease.lock_exclusive()?;
    let mut transcript = Vec::new();
    publish_transcript(root, &transcript)?;
    let mode = std::env::var("BEAVER_PLANNING_FAKE_MODE")?;
    let mut messages = script(&mode).into_iter();
    let mut early_ack = None;
    let mut stdout = std::io::stdout().lock();
    for line in std::io::stdin().lock().lines() {
        let input: Value = serde_json::from_str(&line?)?;
        let mut frame = serde_json::to_vec(&input)?;
        frame.push(b'\n');
        transcript.extend_from_slice(&frame);
        publish_transcript(root, &transcript)?;
        let method = input["method"].as_str().unwrap_or("");
        if method == "turn/start" && mode.starts_with("early-") {
            early_notifications(&mut stdout, &mode)?;
            early_ack = Some(input["id"].clone());
            stdout.flush()?;
            continue;
        }
        if input["id"] == PRE_BIND_PROBE {
            let id = early_ack
                .take()
                .ok_or_else(|| anyhow::anyhow!("missing reserved fixture acknowledgement"))?;
            anyhow::ensure!(input["error"]["message"] == PRE_BIND_REJECTION);
            if mode == "early-no-ack" {
                continue;
            }
            if mode == "early-bad-ack" {
                writeln!(
                    stdout,
                    "{}",
                    json!({"id":id,"error":{"code":-32000,"message":"turn ack rejected"}})
                )?;
            } else {
                writeln!(
                    stdout,
                    "{}",
                    json!({"id":id,"result":{"turn":{"id":"turn"}}})
                )?;
                if let Some(message) = messages.next() {
                    writeln!(stdout, "{message}")?;
                }
            }
            stdout.flush()?;
            continue;
        }
        let result = match method {
            "initialize" if mode != "initialize-hang" => Some(json!({})),
            "thread/start" => Some(json!({"thread":{"id":"thread"}})),
            "turn/start" => Some(json!({"turn":{"id":"turn"}})),
            _ => None,
        };
        if let Some(result) = result {
            writeln!(stdout, "{}", json!({"id":input["id"],"result":result}))?;
        }
        if method == "turn/start"
            || (method.is_empty() && input["id"].as_u64().is_some_and(|id| id >= 100))
        {
            if let Some(message) = messages.next() {
                writeln!(stdout, "{message}")?;
            }
        }
        stdout.flush()?;
        #[cfg(windows)]
        if mode == "root-with-live-helper" && method == "turn/start" {
            start_helper(root)?;
            return Ok(());
        }
    }
    Ok(())
}

#[cfg(windows)]
fn start_helper(root: &Path) -> Result<()> {
    use std::{os::windows::process::CommandExt, process::Stdio, time::Instant};
    let mut child = std::process::Command::new(std::env::current_exe()?)
        .args([
            "--exact",
            "object_task_planning_rpc_fixture::fake_planning_helper",
            "--nocapture",
        ])
        .env("BEAVER_PLANNING_FAKE_HELPER_ROOT", root)
        .creation_flags(0x08000000) // CREATE_NO_WINDOW
        .stdin(Stdio::null())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .spawn()?;
    let deadline = Instant::now() + Duration::from_secs(3);
    while !root.join("helper-ready").exists() {
        anyhow::ensure!(
            child.try_wait()?.is_none(),
            "planning fixture helper exited early"
        );
        anyhow::ensure!(
            Instant::now() < deadline,
            "planning fixture helper did not start"
        );
        std::thread::sleep(Duration::from_millis(10));
    }
    Ok(())
}

#[cfg(windows)]
#[test]
fn fake_planning_helper() -> Result<()> {
    let Some(root) = std::env::var_os("BEAVER_PLANNING_FAKE_HELPER_ROOT") else {
        return Ok(());
    };
    let root = Path::new(&root);
    let lease = File::create(root.join("helper-lease"))?;
    FileExt::lock_exclusive(&lease)?;
    std::fs::write(root.join("helper-ready"), "ready")?;
    let deadline = std::time::Instant::now() + Duration::from_secs(8);
    while std::time::Instant::now() < deadline && !root.join("helper-stop").exists() {
        std::thread::sleep(Duration::from_millis(10));
    }
    Ok(())
}

/// Report whether the host reaped this fixture before any fallback cleanup.
#[cfg(windows)]
pub(crate) async fn helper_was_closed(root: &Path) -> Result<bool> {
    let lease = OpenOptions::new()
        .read(true)
        .write(true)
        .open(root.join("helper-lease"))?;
    if FileExt::try_lock_exclusive(&lease).is_ok() {
        return Ok(true);
    }
    std::fs::write(root.join("helper-stop"), "stop test helper")?;
    tokio::time::timeout(Duration::from_secs(2), async {
        while FileExt::try_lock_exclusive(&lease).is_err() {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await?;
    Ok(false)
}

// The host deliberately kills the fixture immediately after its final reply.
// Commit a same-directory snapshot so a kill during serialization or writing
// cannot leave a torn JSONL tail in the transcript inspected by the parent.
fn publish_transcript(root: &Path, bytes: &[u8]) -> Result<()> {
    let mut staged = tempfile::NamedTempFile::new_in(root)?;
    staged.write_all(bytes)?;
    staged.flush()?;
    staged
        .persist(root.join("rpc.jsonl"))
        .map_err(|error| error.error)?;
    Ok(())
}

#[test]
fn transcript_snapshots_survive_interrupted_staging_and_keep_strict_parsing() -> Result<()> {
    let root = tempfile::tempdir()?;
    let start = json!({"method":"thread/start","params":{"sandbox":"read-only"}});
    let reply = json!({"id":100,"result":{"success":true}});
    let mut committed = serde_json::to_vec(&start)?;
    committed.push(b'\n');
    publish_transcript(root.path(), &committed)?;
    // Simulate termination between writing the staging file and atomic commit.
    let mut interrupted = tempfile::NamedTempFile::new_in(root.path())?;
    interrupted.write_all(b"{\"id\":100,\"result\":{\"content")?;
    interrupted.flush()?;
    assert_eq!(transcript(root.path())?, vec![start.clone()]);
    committed.extend_from_slice(&serde_json::to_vec(&reply)?);
    committed.push(b'\n');
    publish_transcript(root.path(), &committed)?;
    assert_eq!(transcript(root.path())?, vec![start, reply]);
    // Never hide corruption in the authoritative, published transcript.
    std::fs::write(root.path().join("rpc.jsonl"), b"{}\n{\"broken\":\"")?;
    assert!(transcript(root.path()).is_err());
    Ok(())
}

pub(crate) fn transcript(root: &Path) -> Result<Vec<Value>> {
    Ok(std::fs::read_to_string(root.join("rpc.jsonl"))?
        .lines()
        .map(serde_json::from_str)
        .collect::<std::result::Result<_, _>>()?)
}

pub(crate) fn assert_closed(root: &Path) -> Result<()> {
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .open(root.join("lease"))?;
    file.try_lock_exclusive()?;
    Ok(())
}

pub(crate) async fn wait_until(mut ready: impl FnMut() -> bool) {
    tokio::time::timeout(Duration::from_secs(10), async {
        while !ready() {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await
    .expect("planning fixture timed out");
}
