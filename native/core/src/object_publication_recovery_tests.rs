use super::{publication_fixture::*, run_fixture};
use crate::{
    object_catalog_test_fixture::Fixture, object_run_preparation, object_tasks,
    project_storage::ProjectStore,
};
use anyhow::{Context, Result};
use std::fs;

#[test]
fn publication_reopens_each_file_boundary_and_commits_once() -> Result<()> {
    for point in ["prepared", "applied:a.txt", "beforeCommit"] {
        let f = fixture()?;
        let request = multiple_files(&f)?;
        let object = f.object("hero")?;
        let snapshot = object_tasks::snapshot(&f.runtime, "project-1")?;
        let queue = object_tasks::queue(&f.runtime, "project-1")?;
        let pending = fail_at(&f, &request, point)?;
        assert_eq!(pending.state, State::Applying);
        assert!(pending
            .error
            .as_deref()
            .unwrap()
            .contains("simulated host loss"));
        assert_eq!(f.object("hero")?, object);
        assert_eq!(object_tasks::snapshot(&f.runtime, "project-1")?, snapshot);
        assert_eq!(object_tasks::queue(&f.runtime, "project-1")?, queue);
        let Fixture { runtime, temp } = f;
        drop(runtime);
        let runtime = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
        assert_eq!(
            publication::list(&runtime, "project-1", "head")?,
            vec![pending]
        );
        assert_eq!(object_tasks::snapshot(&runtime, "project-1")?, snapshot);
        assert!(object_run_preparation::claim_next(&runtime, "project-1", "restart")?.is_none());
        let published = publication::publish(&runtime, &request)?;
        assert_eq!(published.state, State::Published);
        assert_eq!(publication::publish(&runtime, &request)?, published);
        assert_eq!(
            runtime
                .store()
                .lock()
                .unwrap()
                .list::<serde_json::Value>("object_version")?
                .len(),
            1
        );
        assert_eq!(fs::read_to_string(temp.path().join("a.txt"))?, "first");
        assert_eq!(fs::read_to_string(temp.path().join("z.txt"))?, "last");
    }
    Ok(())
}

#[test]
fn publication_retry_rechecks_same_size_changed_blob_before_any_file_write() -> Result<()> {
    let f = fixture()?;
    let request = multiple_files(&f)?;
    let before = f.object("hero")?;
    let pending = fail_at(&f, &request, "prepared")?;
    assert_eq!(pending.state, State::Applying);
    let hash = pending
        .preview
        .paths
        .iter()
        .find(|change| change.path == "z.txt")
        .and_then(|change| change.after.as_deref())
        .context("fixture output blob missing")?;
    let blob = f.runtime.files().blob(hash)?;
    let expected = fs::read(&blob)?;
    fs::write(&blob, vec![b'X'; expected.len()])?;

    let rejected = publication::publish(&f.runtime, &request)?;
    assert_eq!(rejected.state, State::Applying);
    assert!(rejected
        .error
        .unwrap_or_default()
        .contains("OBJECT_PUBLICATION_BLOB_CHANGED"));
    assert_eq!(f.object("hero")?, before);
    assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
    assert_eq!(f.count("object_publication")?, 1);
    assert!(!f.temp.path().join("a.txt").exists());
    assert!(!f.temp.path().join("z.txt").exists());

    fs::write(&blob, expected)?;
    let completed = publication::publish(&f.runtime, &request)?;
    assert_eq!(completed.state, State::Published);
    assert_eq!(fs::read_to_string(f.temp.path().join("a.txt"))?, "first");
    assert_eq!(fs::read_to_string(f.temp.path().join("z.txt"))?, "last");
    assert_eq!(publication::publish(&f.runtime, &request)?, completed);
    Ok(())
}

