use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_task_planning as planning,
    object_task_planning_fixture as fixture, object_task_planning_rpc_fixture as fake,
    object_tasks::AssumptionSource,
};
use anyhow::Result;
use std::time::Duration;

#[tokio::test]
async fn manual_questions_and_proposals_release_the_owned_process_and_home() -> Result<()> {
    for (mode, expected) in [
        ("questions", planning::Status::AwaitingInput),
        ("proposal", planning::Status::Proposed),
    ] {
        let project = Fixture::new()?;
        let runtime = project.runtime.clone();
        let session = planning::start(&runtime, &fixture::input())?.session;
        let key = RoundKey::from(&session);
        let output = tempfile::tempdir()?;
        let launch = fake::launch(output.path(), mode, round::context(&runtime, &key)?)?;
        let home = launch.cwd.clone();
        let (_sender, receiver) = watch::channel(false);
        run(&runtime, &key, launch, receiver, &fake::notify())
            .await
            .map_err(anyhow::Error::msg)?;
        assert_eq!(fixture::session(&runtime)?.status, expected);
        fake::assert_closed(output.path())?;
        assert!(!home.exists());
        let messages = fake::transcript(output.path())?;
        let start = messages
            .iter()
            .find(|m| m["method"] == "thread/start")
            .unwrap();
        assert_eq!(start["params"]["sandbox"], "read-only");
        assert_eq!(start["params"]["ephemeral"], true);
        assert_eq!(start["params"]["dynamicTools"].as_array().unwrap().len(), 2);
    }
    Ok(())
}

#[tokio::test]
async fn automatic_decisions_and_correctable_errors_reach_a_structured_proposal() -> Result<()> {
    for mode in ["automatic", "correction"] {
        let project = Fixture::new()?;
        let runtime = project.runtime.clone();
        let mut input = fixture::input();
        input.ask_ratio = 0;
        let session = planning::start(&runtime, &input)?.session;
        let key = RoundKey::from(&session);
        let output = tempfile::tempdir()?;
        let launch = fake::launch(output.path(), mode, round::context(&runtime, &key)?)?;
        let (_sender, receiver) = watch::channel(false);
        run(&runtime, &key, launch, receiver, &fake::notify())
            .await
            .map_err(anyhow::Error::msg)?;
        let session = fixture::session(&runtime)?;
        assert_eq!(session.status, planning::Status::Proposed);
        assert_eq!(session.proposal.as_ref().unwrap().tasks.len(), 1);
        let replies = fake::transcript(output.path())?;
        if mode == "automatic" {
            assert_eq!(session.decisions[0].source, AssumptionSource::Automatic);
            assert_eq!(session.decisions[0].answer, "Stylized");
            let reply = replies.iter().find(|m| m["id"] == 100).unwrap();
            assert_eq!(reply["result"]["success"], true);
        } else {
            for id in 100..104 {
                let reply = replies.iter().find(|m| m["id"] == id).unwrap();
                assert_eq!(reply["result"]["success"], false, "call {id}");
            }
            assert_eq!(
                session.revision, 4,
                "denied callbacks cannot mutate the session"
            );
        }
        fake::assert_closed(output.path())?;
    }
    Ok(())
}

#[tokio::test]
async fn empty_completion_provider_error_and_timeouts_are_errors_and_close_the_process(
) -> Result<()> {
    for (mode, error) in [
        ("empty", "OBJECT_PLANNING_NO_PROPOSAL"),
        ("error", "[REDACTED_SECRET]"),
        ("hang", "OBJECT_PLANNING_TIMEOUT"),
        ("initialize-hang", "OBJECT_PLANNING_TIMEOUT"),
    ] {
        let project = Fixture::new()?;
        let runtime = project.runtime.clone();
        let key = RoundKey::from(&planning::start(&runtime, &fixture::input())?.session);
        let output = tempfile::tempdir()?;
        let mut launch = fake::launch(output.path(), mode, json!({}))?;
        launch.timeout = Duration::from_secs(2);
        let (_sender, receiver) = watch::channel(false);
        let result = run(&runtime, &key, launch, receiver, &fake::notify())
            .await
            .unwrap_err();
        assert!(result.contains(error), "{result}");
        assert!(!result.contains("test-provider-secret"));
        fake::assert_closed(output.path())?;
    }
    Ok(())
}

