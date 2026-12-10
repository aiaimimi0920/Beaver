//! One read-only app-server round. Every exit awaits disposal of its owned process.
use crate::{
    asset_tool::{error_result, text_result},
    object_task_planning::RoundKey,
    object_task_planning_launch::{restrictions, ContextText, Launch, INSTRUCTIONS},
    object_task_planning_round::{self as round, Questions},
    project_runtime::ProjectRuntime,
    rpc::{Event, Rpc},
};
use serde_json::{json, Value};
use std::{future::Future, sync::Arc};
use tokio::sync::{broadcast, watch};

pub type Notify = Arc<dyn Fn(&str) + Send + Sync>;

pub(crate) async fn run(
    runtime: &ProjectRuntime,
    key: &RoundKey,
    launch: Launch,
    mut stop: watch::Receiver<bool>,
    notify: &Notify,
) -> Result<(), String> {
    round::require_launchable(runtime, key).map_err(|error| error.to_string())?;
    if *stop.borrow() {
        return Err("OBJECT_PLANNING_INTERRUPTED".into());
    }
    let Launch {
        command,
        cwd,
        model,
        context,
        ask_tool,
        proposal_tool,
        secrets,
        timeout,
        scratch,
    } = launch;
    let _scratch = scratch;
    // On Windows the app-server root can exit while its children still own
    // pipes or the temporary HOME. Reuse the existing job-owned shutdown path.
    #[cfg(windows)]
    let spawned = Rpc::spawn_owned(command);
    #[cfg(not(windows))]
    let spawned = Rpc::spawn(command);
    let (rpc, mut events) = spawned.map_err(|error| redact(&error, &secrets))?;
    let params = json!({
        "cwd":cwd,"model":model,"modelProvider":"beaver","approvalPolicy":"never",
        "sandbox":"read-only","ephemeral":true,"developerInstructions":INSTRUCTIONS,
        "config":restrictions(),"dynamicTools":[ask_tool,proposal_tool]
    });
    let result = tokio::select! {
        biased;
        _ = cancelled(&mut stop) => Err("OBJECT_PLANNING_INTERRUPTED".into()),
        _ = tokio::time::sleep(timeout) => Err("OBJECT_PLANNING_TIMEOUT".into()),
        result = conversation(runtime, key, &rpc, &mut events, params, context, notify) => result,
    };
    // Keep the temporary HOME/cwd alive until the child and its descendants are gone.
    let closed = rpc.close().await;
    closed.and(result).map_err(|error| redact(&error, &secrets))
}

async fn cancelled(stop: &mut watch::Receiver<bool>) {
    while !*stop.borrow_and_update() {
        if stop.changed().await.is_err() {
            break;
        }
    }
}

const EARLY_TERMINALS: usize = 16;
const EARLY_TERMINAL_BYTES: usize = 128 * 1024;

#[derive(Default)]
struct EarlyTerminals {
    entries: Vec<(String, String)>,
    bytes: usize,
}

impl EarlyTerminals {
    fn insert(&mut self, turn: &str, reason: &str) {
        // Retain only the first terminal message per possible turn. Keep no
        // other payload and bound both the number and size of pending messages.
        let Some(total) = self
            .bytes
            .checked_add(turn.len())
            .and_then(|n| n.checked_add(reason.len()))
        else {
            return;
        };
        if total <= EARLY_TERMINAL_BYTES
            && self.entries.len() < EARLY_TERMINALS
            && !self.entries.iter().any(|(seen, _)| seen == turn)
        {
            self.bytes = total;
            self.entries.push((turn.into(), reason.into()));
        }
    }
}

fn terminal<'a>(thread: &str, method: &str, params: &'a Value) -> Option<(&'a str, &'a str)> {
    if params["threadId"] != thread {
        return None;
    }
    let pair = match method {
        "turn/completed" => (
            params["turn"]["id"].as_str()?,
            params["turn"]["error"]["message"]
                .as_str()
                .unwrap_or("OBJECT_PLANNING_NO_PROPOSAL: submit a proposal or a question"),
        ),
        "error" if params["willRetry"] != true => (
            params["turnId"].as_str()?,
            params["error"]["message"]
                .as_str()
                .unwrap_or("OBJECT_PLANNING_PROVIDER_ERROR"),
        ),
        _ => return None,
    };
    (!pair.0.is_empty()).then_some(pair)
}

