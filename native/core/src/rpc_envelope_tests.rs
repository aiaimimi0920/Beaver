use super::*;
use anyhow::{anyhow, Result};
use std::io::{self, BufRead, Write};

const WAIT: Duration = Duration::from_secs(5);

#[test]
fn echo_fixture() -> Result<()> {
    if std::env::var_os("BEAVER_RPC_ENVELOPE_FIXTURE").is_none() {
        return Ok(());
    }
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut line = String::new();
    while input.read_line(&mut line)? != 0 {
        let value: Value = serde_json::from_str(&line)?;
        let reply = match value["method"].as_str() {
            Some("fixture/echo") => json!({"id":value["id"],"result":line}),
            Some("fixture/ignore") => {
                line.clear();
                continue;
            }
            Some("fixture/finish") => {
                writeln!(output, "{}", json!({"id":value["id"],"result":true}))?;
                output.flush()?;
                return Ok(());
            }
            Some(method) => return Err(anyhow!("unexpected fixture method: {method}")),
            None => json!({"method":"fixture/captured","params":{"line":line}}),
        };
        writeln!(output, "{reply}")?;
        output.flush()?;
        line.clear();
    }
    Ok(())
}

fn line(message: Value) -> Result<Value> {
    Ok(Value::String(format!(
        "{}\n",
        serde_json::to_string(&message)?
    )))
}

async fn captured(events: &mut broadcast::Receiver<Event>) -> Result<Value> {
    timeout(WAIT, async {
        loop {
            if let Event::Notification { method, params } = events.recv().await? {
                if method == "fixture/captured" {
                    return Ok(params["line"].clone());
                }
            }
        }
    })
    .await?
}

#[tokio::test]
async fn owned_payloads_keep_exact_rpc_lines_ids_and_timeout() -> Result<()> {
    let mut command = Command::new(std::env::current_exe()?);
    command
        .args([
            "--exact",
            "rpc::envelope_tests::echo_fixture",
            "--nocapture",
        ])
        .env_clear()
        .env("BEAVER_RPC_ENVELOPE_FIXTURE", "1");
    let (rpc, mut events) = Rpc::spawn(command).map_err(anyhow::Error::msg)?;
    let params =
        json!({"context":"冻结内容 \"example\"\n".repeat(12_000),"options":[true,null,2.5]});
    let expected = line(json!({"id":1,"method":"fixture/echo","params":params}))?;
    assert_eq!(
        rpc.request_timeout("fixture/echo", params, WAIT)
            .await
            .map_err(anyhow::Error::msg)?,
        expected,
    );

    // Numeric and string callback IDs, including the payload's literal null,
    // serialize the same way as the old json! envelope.
    for (id, result) in [
        (
            json!("工具 \"id\""),
            json!({"contentItems":[{"type":"inputText","text":"large protected string".repeat(16_000)}]}),
        ),
        (json!(2.5), Value::Null),
    ] {
        let expected = line(json!({"id":id,"result":result}))?;
        rpc.respond(id, result).await.map_err(anyhow::Error::msg)?;
        assert_eq!(captured(&mut events).await?, expected);
    }
    assert_eq!(
        rpc.respond(json!({"invalid":true}), Value::Null).await,
        Err("RPC 请求标识无效".into()),
    );
    assert_eq!(
        rpc.request_timeout("fixture/ignore", Value::Null, Duration::from_millis(250))
            .await,
        Err("Codex fixture/ignore 请求超时".into()),
    );
    assert_eq!(
        rpc.request_timeout("fixture/echo", Value::Null, WAIT)
            .await
            .map_err(anyhow::Error::msg)?,
        line(json!({"id":3,"method":"fixture/echo","params":null}))?,
    );
    assert_eq!(
        rpc.request_timeout("fixture/finish", json!([]), WAIT)
            .await
            .map_err(anyhow::Error::msg)?,
        true,
    );
    timeout(WAIT, rpc.wait_for_exit())
        .await?
        .map_err(anyhow::Error::msg)?;
    Ok(())
}