#[cfg(windows)]
#[tokio::test]
async fn windows_planning_timeout_reaps_the_helper_after_the_server_root_exits() -> Result<()> {
    let f = Fixture::new()?;
    let key = RoundKey::from(&planning::start(&f.runtime, &fixture::input())?.session);
    let output = tempfile::tempdir()?;
    let mut launch = fake::launch(
        output.path(),
        "root-with-live-helper",
        round::context(&f.runtime, &key)?,
    )?;
    launch.timeout = Duration::from_secs(3);
    let scratch = launch.cwd.clone();
    let (_stop, receiver) = watch::channel(false);
    let result = run(&f.runtime, &key, launch, receiver, &fake::notify()).await;
    let closed = fake::helper_was_closed(output.path()).await?;
    assert_eq!(result.unwrap_err(), "OBJECT_PLANNING_TIMEOUT");
    fake::assert_closed(output.path())?;
    assert!(
        closed,
        "planner returned before the same request's helper exited"
    );
    assert!(!scratch.exists());
    assert!(fixture::session(&f.runtime)?.proposal.is_none());
    let transcript = fake::transcript(output.path())?;
    assert_eq!(
        transcript
            .iter()
            .filter(|frame| frame["method"] == "turn/start")
            .count(),
        1
    );
    Ok(())
}

#[tokio::test]
async fn cancellation_closes_a_hung_handshake_and_late_round_cannot_spawn() -> Result<()> {
    let project = Fixture::new()?;
    let runtime = project.runtime.clone();
    let session = planning::start(&runtime, &fixture::input())?.session;
    let key = RoundKey::from(&session);
    let output = tempfile::tempdir()?;
    let launch = fake::launch(output.path(), "initialize-hang", json!({}))?;
    let (sender, receiver) = watch::channel(false);
    let notify: Notify = Arc::new(|_| {});
    let cancel = async {
        fake::wait_until(|| output.path().join("rpc.jsonl").exists()).await;
        sender.send(true).unwrap();
    };
    let (result, ()) = tokio::join!(run(&runtime, &key, launch, receiver, &notify), cancel);
    assert_eq!(result.unwrap_err(), "OBJECT_PLANNING_INTERRUPTED");
    fake::assert_closed(output.path())?;
    planning::cancel(
        &runtime,
        &fixture::command(&fixture::session(&runtime)?, "cancel"),
    )?;
    let late_output = tempfile::tempdir()?;
    let launch = fake::launch(late_output.path(), "proposal", json!({}))?;
    let (_sender, receiver) = watch::channel(false);
    assert!(run(&runtime, &key, launch, receiver, &notify)
        .await
        .unwrap_err()
        .contains("STALE_ROUND"));
    assert!(!late_output.path().join("lease").exists());
    Ok(())
}

#[tokio::test]
async fn prepared_prompt_cannot_spawn_after_its_round_is_replaced() -> Result<()> {
    let f = Fixture::new()?;
    let first = planning::start(&f.runtime, &fixture::input())?.session;
    let key = RoundKey::from(&first);
    let prompt = round::context(&f.runtime, &key)?;
    let output = tempfile::tempdir()?;
    let launch = fake::launch(output.path(), "proposal", prompt)?;
    let scratch = launch.cwd.clone();
    round::questions(
        &f.runtime,
        &key,
        &json!({"questions":[fixture::question("style", 90)]}),
    )?;
    let waiting = fixture::session(&f.runtime)?;
    let current = planning::answer(
        &f.runtime,
        &planning::AnswerRequest {
            project_id: waiting.project_id,
            session_id: waiting.id,
            request_id: "answer-after-prepare".into(),
            expected_revision: waiting.revision,
            answers: [("style".into(), "Owner's newest decision".into())].into(),
        },
    )?
    .session;
    let after_answer = fixture::session(&f.runtime)?;
    let (_stop, receiver) = watch::channel(false);
    assert_eq!(
        run(&f.runtime, &key, launch, receiver, &fake::notify())
            .await
            .unwrap_err(),
        "OBJECT_PLANNING_STALE_ROUND"
    );
    assert!(!output.path().join("lease").exists());
    assert!(!scratch.exists());
    assert_eq!(fixture::session(&f.runtime)?, after_answer);
    assert_eq!(after_answer, current);
    let prompt = round::context(&f.runtime, &RoundKey::from(&current))?;
    assert_eq!(prompt["goal"], first.input.goal);
    assert_eq!(prompt["acceptance"], first.input.acceptance);
    assert_eq!(prompt["decisions"][0]["answer"], "Owner's newest decision");
    Ok(())
}

