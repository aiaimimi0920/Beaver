use super::{is_contended, RunProgress, WriteOutcome};
use crate::validation::{
    jobs::{save, State, Storage},
    model::Run,
    sandbox::Sandbox,
    test_support::Fixture,
    visual,
};
use anyhow::{Context, Result};
use rusqlite::Connection;
use serde_json::{json, Value};
use std::{
    fs,
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, AtomicUsize, Ordering},
        Arc, Mutex,
    },
    time::Duration,
};

struct Polls {
    state: State,
    storage: Storage,
    run: Run,
    sandbox: Sandbox,
    db_path: PathBuf,
    notifications: Arc<AtomicUsize>,
    _temp: tempfile::TempDir,
}

impl Polls {
    fn new() -> Result<Self> {
        let mut fixture = Fixture::new()?;
        let flow = fixture.flow()?;
        let mut run = fixture.run(Some(flow))?;
        run.status = "running".into();
        run.phase = "capturing".into();
        let sandbox = Sandbox::prepare(&fixture.files, &run)?;
        let db_path = fixture.store.transaction(|connection| {
            connection.busy_timeout(Duration::ZERO)?;
            connection.execute_batch(
                "CREATE TABLE capture_writes (value TEXT NOT NULL);
                 CREATE TRIGGER capture_insert AFTER INSERT ON entities
                 WHEN NEW.kind = 'validationRun'
                 BEGIN INSERT INTO capture_writes VALUES (NEW.value); END;
                 CREATE TRIGGER capture_update AFTER UPDATE ON entities
                 WHEN NEW.kind = 'validationRun'
                 BEGIN INSERT INTO capture_writes VALUES (NEW.value); END;",
            )?;
            Ok(PathBuf::from(
                connection.path().context("Missing fixture database path")?,
            ))
        })?;
        let store = Arc::new(Mutex::new(fixture.store));
        let files = Arc::new(fixture.files);
        let storage = Storage {
            store: store.clone(),
            files: files.clone(),
            project_id: None,
            draining: false,
            work_gate: Default::default(),
        };
        let notifications = Arc::new(AtomicUsize::new(0));
        let count = notifications.clone();
        Ok(Self {
            state: State {
                store,
                files,
                storage: Arc::new(|_| unreachable!()),
                enumerate: Arc::new(|| unreachable!()),
                resolve: Arc::new(|_| unreachable!()),
                changed: Arc::new(move || {
                    count.fetch_add(1, Ordering::Relaxed);
                }),
                stop: AtomicBool::new(false),
                active: Mutex::default(),
            },
            storage,
            run,
            sandbox,
            db_path,
            notifications,
            _temp: fixture._temp,
        })
    }

    fn record(&self, steps: usize, with_frame: bool) -> Result<()> {
        let evidence = if with_frame {
            image::RgbImage::from_pixel(64, 64, image::Rgb([12, 90, 210]))
                .save(self.sandbox.output.join("frame.png"))?;
            json!([{"file":"frame.png","point":"before:capture","start":0,"end":0.25,
                "references":[],"state":{"frame":1}}])
        } else {
            json!([])
        };
        fs::write(
            self.sandbox.output.join("record.json"),
            serde_json::to_vec(&json!({"completedSteps":steps,"evidence":evidence}))?,
        )?;
        Ok(())
    }

    fn poll(&mut self, policy: Option<&RunProgress>) -> Result<WriteOutcome> {
        visual::collect(&self.sandbox, &mut self.run)?;
        self.publish(policy)
    }

    fn publish(&self, policy: Option<&RunProgress>) -> Result<WriteOutcome> {
        let write = |run: &Run| save(&self.state, &self.storage, run);
        if let Some(policy) = policy {
            return policy.publish(&self.run, write);
        }
        // Old job callback wrote and notified on every successful poll.
        if self.run.status == "completed" && self.run.kind == "visual" {
            let mut comparing = self.run.clone();
            comparing.status = "running".into();
            comparing.phase = "comparing".into();
            write(&comparing)?;
        } else {
            write(&self.run)?;
        }
        Ok(WriteOutcome::Published)
    }

    fn writes(&self) -> Result<Vec<Value>> {
        let connection = Connection::open(&self.db_path)?;
        let mut statement =
            connection.prepare("SELECT value FROM capture_writes ORDER BY rowid")?;
        let rows = statement.query_map([], |row| row.get::<_, String>(0))?;
        rows.map(|row| Ok(serde_json::from_str(&row?)?)).collect()
    }

    fn lock_writes(&self) -> Result<Connection> {
        let lock = Connection::open(&self.db_path)?;
        lock.execute_batch("BEGIN IMMEDIATE")?;
        Ok(lock)
    }

    fn notified(&self) -> usize {
        self.notifications.load(Ordering::Relaxed)
    }
}

