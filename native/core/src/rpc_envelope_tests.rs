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

#[test]
fn inbound_fixture() -> Result<()> {
    if std::env::var_os("BEAVER_RPC_INBOUND_FIXTURE").is_none() {
        return Ok(());
    }
    let mut output = io::stdout().lock();
    let mut delayed = None;
    fn frame(output: &mut impl Write, value: Value) -> Result<()> {
        serde_json::to_writer(&mut *output, &value)?;
        output.write_all(b"\n")?;
        Ok(())
    }
    for line in io::stdin().lock().lines() {
        let request: Value = serde_json::from_str(&line?)?;
        let id = &request["id"];
        match request["method"].as_str().unwrap_or_default() {
            "incoming/matrix" => {
                frame(&mut output, json!({"method":"incoming/begin"}))?;
                output.write_all(b"{broken\n\x80\n[]\n")?;
                for value in [
                    json!({"method":"missing"}),
                    json!({"method":"null","params":null}),
                    json!({"method":"array","params":[1,2]}),
                    json!({"method":"bad-id","id":true,"params":{"v":1}}),
                    json!({"method":"zero","id":0,"params":{"nested":{"t":"你好\\\n"}}}),
                    json!({"method":"negative","id":-3,"params":{}}),
                    json!({"method":"float","id":2.5,"params":{}}),
                    json!({"method":"text","id":"工具 \"id\"","params":{"value":null}}),
                    json!({"method":"","id":null,"params":{}}),
                    json!({"method":42,"id":"unmatched"}),
                ] {
                    frame(&mut output, value)?;
                }
                frame(
                    &mut output,
                    json!({"method":42,"id":id,"result":{"matched":true}}),
                )?;
            }
            "incoming/error" => {
                frame(
                    &mut output,
                    json!({"id":id,"error":{"message":"保持现有范围"},"result":"ignored"}),
                )?;
            }
            "incoming/fallback-error" => {
                frame(&mut output, json!({"id":id,"error":false,"result":true}))?
            }
            "incoming/null-error" => frame(
                &mut output,
                json!({"id":id,"error":null,"result":{"result":4}}),
            )?,
            "incoming/null-result" => frame(&mut output, json!({"id":id,"result":null}))?,
            "incoming/missing-result" => frame(&mut output, json!({"id":id}))?,
            "incoming/string-id" => {
                frame(&mut output, json!({"id":id.to_string(),"result":"wrong"}))?;
                frame(&mut output, json!({"id":id,"result":"right"}))?;
            }
            "incoming/late" => {
                delayed = Some(id.clone());
                frame(
                    &mut output,
                    json!({"method":"incoming/seen","params":{"id":id}}),
                )?;
            }
            "incoming/next" => {
                if let Some(id) = delayed.take() {
                    frame(&mut output, json!({"id":id,"result":"late"}))?;
                }
                frame(&mut output, json!({"id":id,"result":"current"}))?;
            }
            "incoming/cap" | "incoming/over-cap" => {
                // Include the line delimiter in the inbound byte budget.
                let prefix = format!("{{\"id\":{id},\"result\":\"");
                let suffix = b"\"}\n";
                let mask = usize::from(request["method"] == "incoming/over-cap");
                let n = 8 * 1024 * 1024 + mask - prefix.len() - suffix.len();
                output.write_all(prefix.as_bytes())?;
                let block = [b'x'; 8192];
                for _ in 0..n / block.len() {
                    output.write_all(&block)?;
                }
                output.write_all(&block[..n % block.len()])?;
                output.write_all(suffix)?;
            }
            "incoming/finish" => {
                frame(&mut output, json!({"id":id,"result":true}))?;
                output.flush()?;
                return Ok(());
            }
            method => return Err(anyhow!("unexpected incoming fixture method: {method}")),
        }
        output.flush()?;
    }
    Ok(())
}

fn spawn_inbound_fixture() -> Result<(Rpc, broadcast::Receiver<Event>)> {
    let mut command = Command::new(std::env::current_exe()?);
    command
        .args([
            "--exact",
            "rpc::envelope_tests::inbound_fixture",
            "--nocapture",
        ])
        .env_clear()
        .env("BEAVER_RPC_INBOUND_FIXTURE", "1");
    Rpc::spawn(command).map_err(anyhow::Error::msg)
}

async fn next_inbound_event(events: &mut broadcast::Receiver<Event>) -> Result<Event> {
    Ok(timeout(WAIT, events.recv()).await??)
}