#[tokio::test]
async fn turn_start_sends_the_exact_checked_prompt_with_multilingual_evidence() -> Result<()> {
    let f = Fixture::new()?;
    let mut input = fixture::input();
    input.goal = "保持角色轮廓，不改 \"发型\"。\nOnly adjust the face.".into();
    input.acceptance = "对比五个角度；参考贴图保持不变。".into();
    let started = planning::start(&f.runtime, &input)?.session;
    let key = RoundKey::from(&started);
    let mut prompt = round::context(&f.runtime, &key)?;
    prompt["project"]["objects"] = json!([{
        "id": "face",
        "versions": [{"versionId":"v1","manifest":{
            "status":"accepted","files":[{"path":"角色/面部.blend",
            "sha256":"a".repeat(64),"role":"source","bytes":1234}]
        }}]
    }]);
    prompt["decisions"] = json!([{"id":"owner1","source":"user",
        "question":{"id":"side","question":"Which side?"},
        "answer":"只修左眼，保留原始材质。"
    }]);
    let expected = prompt.to_string();
    let output = tempfile::tempdir()?;
    let launch = fake::launch(output.path(), "proposal", prompt)?;
    let (_stop, receiver) = watch::channel(false);
    run(&f.runtime, &key, launch, receiver, &fake::notify())
        .await
        .map_err(anyhow::Error::msg)?;
    fake::assert_closed(output.path())?;
    let transcript = fake::transcript(output.path())?;
    let turn = transcript
        .iter()
        .find(|frame| frame["method"] == "turn/start")
        .unwrap();
    assert_eq!(
        turn["params"]["input"],
        json!([{"type":"text","text":expected,"text_elements":[]}])
    );
    Ok(())
}

#[test]
fn early_terminal_retention_keeps_first_and_bounds_count_and_utf8_bytes() {
    let mut buffered = EarlyTerminals::default();
    buffered.insert("turn", "第一条");
    buffered.insert("turn", "ignored successor message");
    for index in 0..EARLY_TERMINALS {
        buffered.insert(&format!("other-{index}"), "finished");
    }
    assert_eq!(buffered.entries.len(), EARLY_TERMINALS);
    assert_eq!(buffered.entries[0], ("turn".into(), "第一条".into()));
    assert_eq!(
        buffered.bytes,
        buffered
            .entries
            .iter()
            .map(|(id, text)| id.len() + text.len())
            .sum::<usize>()
    );

    let mut buffered = EarlyTerminals::default();
    let oversized = "x".repeat(EARLY_TERMINAL_BYTES);
    buffered.insert("a", &oversized);
    assert!(buffered.entries.is_empty());
    buffered.insert("a", &oversized[1..]);
    buffered.insert("b", "already full");
    assert_eq!(buffered.bytes, EARLY_TERMINAL_BYTES);
    assert_eq!(buffered.entries.len(), 1);
}

