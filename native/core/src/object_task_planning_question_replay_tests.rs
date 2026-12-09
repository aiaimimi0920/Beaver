use super::*;
use crate::{
    object_catalog_test_fixture::Fixture, object_task_planning as planning,
    object_task_planning_fixture as fixture, object_task_planning_rpc_fixture as fake,
    object_tasks::AssumptionSource,
};
use anyhow::Result;

fn request_answer(waiting: &planning::Session, id: &str, choice: &str) -> planning::AnswerRequest {
    planning::AnswerRequest {
        project_id: waiting.project_id.clone(),
        session_id: waiting.id.clone(),
        request_id: id.into(),
        expected_revision: waiting.revision,
        answers: [("style".into(), choice.into())].into(),
    }
}

fn ask(f: &Fixture, session: &planning::Session, questions: Vec<Value>) -> Result<Questions> {
    round::questions(
        &f.runtime,
        &RoundKey::from(session),
        &json!({"questions":questions}),
    )
}

async fn mock_turn(f: &Fixture, session: &planning::Session, mode: &str) -> Result<Vec<Value>> {
    let output = tempfile::tempdir()?;
    let key = RoundKey::from(session);
    let launch = fake::launch(output.path(), mode, round::context(&f.runtime, &key)?)?;
    let (_sender, stop) = watch::channel(false);
    run(&f.runtime, &key, launch, stop, &fake::notify())
        .await
        .map_err(anyhow::Error::msg)?;
    fake::assert_closed(output.path())?;
    fake::transcript(output.path())
}

#[tokio::test]
async fn exact_owner_question_reuses_saved_evidence_in_two_model_turns() -> Result<()> {
    let f = Fixture::new()?;
    let started = planning::start(&f.runtime, &fixture::input())?;
    assert!(started.launch);
    let first = mock_turn(&f, &started.session, "questions").await?;
    let waiting = fixture::session(&f.runtime)?;
    assert_eq!(waiting.status, planning::Status::AwaitingInput);
    let answered = planning::answer(
        &f.runtime,
        &request_answer(&waiting, "answer-old", "Realistic"),
    )?;
    assert!(answered.launch);
    let second = mock_turn(&f, &answered.session, "repeat-question").await?;
    let proposed = fixture::session(&f.runtime)?;
    assert_eq!(proposed.status, planning::Status::Proposed);
    assert_eq!(proposed.round, 2);
    assert_eq!(proposed.decisions, answered.session.decisions);
    assert_eq!(
        proposed
            .proposal
            .unwrap()
            .assumptions
            .iter()
            .filter(|a| a.source == AssumptionSource::User)
            .count(),
        1
    );
    assert_eq!(
        first
            .iter()
            .chain(&second)
            .filter(|m| m["method"] == "turn/start")
            .count(),
        2
    );
    let ctx = second.iter().find(|m| m["method"] == "turn/start").unwrap();
    let context: Value = serde_json::from_str(ctx["params"]["input"][0]["text"].as_str().unwrap())?;
    assert_eq!(context["goal"], started.session.input.goal);
    assert_eq!(context["acceptance"], started.session.input.acceptance);
    let reply = second.iter().find(|m| m["id"] == 100).unwrap();
    let body: Value =
        serde_json::from_str(reply["result"]["contentItems"][0]["text"].as_str().unwrap())?;
    assert_eq!(body["answers"]["style"], "Realistic");
    assert_eq!(body["source"], "user");
    assert_eq!(body["sources"]["style"], "user");
    assert_eq!(body["replayedQuestionIds"], json!(["style"]));
    Ok(())
}

#[test]
fn exact_replay_adds_no_evidence_and_does_not_hide_new_questions() -> Result<()> {
    let f = Fixture::new()?;
    let mut input = fixture::input();
    input.ask_ratio = 30;
    let started = planning::start(&f.runtime, &input)?.session;
    let original = fixture::question("style", 90);
    assert!(matches!(
        ask(&f, &started, vec![original.clone()])?,
        Questions::Waiting
    ));
    let waiting = fixture::session(&f.runtime)?;
    let answered = planning::answer(
        &f.runtime,
        &request_answer(&waiting, "answer-original", "Realistic"),
    )?
    .session;
    let Questions::Answered(replayed) = ask(&f, &answered, vec![original.clone()])? else {
        panic!("same question was parked again");
    };
    assert_eq!(replayed.reply()["sources"]["style"], "user");
    assert_eq!(fixture::session(&f.runtime)?, answered);

    let Questions::Answered(mixed) = ask(
        &f,
        &answered,
        vec![original.clone(), fixture::question("texture", 10)],
    )?
    else {
        panic!("automatically answered new question should not park the round");
    };
    assert_eq!(mixed.reply()["source"], "mixed");
    assert_eq!(
        mixed.reply()["sources"],
        json!({"style":"user","texture":"automatic"})
    );
    let before_change = fixture::session(&f.runtime)?;
    let mut changed = original.clone();
    changed["options"][0]["label"] = json!("Simplified");
    changed["recommended"] = json!("Simplified");
    assert!(matches!(
        ask(&f, &before_change, vec![changed])?,
        Questions::Waiting
    ));
    let changed_waiting = fixture::session(&f.runtime)?;
    assert_eq!(changed_waiting.questions.len(), 1);
    assert_eq!(changed_waiting.questions[0]["recommended"], "Simplified");
    let newer = planning::answer(
        &f.runtime,
        &request_answer(&changed_waiting, "answer-updated", "Simplified"),
    )?
    .session;
    assert!(matches!(
        ask(&f, &newer, vec![original])?,
        Questions::Waiting
    ));
    assert_eq!(fixture::session(&f.runtime)?.decisions.len(), 3);
    Ok(())
}