async fn handshake(
    request: impl Future<Output = Result<Value, String>>,
    rpc: &Rpc,
    events: &mut broadcast::Receiver<Event>,
    mut early: Option<(&str, &mut EarlyTerminals)>,
) -> Result<Value, String> {
    tokio::pin!(request);
    loop {
        tokio::select! {
            biased;
            result = &mut request => return result,
            event = events.recv() => match event.map_err(|_| "OBJECT_PLANNING_EVENT_STREAM_LOST")? {
                Event::ServerRequest { id, .. } => rpc.reject(id, "Planning round is not ready; no execution is authorized").await?,
                Event::Exit => return Err("OBJECT_PLANNING_PROCESS_EXITED".into()),
                Event::Notification { method, params } => {
                    if let Some((thread, pending)) = early.as_mut() {
                        if let Some((turn, reason)) = terminal(thread, &method, &params) {
                            pending.insert(turn, reason);
                        }
                    }
                }
                Event::Log(_) => {},
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
async fn conversation(
    runtime: &ProjectRuntime,
    key: &RoundKey,
    rpc: &Rpc,
    events: &mut broadcast::Receiver<Event>,
    params: Value,
    context: ContextText,
    notify: &Notify,
) -> Result<(), String> {
    handshake(rpc.initialize(), rpc, events, None).await?;
    let thread = handshake(rpc.request("thread/start", params), rpc, events, None).await?;
    let thread = identifier(&thread, "thread")?;
    round::bind(runtime, key, &thread, None).map_err(|error| error.to_string())?;
    notify(&key.project_id);
    let mut params = json!({"threadId":thread,"input":[{"type":"text","text_elements":[]}]});
    params["input"][0]["text"] = Value::String(context.into_text());
    // The owner can edit the draft or plan during the app-server handshake.
    // Check again before paying for a turn whose proposal cannot be adopted.
    round::require_launchable(runtime, key).map_err(|error| error.to_string())?;
    // A terminal notification can precede its start response on the pipe.
    // It cannot affect the round until that exact turn is durably bound.
    let mut early = EarlyTerminals::default();
    let turn = handshake(
        rpc.request("turn/start", params),
        rpc,
        events,
        Some((&thread, &mut early)),
    )
    .await?;
    let turn = identifier(&turn, "turn")?;
    round::bind(runtime, key, &thread, Some(&turn)).map_err(|error| error.to_string())?;
    notify(&key.project_id);
    if let Some((_, reason)) = early
        .entries
        .into_iter()
        .find(|(candidate, _)| candidate == &turn)
    {
        return Err(reason);
    }
    loop {
        match events
            .recv()
            .await
            .map_err(|_| "OBJECT_PLANNING_EVENT_STREAM_LOST")?
        {
            Event::ServerRequest { id, method, params } => {
                let result = dispatch(runtime, key, &thread, &turn, &method, params);
                let (reply, settled) = match result {
                    Ok((reply, settled)) => {
                        notify(&key.project_id);
                        (text_result(reply), settled)
                    }
                    Err(error) => (error_result(&error.to_string()), false),
                };
                rpc.respond(id, reply).await?;
                if settled {
                    return Ok(());
                }
            }
            Event::Notification { method, params } => {
                if let Some((id, reason)) = terminal(&thread, &method, &params) {
                    if id == turn {
                        return Err(reason.into());
                    }
                }
            }
            Event::Exit => return Err("OBJECT_PLANNING_PROCESS_EXITED".into()),
            // Free-form text, plans, logs and unmatched notifications cannot change durable state.
            _ => {}
        }
    }
}

fn identifier(value: &Value, field: &str) -> Result<String, String> {
    value[field]["id"]
        .as_str()
        .filter(|id| !id.is_empty())
        .map(str::to_owned)
        .ok_or_else(|| format!("OBJECT_PLANNING_MISSING_{}", field.to_ascii_uppercase()))
}

fn dispatch(
    runtime: &ProjectRuntime,
    key: &RoundKey,
    thread: &str,
    turn: &str,
    method: &str,
    mut params: Value,
) -> anyhow::Result<(Value, bool)> {
    anyhow::ensure!(
        method == "item/tool/call" && params["namespace"].is_null(),
        "OBJECT_PLANNING_TOOL_DENIED"
    );
    anyhow::ensure!(
        params["threadId"] == thread && params["turnId"] == turn,
        "OBJECT_PLANNING_RPC_IDENTITY_MISMATCH"
    );
    match params["tool"].as_str() {
        Some("beaver_ask_user") => match round::questions(runtime, key, &params["arguments"])? {
            Questions::Answered(answers) => Ok((answers.reply(), false)),
            Questions::Waiting => Ok((
                json!({"status":"awaitingInput","message":"Questions saved. The host will stop this process and wait for the user."}),
                true,
            )),
        },
        Some("beaver_propose_object_tasks") => {
            let arguments = params
                .get_mut("arguments")
                .map(Value::take)
                .unwrap_or(Value::Null);
            round::propose(runtime, key, serde_json::from_value(arguments)?)?;
            Ok((
                json!({"status":"proposed","message":"Proposal saved for explicit user adoption. No tasks were committed or executed."}),
                true,
            ))
        }
        _ => anyhow::bail!("OBJECT_PLANNING_TOOL_DENIED"),
    }
}

pub(crate) fn redact(message: &str, secrets: &[String]) -> String {
    secrets
        .iter()
        .filter(|secret| !secret.is_empty())
        .fold(message.into(), |text, secret| {
            text.replace(secret, "[REDACTED_SECRET]")
        })
}

#[cfg(test)]
#[path = "object_task_planning_executor_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "object_task_planning_question_replay_tests.rs"]
mod question_replay_tests;
