use super::*;
use crate::{
    asset_work::Attempt,
    asset_work_contract::Definition,
    asset_work_inputs::{self, Declaration, Role},
    project_storage::ProjectStore,
};
use std::fs;

struct Fixture {
    _temp: tempfile::TempDir,
    store: Arc<Mutex<Store>>,
    files: Arc<Files>,
    workspace: PathBuf,
    state: asset_task::State,
    original: Vec<Captured>,
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let root = temp.path().join("project");
        fs::create_dir(&root)?;
        fs::write(root.join("project.godot"), "config_version=5\n")?;
        let runtime = ProjectStore::initialize(&root, "project")?.into_runtime();
        let files = runtime.files();
        let store = runtime.store();
        let workspace = files.workspace("task")?;
        fs::create_dir(&workspace)?;
        fs::write(workspace.join("model.blend"), b"older model")?;
        fs::write(workspace.join("library.txt"), b"immutable dependency")?;
        let inputs = [
            Declaration {
                path: "model.blend".into(),
                role: Role::Source,
                expected_sha256: None,
            },
            Declaration {
                path: "library.txt".into(),
                role: Role::Dependency,
                expected_sha256: None,
            },
        ];
        let original = asset_work_inputs::capture(&files, &workspace, &inputs)?;
        fs::write(workspace.join("model.blend"), b"newer model")?;
        let latest = asset_work_inputs::capture(&files, &workspace, &inputs)?;
        let task = json!({"id":"task", "projectId":"project", "status":"running",
            "threadId":"thread", "turnId":"turn", "workspace":files.workspace_location("task")?});
        let db = store.lock().unwrap();
        let mut state = asset_task::enable(&db, &task)?;
        state.revision = 4;
        state.session_id = Some("session".into());
        state.checkpoint = Some("approved.blend".into());
        for (id, manifest) in [("first", original.clone()), ("latest", latest)] {
            state.work.attempts.push(Attempt {
                id: id.into(),
                subtask_id: "surface".into(),
                stage_id: "model".into(),
                definition: Definition {
                    title: "Surface".into(),
                    goal: "Retain checked material".into(),
                    acceptance: "Match preview".into(),
                },
                status: if id == "first" {
                    "completed"
                } else {
                    "running"
                }
                .into(),
                thread_id: "thread".into(),
                turn_id: "turn".into(),
                session_id: state.session_id.clone(),
                checkpoint: state.checkpoint.clone(),
                end_checkpoint: None,
                asset_revision: 4,
                input_candidates: Vec::new(),
                input_files: Some(manifest),
                inputs: json!({"scope":"reviewed surface"}),
                outputs: json!({"details":"辨认实际来源"}),
                tools: Vec::new(),
                summary: "Prepared surface".into(),
                recovery_note: String::new(),
                started_at: "2026-12-01T01:00:00Z".into(),
                ended_at: None,
            });
        }
        asset_task::save(&db, &state)?;
        let candidate = Candidate {
            id: "candidate".into(),
            task_id: "task".into(),
            stage_id: "model".into(),
            template_id: "template".into(),
            template_version: 1,
            input_candidates: Vec::new(),
            attempt_ids: vec!["first".into(), "latest".into()],
            files: artifacts::capture(&files, &workspace, &["model.blend".into()])?,
            summary: "Synthetic checked model".into(),
            thread_id: "thread".into(),
            turn_id: "turn".into(),
            session_id: state.session_id.clone(),
            created_at: "2026-12-01T01:10:00Z".into(),
        };
        db.put(&artifacts::kind("task"), &candidate.id, &candidate)?;
        drop(db);
        Ok(Self {
            _temp: temp,
            store,
            files,
            workspace,
            state,
            original,
        })
    }

    fn prepare(&self, job: Job) -> Result<(Prepared, Operation)> {
        let operation = Operation {
            id: "operation".into(),
            task_id: "task".into(),
            request_id: "request".into(),
            job,
            source: "owner".into(),
            thread_id: None,
            turn_id: None,
            status: "running".into(),
            created_at: "2026-12-01T01:00:00Z".into(),
            ended_at: None,
            result: None,
            error: None,
        };
        let db = self.store.lock().unwrap();
        let prepared = prepare(&db, &self.files, "task", &operation.job, None)?;
        db.put(operations::KIND, &operation.id, &operation)?;
        Ok((prepared, operation))
    }

    fn execute(&self, prepared: Prepared, op: &Operation) -> Result<Operation> {
        execute(
            self.store.clone(),
            self.files.clone(),
            op,
            prepared,
            &AtomicBool::new(false),
        )?;
        operations::get(&self.store.lock().unwrap(), "task", &op.id)
    }
}