async fn collect_inbound_matrix(
    events: &mut broadcast::Receiver<Event>,
    count: usize,
) -> Result<Vec<Value>> {
    // The test runner emits its own startup text before the fake app server.
    loop {
        match next_inbound_event(events).await? {
            Event::Notification { method, .. } if method == "incoming/begin" => break,
            Event::Log(_) => {}
            event => return Err(anyhow!("unexpected event before fixture: {event:?}")),
        }
    }
    let mut values = Vec::with_capacity(count);
    for _ in 0..count {
        values.push(match next_inbound_event(events).await? {
            Event::Notification { method, params } => json!({"method":method,"params":params}),
            Event::ServerRequest { id, method, params } => {
                json!({"id":id,"method":method,"params":params})
            }
            Event::Log(log) => json!(log),
            Event::Exit => return Err(anyhow!("unexpected EOF inside matrix")),
        });
    }
    Ok(values)
}

#[tokio::test]
async fn owned_inbound_frames_keep_dispatch_ids_fanout_and_late_reply_rules() -> Result<()> {
    let (rpc, mut first) = spawn_inbound_fixture()?;
    let mut second = first.resubscribe();
    let request = |method| rpc.request_timeout(method, Value::Null, WAIT);
    assert_eq!(
        request("incoming/matrix")
            .await
            .map_err(anyhow::Error::msg)?,
        json!({"matched":true})
    );
    let expected = vec![
        json!("忽略无法解析的 Codex 输出"),
        json!("忽略无法解析的 Codex 输出"),
        json!("忽略无法解析的 Codex 输出"),
        json!({"method":"missing","params":{}}),
        json!({"method":"null","params":{}}),
        json!({"method":"array","params":{}}),
        json!({"method":"bad-id","params":{"v":1}}),
        json!({"method":"zero","id":0,"params":{"nested":{"t":"你好\\\n"}}}),
        json!({"method":"negative","id":-3,"params":{}}),
        json!({"method":"float","id":2.5,"params":{}}),
        json!({"method":"text","id":"工具 \"id\"","params":{"value":null}}),
        json!({"method":"","params":{}}),
    ];
    assert_eq!(
        collect_inbound_matrix(&mut first, expected.len()).await?,
        expected
    );
    assert_eq!(
        collect_inbound_matrix(&mut second, expected.len()).await?,
        expected
    );
    drop(second);

    for (method, expected) in [
        ("incoming/error", Err("保持现有范围".into())),
        ("incoming/fallback-error", Err("Codex RPC error".into())),
        ("incoming/null-error", Ok(json!({"result":4}))),
        ("incoming/null-result", Ok(Value::Null)),
        ("incoming/missing-result", Ok(Value::Null)),
        ("incoming/string-id", Ok(json!("right"))),
    ] {
        assert_eq!(request(method).await, expected);
    }
    assert_eq!(
        rpc.request_timeout("incoming/late", Value::Null, Duration::from_millis(250))
            .await,
        Err("Codex incoming/late 请求超时".into())
    );
    assert!(
        matches!(next_inbound_event(&mut first).await?, Event::Notification { method, .. } if method == "incoming/seen")
    );
    assert_eq!(
        request("incoming/next").await.map_err(anyhow::Error::msg)?,
        "current"
    );
    {
        let pending = request("incoming/late");
        tokio::pin!(pending);
        tokio::select! {
            result = &mut pending => return Err(anyhow!("unexpected reply before cancellation: {result:?}")),
            seen = next_inbound_event(&mut first) => assert!(
                matches!(seen?, Event::Notification { method, .. } if method == "incoming/seen")
            ),
        }
        // Drop the request future while waiting; a late reply cannot reach the next request.
    }
    assert_eq!(
        request("incoming/next").await.map_err(anyhow::Error::msg)?,
        "current"
    );
    assert_eq!(
        request("incoming/finish")
            .await
            .map_err(anyhow::Error::msg)?,
        true
    );
    timeout(WAIT, rpc.wait_for_exit())
        .await?
        .map_err(anyhow::Error::msg)?;
    Ok(())
}

#[tokio::test]
async fn owned_inbound_response_validates_payload_and_exact_eight_mib_cap() -> Result<()> {
    let (rpc, _events) = spawn_inbound_fixture()?;
    let data = rpc
        .request_timeout("incoming/cap", Value::Null, WAIT)
        .await
        .map_err(anyhow::Error::msg)?;
    let text = data.as_str().expect("large response was a string");
    let framing_len = br#"{"id":1,"result":""}"#.len() + 1;
    assert_eq!(text.len(), 8 * 1024 * 1024 - framing_len);
    assert!(text.bytes().all(|byte| byte == b'x'));
    drop(data);
    assert_eq!(
        rpc.request_timeout("incoming/over-cap", Value::Null, WAIT)
            .await,
        Err("Codex 单条消息超过 8 MiB".into())
    );
    rpc.close().await.map_err(anyhow::Error::msg)?;
    Ok(())
}
