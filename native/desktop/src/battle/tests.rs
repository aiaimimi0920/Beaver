use super::*;

#[test]
fn start_and_replay_require_an_explicit_supported_band() -> Result<()> {
    let start = r#"{"op":"start","mode":"compare","cues":false,"orchestration":"ensemble"}"#;
    let replay = r#"{"op":"replay","id":7,"cues":true,"orchestration":"original"}"#;
    assert!(matches!(
        serde_json::from_str::<Request>(start)?,
        Request::Start {
            mode: Mode::Compare,
            cues: false,
            orchestration: Orchestration::Ensemble
        }
    ));
    assert!(matches!(
        serde_json::from_str::<Request>(replay)?,
        Request::Replay {
            id: 7,
            cues: true,
            orchestration: Orchestration::Original
        }
    ));
    for raw in [
        r#"{"op":"start","mode":"compare","cues":false}"#,
        r#"{"op":"replay","id":1,"cues":true}"#,
        r#"{"op":"start","mode":"compare","cues":false,"orchestration":"unknown"}"#,
        r#"{"op":"replay","id":1,"cues":true,"orchestration":null}"#,
        r#"{"op":"start","mode":"bad","cues":false,"orchestration":"original"}"#,
        r#"{"op":"replay","id":1,"cues":true,"orchestration":"ensemble","mode":"live"}"#,
        r#"{"op":"stop","id":1,"orchestration":"original"}"#,
        r#"{"op":"control","id":1,"signal":"louder"}"#,
        r#"{"op":"watch","id":1,"file":"audio"}"#,
    ] {
        assert!(serde_json::from_str::<Request>(raw).is_err());
    }
    Ok(())
}

fn playing() -> Status {
    Status {
        id: 7,
        orchestration: Orchestration::Ensemble,
        ready: true,
        done: false,
        played: 0,
        total: RATE * 35,
        section: Section::Call,
        changes: 0,
        can_replay: false,
        error: None,
    }
}

#[test]
fn failed_replay_retains_only_the_original_input_until_forgotten() -> Result<()> {
    let take = Take::scenario(Mode::Compare);
    for (source, released, retry) in [
        (Source::Replay(take.clone()), false, true),
        (Source::Replay(take.clone()), true, false),
        (Source::Scenario(Mode::Compare), false, false),
    ] {
        let mut report = Report {
            status: Status {
                played: BLOCK,
                ..playing()
            },
            take: None,
        };
        report.finish(Err(anyhow::anyhow!("原生队列欠载")), source, released);
        let wire = serde_json::to_value(report.status)?;
        assert_eq!(wire["orchestration"], "ensemble");
        assert_eq!(wire["done"], true);
        assert_eq!(wire["error"], "原生队列欠载");
        assert_eq!(wire["played"], BLOCK);
        assert_eq!(wire["total"], take.frames);
        assert_eq!(wire["canReplay"], retry);
        assert_eq!(report.take.as_ref(), retry.then_some(&take));
    }
    Ok(())
}

#[test]
fn rejects_stale_control_stop_and_replay() {
    let (control, rx) = sync_channel(8);
    let status = playing();
    let job = Arc::new(Job {
        cancel: AtomicBool::new(false),
        released: AtomicBool::new(false),
        control,
        report: Mutex::new(Report { status, take: None }),
    });
    let mut studio = Studio {
        next: 7,
        job: Some(job.clone()),
    };
    for request in [
        Request::Stop { id: 6 },
        Request::Forget { id: 6 },
        Request::Replay {
            id: 6,
            cues: true,
            orchestration: Orchestration::Original,
        },
        Request::Control {
            id: 6,
            signal: Signal::Press,
        },
        Request::Start {
            mode: Mode::Live,
            cues: false,
            orchestration: Orchestration::Ensemble,
        },
    ] {
        assert!(studio.dispatch(request).is_err());
    }
    assert!(!job.cancel.load(Ordering::Acquire));
    assert!(rx.try_recv().is_err());
    studio
        .dispatch(Request::Control {
            id: 7,
            signal: Signal::Ease,
        })
        .unwrap();
    assert_eq!(rx.try_recv().unwrap(), Signal::Ease);
    studio.dispatch(Request::Stop { id: 7 }).unwrap();
    assert!(job.cancel.load(Ordering::Acquire));
    assert!(studio
        .dispatch(Request::Control {
            id: 7,
            signal: Signal::Press
        })
        .is_err());
    for _ in 0..2 {
        studio.dispatch(Request::Forget { id: 7 }).unwrap();
    }
    assert!(job.released.load(Ordering::Acquire));
}
