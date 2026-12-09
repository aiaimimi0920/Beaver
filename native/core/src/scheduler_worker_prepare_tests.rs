use super::*;
use crate::{files::Files, store::Store};
use anyhow::{anyhow, Context as _, Result};
use std::sync::{atomic::AtomicUsize, Mutex};

struct Fixture {
    runtime: TaskRuntime,
    task: Value,
    directory: tempfile::TempDir,
}

impl Fixture {
    fn new() -> Result<Self> {
        let directory = tempfile::tempdir()?;
        let store = Store::open(directory.path())?;
        let files = Files::new(directory.path().into());
        let task = json!({
            "id":"fixture-task","projectId":"fixture-project","status":"running",
            "prompt":"fixture prompt","assetTask":false,"retainedBlenderPort":1234,
            "baseline":{"assets/scene.dat":"a".repeat(64)}
        });
        store.put("task", "fixture-task", &task)?;
        Ok(Self {
            runtime: TaskRuntime::host(Arc::new(Mutex::new(store)), Arc::new(files)),
            task,
            directory,
        })
    }

    async fn execute(
        &self,
        factory: RuntimeFactory,
        cancelled: Arc<AtomicBool>,
    ) -> (String, Outcome) {
        let (_sender, controls) = mpsc::channel(1);
        execute(
            self.task.clone(),
            self.runtime.clone(),
            factory,
            Sessions::default(),
            cancelled,
            controls,
            Arc::new(|| {}),
        )
        .await
    }

    fn check_unchanged(&self) -> Result<()> {
        let store = self.runtime.store();
        let db = store.lock().map_err(|_| anyhow!("fixture Store lock"))?;
        assert_eq!(
            db.get::<Value>("task", "fixture-task")?,
            Some(self.task.clone())
        );
        let peer = rusqlite::Connection::open(self.directory.path().join("beaver.sqlite"))?;
        let calls: i64 = peer.query_row("SELECT count(*) FROM calls", [], |row| row.get(0))?;
        assert_eq!(
            calls, 0,
            "must not enter real execution or write call records"
        );
        Ok(())
    }
}

fn inert_launch() -> Launch {
    Launch {
        external: None,
        command: None,
        model: "fixture".into(),
        prompt: String::new(),
        ask_user_tool: Value::Null,
        secrets: Vec::new(),
        max_minutes: 0,
        blender: None,
        godot: None,
    }
}

#[tokio::test]
async fn normal_factory_uses_owned_task_without_copying_the_baseline() -> Result<()> {
    let fixture = Fixture::new()?;
    let task = fixture.task.clone();
    let original = task["baseline"]["assets/scene.dat"]
        .as_str()
        .context("fixture hash")?
        .as_ptr() as usize;
    let observed = Arc::new(AtomicUsize::new(0));
    let inside = observed.clone();
    let expected = fixture.task.clone();
    let factory: RuntimeFactory = Arc::new(move |input, _| {
        assert_eq!(input, &expected);
        let borrowed = input["baseline"]["assets/scene.dat"]
            .as_str()
            .ok_or("missing fixture hash")?;
        inside.store(borrowed.as_ptr() as usize, Ordering::SeqCst);
        Ok(inert_launch())
    });
    let (returned, launch) = prepare_launch(task, fixture.runtime.clone(), factory, None)
        .await
        .map_err(anyhow::Error::msg)?;
    assert_eq!(observed.load(Ordering::SeqCst), original);
    assert_eq!(returned, fixture.task);
    assert_eq!(launch.model, "fixture");
    fixture.check_unchanged()
}

#[tokio::test]
async fn retained_blender_values_are_visible_only_during_factory_preparation() -> Result<()> {
    let fixture = Fixture::new()?;
    let mut expected = fixture.task.clone();
    expected["retainedBlenderPort"] = json!(4321);
    expected["assetTask"] = json!(true);
    let factory: RuntimeFactory = Arc::new(move |input, _| {
        assert_eq!(input, &expected);
        Ok(inert_launch())
    });
    let (task, _) = prepare_launch(
        fixture.task.clone(),
        fixture.runtime.clone(),
        factory,
        Some(4321),
    )
    .await
    .map_err(anyhow::Error::msg)?;
    assert_eq!(task, fixture.task);
    fixture.check_unchanged()
}

#[tokio::test]
async fn factory_refusal_and_join_failure_keep_task_identity_without_poisoning_next_work(
) -> Result<()> {
    let fixture = Fixture::new()?;
    let failures: [(RuntimeFactory, &str); 2] = [
        (
            Arc::new(|_, _| Err("fixture factory refused".into())),
            "fixture factory refused",
        ),
        (
            Arc::new(|_, _| panic!("synthetic preparation failure")),
            "任务环境准备异常",
        ),
    ];
    for (factory, expected) in failures {
        assert_eq!(
            fixture
                .execute(factory, Arc::new(AtomicBool::new(false)))
                .await,
            ("fixture-task".into(), Outcome::Failed(expected.into())),
        );
    }
    let next: RuntimeFactory = Arc::new(|_, _| Err("later preparation still ran".into()));
    assert_eq!(
        fixture
            .execute(next, Arc::new(AtomicBool::new(false)))
            .await,
        (
            "fixture-task".into(),
            Outcome::Failed("later preparation still ran".into())
        ),
    );
    fixture.check_unchanged()
}

#[tokio::test]
async fn cancellation_after_blocking_factory_still_prevents_entering_execution() -> Result<()> {
    let fixture = Fixture::new()?;
    let cancelled = Arc::new(AtomicBool::new(false));
    let stop = cancelled.clone();
    let missing = fixture.directory.path().join("must-not-start.exe");
    assert!(!missing.exists());
    let factory: RuntimeFactory = Arc::new(move |_, _| {
        stop.store(true, Ordering::SeqCst);
        let mut launch = inert_launch();
        launch.command = Some(tokio::process::Command::new(&missing));
        Ok(launch)
    });
    assert_eq!(
        fixture.execute(factory, cancelled).await,
        ("fixture-task".into(), Outcome::Interrupted),
    );
    fixture.check_unchanged()
}