#[test]
fn prepared_input_export_preserves_exact_manifest_and_freshness() -> Result<()> {
    let f = Fixture::new()?;
    let mut changed = f.state.clone();
    for expected in ["succeeded", "stale"] {
        let (prepared, op) = f.prepare(Job::InputExport {
            attempt_id: "first".into(),
        })?;
        if expected == "stale" {
            changed.revision += 1;
            changed.work.attempts[0].input_files = changed.work.attempts[1].input_files.clone();
            asset_task::save(&f.store.lock().unwrap(), &changed)?;
        }
        let saved = f.execute(prepared, &op)?;
        assert_eq!(saved.status, expected);
        let result = saved.result.context("Missing operation result")?;
        assert_eq!(result["context"]["attemptId"], "latest");
        assert_eq!(result["context"]["sessionId"], "session");
        assert_eq!(result["value"]["manifest"], json!(f.original));
        assert_eq!(result["value"]["attemptId"], "first");
        let path = Path::new(result["value"]["path"].as_str().unwrap());
        assert!(path.starts_with(fs::canonicalize(f.files.delivery_exports()?)?));
        assert_eq!(fs::read(path.join("model.blend"))?, b"older model");
        assert_eq!(fs::read(path.join("library.txt"))?, b"immutable dependency");
        assert_eq!(fs::read(f.workspace.join("model.blend"))?, b"newer model");
        assert_eq!(
            serde_json::to_vec(&asset_task::get(&f.store.lock().unwrap(), "task")?)?,
            serde_json::to_vec(&changed)?
        );
    }
    Ok(())
}

#[test]
fn prepared_check_never_publishes_on_stale_or_unreadable_current_state() -> Result<()> {
    let f = Fixture::new()?;
    let pending = json!({"passed":false,"status":"running"});
    f.store
        .lock()
        .unwrap()
        .put("framework-check/task", "candidate", &pending)?;
    let (prepared, op) = f.prepare(Job::Check {
        candidate_id: "candidate".into(),
    })?;
    let mut changed = f.state.clone();
    changed.session_id = Some("new-session".into());
    asset_task::save(&f.store.lock().unwrap(), &changed)?;
    let saved = f.execute(prepared, &op)?;
    assert_eq!(saved.status, "stale");
    assert_eq!(saved.result.unwrap()["value"]["passed"], true);

    let (prepared, op) = f.prepare(Job::Check {
        candidate_id: "candidate".into(),
    })?;
    let mut unreadable = json!(&changed);
    unreadable["work"]["attempts"][1]["definition"]["title"] = json!(false);
    f.store
        .lock()
        .unwrap()
        .put("asset-task", "task", &unreadable)?;
    assert!(format!(
        "{:#}",
        f.execute(prepared, &op)
            .err()
            .context("Invalid state was accepted")?
    )
    .contains("invalid stored entity JSON"));
    let db = f.store.lock().unwrap();
    let current = operations::get(&db, "task", &op.id)?;
    assert_eq!(current.status, "running");
    assert!(current.result.is_none());
    assert_eq!(
        db.get::<Value>("framework-check/task", "candidate")?,
        Some(pending)
    );
    Ok(())
}