#[test]
fn publication_requires_retained_input_checkpoint_after_review_and_on_retry() -> Result<()> {
    const ISSUE: &str = "OBJECT_PUBLICATION_INPUT_CHECKPOINT_UNAVAILABLE: hero.gd";
    for boundary in ["after-review", "pending-retry", "before-commit"] {
        let f = fixture()?;
        let request = ready(&f)?;
        let attempt = attempts(&f, "head")?
            .into_iter()
            .find(|value| value.id == request.target.attempt_id)
            .context("final attempt missing")?;
        let input = attempt
            .input
            .get("hero.gd")
            .context("prior fine output missing")?;
        assert_ne!(attempt.output.as_ref().unwrap().get("hero.gd"), Some(input));
        let blob = f.runtime.files().blob(input)?;
        let bytes = fs::read(&blob)?;
        let object = f.object("hero")?;

        if boundary == "before-commit" {
            let pending = publication::execute_with(&f.runtime, &request, |step| {
                if step == "beforeCommit" {
                    fs::remove_file(&blob)?;
                }
                Ok(())
            })?;
            assert_eq!(pending.state, State::Applying);
            assert!(pending.error.unwrap_or_default().contains(ISSUE));
        } else {
            if boundary == "pending-retry" {
                assert_eq!(fail_at(&f, &request, "prepared")?.state, State::Applying);
            }
            fs::remove_file(&blob)?;
        }

        if boundary == "after-review" {
            assert!(publication::preview(&f.runtime, &review(&request))
                .unwrap_err()
                .to_string()
                .contains(ISSUE));
            assert!(publication::publish(&f.runtime, &request)
                .unwrap_err()
                .to_string()
                .contains(ISSUE));
            assert_eq!(f.count("object_publication")?, 0);
        } else {
            let pending = publication::publish(&f.runtime, &request)?;
            assert_eq!(pending.state, State::Applying);
            assert!(pending.error.unwrap_or_default().contains(ISSUE));
            assert_eq!(f.count("object_publication")?, 1);
        }
        assert_eq!(f.object("hero")?, object);
        assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
        assert_eq!(
            f.temp.path().join("hero.gd").exists(),
            boundary == "before-commit"
        );

        fs::write(&blob, bytes)?;
        let published = publication::publish(&f.runtime, &request)?;
        assert_eq!(published.state, State::Published);
        fs::remove_file(&blob)?;
        // A historical receipt remains readable. Only pending acceptance requires fresh bytes.
        assert_eq!(publication::publish(&f.runtime, &request)?, published);
    }
    Ok(())
}

#[test]
fn publication_abort_preserves_external_edits_and_never_owns_untouched_matching_files() -> Result<()>
{
    let f = fixture()?;
    let request = multiple_files(&f)?;
    fail_at(&f, &request, "applied:a.txt")?;
    fs::write(f.temp.path().join("a.txt"), "external")?;
    fs::write(f.temp.path().join("z.txt"), "last")?;
    let retry = publication::publish(&f.runtime, &request)?;
    assert_eq!(retry.state, State::Applying);
    assert!(retry.error.unwrap().contains("FILE_DRIFT"));
    let aborted = publication::abort(&f.runtime, "project-1", "publish")?;
    assert_eq!(aborted.state, State::Aborted);
    assert!(aborted
        .error
        .as_deref()
        .unwrap()
        .contains("EXTERNAL_CHANGES_RETAINED: a.txt"));
    assert_eq!(fs::read_to_string(f.temp.path().join("a.txt"))?, "external");
    assert_eq!(fs::read_to_string(f.temp.path().join("z.txt"))?, "last");
    assert!(!f.temp.path().join("hero.gd").exists());
    assert_eq!(
        publication::abort(&f.runtime, "project-1", "publish")?,
        aborted
    );
    assert_eq!(publication::publish(&f.runtime, &request)?, aborted);
    assert_eq!(task_record(&f, "head")?.status, "awaitingAcceptance");
    assert!(object_run_preparation::claim_next(&f.runtime, "project-1", "next")?.is_none());
    assert!(attempts(&f, "head")?.iter().all(|a| a.output.is_some()));
    Ok(())
}

#[test]
fn publication_abort_restores_the_accepted_head_and_keeps_frozen_candidate() -> Result<()> {
    let f = fixture()?;
    let version = run_fixture::capture(&f, "hero", "old", "old accepted content", vec![])?;
    run_fixture::accept(&f, "hero", &version)?;
    let object = f.object("hero")?;
    let mut request = ready(&f)?;
    request.confirm_replacement = true;
    let pending = fail_at(&f, &request, "beforeCommit")?;
    assert_eq!(pending.state, State::Applying);
    assert!(!f.temp.path().join("hero.tscn").exists());
    assert!(f.temp.path().join("hero.gd").exists());
    assert_eq!(f.object("hero")?, object);
    let Fixture { runtime, temp } = f;
    drop(runtime);
    let runtime = ProjectStore::open(temp.path(), "project-1")?.into_runtime();
    let aborted = publication::abort(&runtime, "project-1", "publish")?;
    assert_eq!(aborted.state, State::Aborted);
    assert!(aborted.error.is_none());
    assert_eq!(
        fs::read_to_string(temp.path().join("hero.tscn"))?,
        "old accepted content"
    );
    assert!(!temp.path().join("hero.gd").exists());
    assert_eq!(
        crate::object_run_recovery::candidate::list(
            &runtime,
            "project-1",
            &request.target.attempt_id
        )?
        .len(),
        1
    );
    assert_eq!(
        publication::publish(
            &runtime,
            &Request {
                request_id: "publish-again".into(),
                ..request
            }
        )?
        .state,
        State::Published
    );
    Ok(())
}