#[test]
fn stable_and_missing_records_skip_real_sqlite_writes_with_all_milestones_intact() -> Result<()> {
    for (policy, expected_writes) in [(None, 105), (Some(RunProgress::default()), 5)] {
        let policy = policy.as_ref();
        let mut fixture = Polls::new()?;
        fixture.publish(policy)?;
        for _ in 0..30 {
            fixture.poll(policy)?;
        }
        fixture.record(1, false)?;
        assert_eq!(fixture.poll(policy)?, WriteOutcome::Published);
        for _ in 0..30 {
            fixture.poll(policy)?;
        }
        fixture.record(1, true)?;
        assert_eq!(fixture.poll(policy)?, WriteOutcome::Published);
        let id = fixture.run.evidence[0].id.clone();
        for _ in 0..40 {
            fixture.poll(policy)?;
        }
        fixture.run.status = "completed".into();
        fixture.run.phase = "completed".into();
        fixture.publish(policy)?;
        save(&fixture.state, &fixture.storage, &fixture.run)?;
        let writes = fixture.writes()?;
        assert_eq!(writes.len(), expected_writes);
        assert_eq!(fixture.notified(), expected_writes);
        let mut milestones: Vec<Value> = writes
            .iter()
            .map(|run| {
                json!([
                    run["status"],
                    run["phase"],
                    run["completedSteps"],
                    run["evidence"].as_array().unwrap().len()
                ])
            })
            .collect();
        milestones.dedup();
        assert_eq!(
            milestones,
            [
                json!(["running", "capturing", 0, 0]),
                json!(["running", "capturing", 1, 0]),
                json!(["running", "capturing", 1, 1]),
                json!(["running", "comparing", 1, 1]),
                json!(["completed", "completed", 1, 1]),
            ]
        );
        assert_eq!(writes.last().unwrap()["evidence"][0]["id"], id);
        println!("SQL writes/notifications (100 stable ticks): {expected_writes}");
    }
    Ok(())
}

#[test]
fn sqlite_lock_retries_the_same_observation_or_saves_latest_at_finish() -> Result<()> {
    let mut fixture = Polls::new()?;
    let progress = RunProgress::default();
    let policy = Some(&progress);
    let lock = fixture.lock_writes()?;
    assert_eq!(fixture.poll(policy)?, WriteOutcome::RetryNextPoll);
    assert!(fixture.writes()?.is_empty());
    drop(lock);
    assert_eq!(fixture.poll(policy)?, WriteOutcome::Published);
    fixture.record(1, true)?;
    let lock = fixture.lock_writes()?;
    assert_eq!(fixture.poll(policy)?, WriteOutcome::RetryNextPoll);
    let id = fixture.run.evidence[0].id.clone();
    assert_eq!(fixture.notified(), 1);
    assert_eq!(fixture.writes()?.last().unwrap()["completedSteps"], 0);
    drop(lock);
    assert_eq!(fixture.poll(policy)?, WriteOutcome::Published);
    assert_eq!(fixture.notified(), 2);
    assert_eq!(fixture.writes()?.last().unwrap()["evidence"][0]["id"], id);
    assert_eq!(fixture.poll(policy)?, WriteOutcome::Unchanged);

    fixture.record(2, true)?;
    let lock = fixture.lock_writes()?;
    assert_eq!(fixture.poll(policy)?, WriteOutcome::RetryNextPoll);
    drop(lock);
    fixture.run.status = "completed".into();
    fixture.run.phase = "completed".into();
    assert_eq!(fixture.publish(policy)?, WriteOutcome::Published);
    let writes = fixture.writes()?;
    assert_eq!(writes.len(), 3);
    assert_eq!(fixture.notified(), 3);
    assert_eq!(writes.last().unwrap()["phase"], "comparing");
    assert_eq!(writes.last().unwrap()["completedSteps"], 2);
    assert_eq!(writes.last().unwrap()["evidence"][0]["id"], id);
    Ok(())
}

#[test]
fn persistent_lock_is_not_hidden_and_other_lanes_are_not_deduplicated() -> Result<()> {
    let mut fixture = Polls::new()?;
    let progress = RunProgress::default();
    let policy = Some(&progress);
    let lock = fixture.lock_writes()?;
    assert_eq!(fixture.publish(policy)?, WriteOutcome::RetryNextPoll);
    assert!(is_contended(&fixture.publish(policy).unwrap_err()));
    assert_eq!(fixture.notified(), 0);
    drop(lock);
    fixture.run.status = "cancelled".into();
    fixture.run.phase = "cancelled".into();
    assert_eq!(fixture.publish(policy)?, WriteOutcome::Published);
    assert_eq!(fixture.writes()?.last().unwrap()["status"], "cancelled");
    fixture.run.kind = "objectPreview".into();
    fixture.run.status = "running".into();
    fixture.run.phase = "capturing".into();
    assert_eq!(fixture.publish(policy)?, WriteOutcome::Published);
    assert_eq!(fixture.publish(policy)?, WriteOutcome::Published);
    assert_eq!(fixture.notified(), 3);
    assert_eq!(fixture.writes()?.len(), 3);
    Ok(())
}