#[tokio::test]
async fn pre_ack_terminal_events_are_scoped_to_the_acknowledged_planning_turn() -> Result<()> {
    for (mode, expected, bound) in [
        ("early-good-proposal", None, true),
        ("early-bad-ack", Some("turn ack rejected"), false),
        ("early-no-ack", Some("OBJECT_PLANNING_TIMEOUT"), false),
        (
            "early-provider",
            Some("Provider rejected [REDACTED_SECRET]"),
            true,
        ),
        (
            "early-completed",
            Some("OBJECT_PLANNING_NO_PROPOSAL: submit a proposal or a question"),
            true,
        ),
    ] {
        let project = Fixture::new()?;
        let start = planning::start(&project.runtime, &fixture::input())?.session;
        let key = RoundKey::from(&start);
        let output = tempfile::tempdir()?;
        let context = round::context(&project.runtime, &key)?;
        let mut launch = fake::launch(output.path(), mode, context)?;
        launch.timeout = Duration::from_secs(3);
        let home = launch.cwd.clone();
        let (_hold, stop) = watch::channel(false);
        let result = run(&project.runtime, &key, launch, stop, &fake::notify()).await;
        fake::assert_closed(output.path())?;
        assert!(!home.exists());
        let transcript = fake::transcript(output.path())?;
        assert_eq!(
            transcript
                .iter()
                .filter(|r| r["method"] == "turn/start")
                .count(),
            1,
            "{mode}"
        );
        assert!(transcript.iter().any(|r| r["id"] == fake::PRE_BIND_PROBE
            && r["error"]["message"] == fake::PRE_BIND_REJECTION));
        let session = fixture::session(&project.runtime)?;
        assert_eq!(session.thread_id.as_deref(), Some("thread"), "{mode}");
        assert_eq!(
            session.turn_id.as_deref(),
            bound.then_some("turn"),
            "{mode}"
        );
        if let Some(expected) = expected {
            assert!(session.proposal.is_none(), "{mode}");
            assert_eq!(result.unwrap_err(), expected, "{mode}");
        } else {
            assert_eq!(result, Ok(()));
            assert_eq!(session.status, planning::Status::Proposed);
            let proposal = session.proposal.expect("accepted proposal persisted");
            assert_eq!(proposal.tasks.len(), 1);
            assert_eq!(proposal.tasks[0].id, "make-hero");
        }
    }
    Ok(())
}

#[test]
fn owned_planning_proposal_arguments_keep_guard_order_and_explicit_adoption() -> Result<()> {
    let project = Fixture::new()?;
    let runtime = &project.runtime;
    let started = planning::start(runtime, &fixture::input())?.session;
    let key = RoundKey::from(&started);
    round::bind(runtime, &key, "owned-thread", None)?;
    round::bind(runtime, &key, "owned-thread", Some("owned-turn"))?;
    let before = fixture::session(runtime)?;
    let valid = json!({
        "tool":"beaver_propose_object_tasks", "threadId":"owned-thread", "turnId":"owned-turn",
        "arguments":fixture::proposal(),
    });
    let mut missing = valid.clone();
    missing.as_object_mut().unwrap().remove("arguments");
    let mut null = valid.clone();
    null["arguments"] = Value::Null;
    let mut malformed = valid.clone();
    malformed["arguments"]["tasks"][0]["position"] = json!(-1);
    let invalid_plan =
        serde_json::from_value::<crate::object_tasks::PlanProposal>(malformed["arguments"].clone())
            .unwrap_err()
            .to_string();
    let absent_plan = serde_json::from_value::<crate::object_tasks::PlanProposal>(Value::Null)
        .unwrap_err()
        .to_string();
    let mut wrong_turn = malformed.clone();
    wrong_turn["turnId"] = json!("old");
    let mut wrong_namespace = wrong_turn.clone();
    wrong_namespace["namespace"] = json!("unrelated");
    for (method, params, error) in [
        (
            "wrong/method",
            malformed.clone(),
            "OBJECT_PLANNING_TOOL_DENIED",
        ),
        (
            "item/tool/call",
            wrong_namespace,
            "OBJECT_PLANNING_TOOL_DENIED",
        ),
        (
            "item/tool/call",
            wrong_turn,
            "OBJECT_PLANNING_RPC_IDENTITY_MISMATCH",
        ),
        ("item/tool/call", missing, absent_plan.as_str()),
        ("item/tool/call", null, absent_plan.as_str()),
        ("item/tool/call", malformed, invalid_plan.as_str()),
    ] {
        assert_eq!(
            dispatch(runtime, &key, "owned-thread", "owned-turn", method, params)
                .unwrap_err()
                .to_string(),
            error,
        );
        assert_eq!(fixture::session(runtime)?, before);
    }

    let (result, settled) = dispatch(
        runtime,
        &key,
        "owned-thread",
        "owned-turn",
        "item/tool/call",
        valid,
    )?;
    assert!(settled);
    assert_eq!(result["status"], "proposed");
    let proposed = fixture::session(runtime)?;
    assert_eq!(proposed.status, planning::Status::Proposed);
    assert_eq!(proposed.revision, before.revision + 1);
    assert_eq!(proposed.proposal.unwrap().tasks[0].id, "make-hero");
    assert!(proposed.adopted_draft.is_none());
    assert_eq!(project.count("object_task")?, 0);
    Ok(())
}
