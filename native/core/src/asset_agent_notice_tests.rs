use super::*;
use crate::{asset_preview::Client, files::Files, store::Store};
use anyhow::Context as _;
use rusqlite::{params, Connection};
use serde_json::{json, Value};
use std::sync::{Arc, Mutex};

const TASK: &str = "fixture-task";

struct Fixture {
    context: Context,
    state: Value,
    temp: tempfile::TempDir,
}

fn feedback(id: &str, round: u32, status: &str) -> Value {
    let matrix = vec![0.0_f64; 16];
    json!({
        "id":id,"sourceTaskId":TASK,"taskId":TASK,"fingerprint":"a".repeat(64),
        "timing":"now","text":"fixture only","reference":{
            "id":id,"taskId":TASK,"projectId":"fixture-project","frame":{
                "id":id,"sessionId":"fixture-session","generation":"1","sceneRevision":1,
                "viewRevision":1,"capturedAt":1,"width":720,"height":400,
                "viewMatrix":matrix,"projectionMatrix":matrix
            },"pick":null,"imagePath":"preview.png","sha256":"b".repeat(64),"used":true
        },"annotations":[],"round":round,"status":status,"createdAt":"now","deliveredAt":null,
        "impact":"","affectedStages":[],"imageObservation":"","evidence":"",
        "checkpoint":null,"history":[]
    })
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let root = temp.path().to_path_buf();
        let store = Store::open(&root)?;
        let state = json!({
            "protocolVersion":1,"taskId":TASK,"projectId":"fixture-project","revision":0,
            "round":1,"phase":"producing","sessionId":"fixture-session","stages":[],
            "feedback":[feedback("old",1,"completed"),feedback("next-round",2,"received"),
                        feedback("first",1,"received"),feedback("second",1,"pendingVerification")],
            "checkpoint":null,"lastFrame":null,"recovery":null
        });
        store.put("asset-task", TASK, &state)?;
        let context = Context {
            store: Arc::new(Mutex::new(store)),
            files: Arc::new(Files::new(root.clone())),
            client: Client::new(
                0,
                "unused fixture only".into(),
                TASK.into(),
                "fixture-project".into(),
                "fixture-session".into(),
                root,
            )?,
        };
        Ok(Self {
            context,
            state,
            temp,
        })
    }

    fn compare(&self, watch: &mut FeedbackNoticeWatch<'_>) -> Result<Option<String>> {
        let fresh = self.context.pending_notice();
        let watched = watch.pending();
        assert_eq!(
            fresh.as_ref().map_err(ToString::to_string),
            watched.as_ref().map_err(ToString::to_string),
        );
        watched
    }

    fn update(&self, state: &Value) -> Result<()> {
        self.context
            .store
            .lock()
            .map_err(|_| anyhow!("fixture store poisoned"))?
            .put("asset-task", TASK, state)
    }
}

#[test]
fn feedback_notice_keeps_exact_round_order_and_peer_commits() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut watch = FeedbackNoticeWatch::new(&fixture.context);
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("first"));
    let original = watch
        .saved
        .as_ref()
        .context("expected a memo")?
        .json
        .as_ptr();
    fixture
        .context
        .store
        .lock()
        .map_err(|_| anyhow!("fixture store poisoned"))?
        .event(TASK, "now", "assistant", "unrelated same-connection write")?;
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("first"));
    assert_eq!(
        watch.saved.as_ref().context("memo was lost")?.json.as_ptr(),
        original
    );

    let peer = Connection::open(fixture.temp.path().join("beaver.sqlite"))?;
    let mut state = fixture.state.clone();
    state["feedback"][2]["status"] = json!("checking");
    assert_eq!(state.to_string().len(), fixture.state.to_string().len());
    peer.execute(
        "UPDATE entities SET value=?1 WHERE kind='asset-task' AND id=?2",
        params![state.to_string(), TASK],
    )?;
    // The blocked first item prevents the next otherwise-deliverable item.
    assert_eq!(fixture.compare(&mut watch)?, None);
    state["feedback"][2]["status"] = json!("completed");
    fixture.update(&state)?;
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("second"));
    state["round"] = json!(2);
    fixture.update(&state)?;
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("next-round"));
    Ok(())
}

#[test]
fn feedback_notice_preserves_bad_records_and_bounds_memo_to_one_store() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut watch = FeedbackNoticeWatch::new(&fixture.context);
    fixture.compare(&mut watch)?;
    let db = watch
        .saved
        .as_ref()
        .context("expected a memo")?
        .database
        .clone();
    let peer = Connection::open(fixture.temp.path().join("beaver.sqlite"))?;
    let mut malformed = fixture.state.clone();
    malformed["feedback"][0]["reference"]["frame"]["capturedAt"] = json!("invalid old evidence");
    fixture.update(&malformed)?;
    let error = fixture
        .compare(&mut watch)
        .err()
        .context("historical data was not checked")?;
    assert_eq!(error.to_string(), "invalid stored entity JSON");
    assert!(watch.saved.is_none());
    peer.execute(
        "UPDATE entities SET value=CAST('invalid' AS BLOB) WHERE kind='asset-task' AND id=?",
        [TASK],
    )?;
    assert!(fixture.compare(&mut watch).is_err());
    peer.execute(
        "DELETE FROM entities WHERE kind='asset-task' AND id=?",
        [TASK],
    )?;
    let error = fixture
        .compare(&mut watch)
        .err()
        .context("missing asset task was hidden")?;
    assert_eq!(error.to_string(), "Asset task is not enabled");
    fixture.update(&fixture.state)?;
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("first"));

    let replacement = Store::open(&fixture.temp.path().join("other-store"))?;
    replacement.put("asset-task", TASK, &fixture.state)?;
    *fixture
        .context
        .store
        .lock()
        .map_err(|_| anyhow!("fixture store poisoned"))? = replacement;
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("first"));
    assert_ne!(
        watch
            .saved
            .as_ref()
            .context("expected a new memo")?
            .database,
        db
    );

    let mut oversized = fixture.state.clone();
    oversized["recovery"] = json!("x".repeat(MAX_SAVED_BYTES));
    fixture.update(&oversized)?;
    assert_eq!(fixture.compare(&mut watch)?.as_deref(), Some("first"));
    assert!(watch.saved.is_none());
    let mut next_turn = FeedbackNoticeWatch::new(&fixture.context);
    assert!(next_turn.saved.is_none());
    fixture.update(&fixture.state)?;
    assert_eq!(fixture.compare(&mut next_turn)?.as_deref(), Some("first"));
    Ok(())
}
