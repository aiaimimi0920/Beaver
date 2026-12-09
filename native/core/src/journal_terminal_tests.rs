use super::*;
use std::fs;

struct Fixture {
    store: Store,
    files: Files,
    project: PathBuf,
    operation: FileOperation,
    _temp: tempfile::TempDir,
}

impl Fixture {
    fn after_write() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let project = temp.path().join("project");
        let data = temp.path().join("data");
        fs::create_dir(&project)?;
        fs::write(project.join("scene.md"), "original")?;
        let files = Files::new(data.clone());
        let before = files.capture(&project)?;
        fs::write(project.join("scene.md"), "approved")?;
        let after = files.capture(&project)?;
        let store = Store::open(&data)?;
        store.put("project", "p", &json!({"id":"p","path":project}))?;
        let task = json!({
            "id":"t","projectId":"p","status":"running","baseline":before,
            "direction":"latest choice","extension":{"a":[null,0.25,"多行\r\n"],"z":false}
        });
        store.put("task", "t", &task)?;
        let mut task_after = task;
        task_after["direction"] = json!("older prepared choice");
        task_after["status"] = json!("completed");
        let operation = FileOperation {
            id: "operation-a".into(),
            project_id: "p".into(),
            task_id: "t".into(),
            kind: OperationKind::Merge,
            state: OperationState::Applying,
            changes: Files::changes(&before, &after),
            task_after,
        };
        store.put("operation", &operation.id, &operation)?;
        Ok(Self {
            store,
            files,
            project,
            operation,
            _temp: temp,
        })
    }

    fn contents(&self) -> Result<String> {
        Ok(fs::read_to_string(self.project.join("scene.md"))?)
    }

    fn row(&mut self, kind: &str, id: &str) -> Result<String> {
        self.store.transaction(|db| {
            Ok(db.query_row(
                "SELECT value FROM entities WHERE kind=? AND id=?",
                params![kind, id],
                |row| row.get(0),
            )?)
        })
    }

    fn refuse(&mut self, state: OperationState) -> Result<()> {
        let sql = match state {
            OperationState::Complete => "complete",
            OperationState::Aborted => "aborted",
            _ => unreachable!("terminal-only fixture"),
        };
        self.store.transaction(|db| {
            db.execute_batch(&format!(
                "CREATE TRIGGER refuse_terminal BEFORE UPDATE ON entities
                 WHEN NEW.kind='operation' AND json_extract(NEW.value,'$.state')='{sql}'
                 BEGIN SELECT RAISE(ABORT,'fixture rejects terminal state'); END;"
            ))?;
            Ok(())
        })
    }

    fn allow(&mut self) -> Result<()> {
        self.store.transaction(|db| {
            db.execute_batch("DROP TRIGGER refuse_terminal;")?;
            Ok(())
        })
    }
}

#[test]
fn terminal_commit_preserves_payload_and_rolls_back_if_sqlite_rejects_it() -> Result<()> {
    let mut f = Fixture::after_write()?;
    let operation_id = f.operation.id.clone();
    let before_operation = f.row("operation", &operation_id)?;
    let before_task = f.row("task", "t")?;
    f.refuse(OperationState::Complete)?;
    let error = Journal::new(&mut f.store, &f.files)
        .commit(&mut f.operation)
        .unwrap_err();
    assert_eq!(error.to_string(), "fixture rejects terminal state");
    assert_eq!(f.operation.state, OperationState::Applying);
    assert_eq!(f.row("operation", &operation_id)?, before_operation);
    assert_eq!(f.row("task", "t")?, before_task);
    f.allow()?;

    let mut expected = f.operation.clone();
    expected.state = OperationState::Complete;
    expected.task_after["direction"] = json!("latest choice");
    Journal::new(&mut f.store, &f.files).commit(&mut f.operation)?;
    assert_eq!(f.operation.state, OperationState::Complete);
    assert_eq!(
        f.row("operation", &operation_id)?,
        serde_json::to_value(&expected)?.to_string()
    );
    assert_eq!(f.row("task", "t")?, expected.task_after.to_string());
    assert_eq!(f.contents()?, "approved");
    Ok(())
}

#[test]
fn terminal_abort_keeps_recovery_durable_and_can_retry_after_sql_failure() -> Result<()> {
    let mut f = Fixture::after_write()?;
    let operation_id = f.operation.id.clone();
    let before_task = f.row("task", "t")?;
    f.refuse(OperationState::Aborted)?;
    let error = Journal::new(&mut f.store, &f.files)
        .abort(&mut f.operation)
        .unwrap_err();
    assert_eq!(error.to_string(), "fixture rejects terminal state");
    assert_eq!(f.operation.state, OperationState::Aborting);
    assert_eq!(f.row("task", "t")?, before_task);
    let recovered: FileOperation = f.store.get("operation", &operation_id)?.unwrap();
    assert_eq!(recovered.state, OperationState::Aborting);
    assert_eq!(f.contents()?, "original");

    f.allow()?;
    let mut expected = recovered.clone();
    expected.state = OperationState::Aborted;
    Journal::new(&mut f.store, &f.files).recover()?;
    let task: Value = f.store.get("task", "t")?.unwrap();
    assert_eq!(task["status"], "conflict");
    assert_eq!(task["direction"], "latest choice");
    assert_eq!(
        f.row("operation", &operation_id)?,
        serde_json::to_value(&expected)?.to_string()
    );
    assert_eq!(f.contents()?, "original");
    assert!(f.store.events("t")?.iter().any(|e| e.kind == "recovery"));
    Ok(())
}
