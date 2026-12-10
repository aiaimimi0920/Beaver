use super::{
    manifest::{check_manifest_size, read_manifest_bytes},
    model::Run,
    repository, requests,
};
use crate::{
    files::{safe_path, Files},
    store::Store,
};
use anyhow::{Context, Result};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{io::ErrorKind, path::Path};

fn watch(store: &Store, project: &str) -> Result<String> {
    let record = repository::project(store, project)?;
    let root = Path::new(record["path"].as_str().context("Missing project path")?);
    let manifest = match read_manifest_bytes(&safe_path(root, "beaver.validation.json")?) {
        Ok(bytes) => {
            check_manifest_size(&bytes)?;
            Some(format!("{:x}", Sha256::digest(bytes)))
        }
        Err(error) if error.kind() == ErrorKind::NotFound => None,
        Err(error) => return Err(error.into()),
    };
    repository::digest(&json!([manifest, repository::flows(store, project)?]))
}

pub fn refresh(store: &mut Store, files: &Files, coverage: &mut Value) -> Result<()> {
    let id = coverage["taskId"]
        .as_str()
        .context("Missing coverage task")?
        .to_owned();
    if coverage["status"] == "queued" {
        let ids: Vec<String> = serde_json::from_value(coverage["runIds"].clone())?;
        let runs: Vec<Run> = ids
            .iter()
            .map(|id| repository::get(store, "validationRun", id))
            .collect::<Result<_>>()?;
        if runs
            .iter()
            .any(|run| ["queued", "running"].contains(&run.status.as_str()))
        {
            return Ok(());
        }
        let complete = !runs.is_empty() && runs.iter().all(|run| run.status == "completed");
        coverage["status"] = json!(if complete { "completed" } else { "failed" });
        coverage["reason"] = if complete {
            Value::Null
        } else {
            json!("画面流程未全部完成，请查看运行记录并重跑")
        };
        return Ok(());
    }
    if !["pending", "missing", "retired"].contains(&coverage["status"].as_str().unwrap_or("")) {
        return Ok(());
    }
    let project = coverage["projectId"]
        .as_str()
        .context("Missing coverage project")?
        .to_owned();
    let task: Value = repository::get(store, "task", &id)?;
    anyhow::ensure!(
        task["projectId"] == project,
        "Coverage belongs to another project"
    );
    if task["status"] != "completed" || task["accepted"] != true {
        return Ok(());
    }
    let signature = watch(store, &project)?;
    if coverage["status"] != "pending" && coverage["watchSignature"] == signature {
        return Ok(());
    }
    let snapshot = repository::snapshot(store, files, &project)?;
    repository::import_manifest(store, files, &project, &snapshot)?;
    coverage["watchSignature"] = json!(watch(store, &project)?);
    let linked: Vec<_> = repository::flows(store, &project)?
        .into_iter()
        .filter(|flow| flow.definition.task_ids.contains(&id))
        .collect();
    coverage["flowIds"] = json!(linked.iter().map(|flow| &flow.id).collect::<Vec<_>>());
    if linked.is_empty() {
        coverage["status"] = json!("missing");
        coverage["reason"] = json!("缺少可运行流程：请登记与此任务关联的画面流程");
        return Ok(());
    }
    let active: Vec<_> = linked
        .iter()
        .filter(|flow| flow.definition.retired_reason.is_empty())
        .collect();
    if active.is_empty() {
        coverage["status"] = json!("retired");
        coverage["reason"] = json!(linked
            .iter()
            .map(|flow| flow.definition.retired_reason.as_str())
            .collect::<Vec<_>>()
            .join("; "));
        return Ok(());
    }
    let mut batch = repository::build_managed_batch(
        store,
        &project,
        snapshot,
        active.into_iter().cloned().map(Some),
        Some(id.clone()),
    )?;
    coverage["status"] = json!("queued");
    coverage["reason"] = Value::Null;
    coverage["runIds"] = json!(batch.ids);
    batch
        .records
        .push(("validationCoverage", id, coverage.clone()));
    requests::commit(store, batch.records)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::validation::model::Baseline;
    use std::fs;

    #[test]
    fn linked_coverage_batch_keeps_each_run_frozen_and_atomic() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path().join("project");
        let data = temp.path().join("state");
        fs::create_dir(&root)?;
        fs::write(root.join("project.godot"), "config_version=5\n")?;
        fs::write(root.join("fixture.gd"), "extends Node\n")?;
        let mut store = Store::open(&data)?;
        let files = Files::new(temp.path().join("blobs"));
        for id in ["p", "outside"] {
            store.put("project", id, &json!({"id":id,"path":root}))?;
        }
        store.put(
            "task",
            "t",
            &json!({"projectId":"p","status":"completed","accepted":true}),
        )?;
        for (scope, key, linked, retired) in [
            ("p", "scene", true, ""),
            ("p", "menu", true, ""),
            ("p", "retired", true, "old"),
            ("p", "unlinked", false, ""),
            ("outside", "outside", true, ""),
        ] {
            let definition = serde_json::from_value(json!({
                "key":key,"name":key,"category":"feature","purpose":"Cover the accepted task",
                "taskIds": if linked { vec!["t"] } else { vec![] },
                "retiredReason":retired,
                "steps":[{"id":"here","kind":"capture"}],
            }))?;
            repository::save_flow(&mut store, scope, definition, 0)?;
        }
        let expected: Vec<_> = repository::flows(&store, "p")?
            .into_iter()
            .filter(|flow| {
                flow.definition.task_ids.contains(&"t".into())
                    && flow.definition.retired_reason.is_empty()
            })
            .collect();
        assert_eq!(expected.len(), 2);
        let snapshot = files.capture(&root)?;
        let snapshot_id = repository::digest(&snapshot)?;
        let baseline = Baseline {
            id: "fixture-baseline".into(),
            project_id: "p".into(),
            flow_id: expected[0].id.clone(),
            signature: expected[0].definition.signature()?,
            run_id: "prior-run".into(),
            snapshot_id: snapshot_id.clone(),
            evidence_ids: vec![],
            confirmed_at: "2026-01-01T00:00:00Z".into(),
            source: "manual".into(),
            previous_id: None,
        };
        store.put("validationBaseline", &baseline.id, &baseline)?;
        let sql = rusqlite::Connection::open(data.join("beaver.sqlite"))?;
        sql.execute_batch(&format!(
            "CREATE TRIGGER reject_fixture_second BEFORE INSERT ON entities
             WHEN NEW.kind='validationRun' AND json_extract(NEW.value,'$.flow.id')='{}'
             BEGIN SELECT RAISE(ABORT,'fixture second coverage row rejected'); END;",
            expected[1].id
        ))?;
        let pending = json!({"taskId":"t","projectId":"p","status":"pending"});
        let mut failed = pending.clone();
        let error = refresh(&mut store, &files, &mut failed).unwrap_err();
        assert!(error
            .to_string()
            .contains("fixture second coverage row rejected"));
        assert!(store.list::<Run>("validationRun")?.is_empty());
        assert!(store.get::<Value>("validationCoverage", "t")?.is_none());
        sql.execute_batch("DROP TRIGGER reject_fixture_second;")?;

        let mut cover = pending;
        refresh(&mut store, &files, &mut cover)?;
        assert_eq!(
            store.get::<Value>("validationCoverage", "t")?,
            Some(cover.clone())
        );
        assert_eq!(cover["status"], "queued");
        let ids = cover["runIds"]
            .as_array()
            .context("Missing linked run IDs")?;
        assert_eq!(ids.len(), expected.len());
        fs::write(root.join("fixture.gd"), "extends Node2D\n")?;
        assert_ne!(files.capture(&root)?, snapshot);
        for (index, (id, flow)) in ids.iter().zip(&expected).enumerate() {
            let run: Run = repository::get(&store, "validationRun", id.as_str().unwrap())?;
            assert_eq!(run.flow.as_ref().unwrap().id, flow.id);
            assert_eq!(run.snapshot, snapshot);
            assert_eq!(run.snapshot_id, snapshot_id);
            assert_eq!(
                run.baseline_id.as_deref(),
                (index == 0).then_some(baseline.id.as_str())
            );
            assert!(run.managed && run.task_id.as_deref() == Some("t") && run.release_id.is_none());
        }
        Ok(())
    }
}
