use super::*;
use crate::object_task_planning_fixture::command;

#[test]
fn project_derivation_planning_carries_resume_receipt_without_relaunching_history() -> Result<()> {
    let f = Fixture::new()?;
    let runtime = ProjectStore::open(&f.base.source, "original")?.into_runtime();
    let waiting = current(&runtime, "waiting")?;
    let answered = planning::answer(
        &runtime,
        &planning::AnswerRequest {
            project_id: waiting.project_id,
            session_id: waiting.id,
            request_id: "answer-before-stop".into(),
            expected_revision: waiting.revision,
            answers: [("next".into(), "retain this owner answer".into())].into(),
        },
    )?
    .session;
    round::finish(
        &runtime,
        &planning::RoundKey::from(&answered),
        planning::Status::Interrupted,
        "fixture",
    )?;
    let stopped = current(&runtime, "waiting")?;
    let request = command(&stopped, "resume-source");
    let resumed = planning::resume(&runtime, &request)?;
    assert!(resumed.launch);
    round::finish(
        &runtime,
        &planning::RoundKey::from(&resumed.session),
        planning::Status::Interrupted,
        "fixture",
    )?;
    let before = current(&runtime, "waiting")?;
    drop(runtime);

    let preparation = f.base.temp.path().join("resume-copy");
    let prepared = copy::prepare(f.base.request(), &preparation)?;
    let target = f.base.temp.path().join("resume-target");
    assembly::create(&preparation, &target)?;
    assembly::activate(&preparation, &target)?;
    let runtime = ProjectStore::open(&target.join("project"), "derived")?.into_runtime();
    let kept = current(&runtime, "waiting")?;
    assert_eq!(kept.status, planning::Status::Interrupted);
    assert_eq!(kept.revision, before.revision);
    assert_eq!(kept.round, before.round);
    assert_eq!(kept.decisions, before.decisions);

    let key =
        Rewrite(&prepared.identities).key("object_task_planning_receipt", &request.request_id)?;
    let receipt: Value = runtime
        .store()
        .lock()
        .unwrap()
        .get("object_task_planning_receipt", &key.id)?
        .unwrap();
    assert_eq!(receipt["operation"], "resume");
    let historical: planning::SessionRequest = serde_json::from_value(receipt["request"].clone())?;
    assert_eq!(historical.project_id, "derived");
    assert_eq!(historical.session_id, kept.id);
    assert_eq!(historical.request_id, key.id);
    assert_eq!(historical.expected_revision, request.expected_revision);
    let replay = planning::resume(&runtime, &historical)?;
    assert!(!replay.launch);
    assert_eq!(replay.session, kept);
    let explicit = planning::resume(&runtime, &command(&kept, "resume-derived"))?;
    assert!(explicit.launch);
    assert_eq!(explicit.session.round, kept.round + 1);
    assert_ne!(explicit.session.round_id, kept.round_id);
    assert_eq!(explicit.session.decisions, kept.decisions);
    Ok(())
}