#[test]
fn publication_failed_sql_commit_retains_pending_header_and_retry_identity() -> Result<()> {
    let f = fixture()?;
    let request = multiple_files(&f)?;
    let object_before = f.object("hero")?;
    let plan_before = object_tasks::snapshot(&f.runtime, "project-1")?;
    let queue_before = object_tasks::queue(&f.runtime, "project-1")?;
    let versions_before = f.count("object_version")?;
    let key = crate::framework_checks::digest(&(&request.project_id, &request.request_id))?;
    let read_receipt = |store: &crate::store::Store| -> Result<String> {
        Ok(store.connection.query_row(
            "SELECT value FROM entities WHERE kind='object_publication' AND id=?",
            [&key],
            |row| row.get(0),
        )?)
    };
    {
        let handle = f.runtime.store();
        let store = handle.lock().unwrap();
        store.connection.execute_batch(
            "PRAGMA foreign_keys=ON;
             CREATE TABLE publication_probe_parent(id INTEGER PRIMARY KEY);
             CREATE TABLE publication_probe_child(parent INTEGER NOT NULL
                 REFERENCES publication_probe_parent(id) DEFERRABLE INITIALLY DEFERRED);
             CREATE TRIGGER publication_probe_fail AFTER INSERT ON entities
             WHEN NEW.kind='object_version'
             BEGIN INSERT INTO publication_probe_child(parent) VALUES(1); END;",
        )?;
    }
    let pending = publication::publish(&f.runtime, &request)?;
    assert_eq!(pending.state, State::Applying);
    assert!(pending.result.is_none());
    assert!(
        pending
            .error
            .as_deref()
            .is_some_and(|text| text.contains("FOREIGN KEY constraint failed")),
        "{pending:?}"
    );
    assert_eq!(
        publication::list(&f.runtime, "project-1", &request.target.task_id)?,
        vec![pending.clone()]
    );
    assert_eq!(f.object("hero")?, object_before);
    assert_eq!(
        object_tasks::snapshot(&f.runtime, "project-1")?,
        plan_before
    );
    assert_eq!(object_tasks::queue(&f.runtime, "project-1")?, queue_before);
    assert_eq!(f.count("object_version")?, versions_before);
    assert_eq!(fs::read(f.temp.path().join("a.txt"))?, b"first");
    assert_eq!(fs::read(f.temp.path().join("z.txt"))?, b"last");

    {
        let handle = f.runtime.store();
        let store = handle.lock().unwrap();
        assert_eq!(
            store.connection.query_row(
                "SELECT count(*) FROM publication_probe_child",
                [],
                |row| row.get::<_, i64>(0)
            )?,
            0
        );
        let row: serde_json::Value = serde_json::from_str(&read_receipt(&store)?)?;
        assert_eq!(row["operation"], serde_json::to_value(&pending)?);
        let writes = row["writes"].as_array().unwrap();
        assert!(writes.iter().any(|path| path == "a.txt"));
        assert!(writes.iter().any(|path| path == "z.txt"));
        store.connection.execute_batch(
            "DROP TRIGGER publication_probe_fail;
             DROP TABLE publication_probe_child;
             DROP TABLE publication_probe_parent;",
        )?;
    }

    let published = publication::publish(&f.runtime, &request)?;
    assert_eq!(published.state, State::Published);
    assert_eq!(published.version_id, pending.version_id);
    assert!(published.error.is_none());
    assert!(published.result.is_some());
    let settled = read_receipt(&f.runtime.store().lock().unwrap())?;
    assert_eq!(publication::publish(&f.runtime, &request)?, published);
    assert_eq!(read_receipt(&f.runtime.store().lock().unwrap())?, settled);
    assert_eq!(f.count("object_version")?, versions_before + 1);
    Ok(())
}
