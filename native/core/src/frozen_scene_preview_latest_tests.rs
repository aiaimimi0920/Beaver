use super::{enqueue, latest, latest_with, repository, ProjectRuntime, Run, Snapshot};
use crate::{
    files::file_hash,
    object_catalog_test_fixture::Fixture,
    validation::{evidence, model::Evidence},
};
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{fs, sync::mpsc::channel, thread, time::Duration};

fn enqueue_preview(
    runtime: &ProjectRuntime,
    target: &Value,
    key: &str,
    request_id: &str,
    resolution: &str,
) -> Result<Value> {
    let snapshot = Snapshot::from([("model.tscn".into(), "a".repeat(64))]);
    let digest = repository::digest(&snapshot)?;
    enqueue(
        runtime,
        &json!({"projectId":"project-1","requestId":request_id,"target":target,"resolution":resolution}),
        "object.scenePreview.run",
        key.into(),
        |_| Ok((snapshot, digest)),
    )
}

fn complete_capture(f: &Fixture, run_id: &str, corrupt: bool) -> Result<()> {
    let handle = f.runtime.store();
    let mut run: Run = repository::get(&handle.lock().unwrap(), "validationRun", run_id)?;
    run.status = "completed".into();
    run.phase = "completed".into();
    run.finished_at = Some(repository::now());
    run.completed_steps = run.flow.as_ref().unwrap().definition.steps.len();
    let directory = repository::run_dir(&f.runtime.files(), run_id)?;
    fs::create_dir_all(&directory)?;
    let path = directory.join("capture.png");
    image::RgbImage::from_pixel(960, 540, image::Rgb([32, 128, 48])).save(&path)?;
    let hash = file_hash(&path)?.context("test capture missing")?;
    if corrupt {
        fs::write(&path, "changed capture bytes")?;
    }
    run.evidence.push(Evidence {
        id: "one-image".into(),
        file: "capture.png".into(),
        sha256: hash,
        kind: "image".into(),
        point: "preview:capture".into(),
        start: 0.0,
        end: 0.0,
        references: vec![],
        state: json!({}),
    });
    handle.lock().unwrap().put("validationRun", run_id, &run)?;
    Ok(())
}

#[test]
fn frozen_scene_preview_latest_verifies_real_png_off_lock_without_mixing_generations() -> Result<()>
{
    for corrupt in [false, true] {
        let f = Fixture::new()?;
        let target = json!({"projectId":"project-1","objectId":"object","versionId":"version",
            "path":"model.tscn","sha256":"a".repeat(64)});
        let key = repository::digest(&target)?;
        let first = enqueue_preview(&f.runtime, &target, &key, "first", "540p")?;
        let first_id = first["runId"].as_str().unwrap();
        complete_capture(&f, first_id, corrupt)?;
        let original = latest(&f.runtime, &target, &key)?;
        assert_eq!(original["integrityError"].is_string(), corrupt);
        if corrupt {
            assert!(original["integrityError"]
                .as_str()
                .unwrap()
                .contains("Evidence is missing or has changed"));
        }

        let (held, next) = thread::scope(|scope| -> Result<_> {
            let (entered, queued_at_verifier) = channel();
            let (resume, allow_verification) = channel();
            let (verified, verification_done) = channel();
            let runtime = &f.runtime;
            let target = &target;
            let key = &key;
            let held = scope.spawn(move || {
                latest_with(runtime, target, key, |files, run| {
                    entered.send(run.id.clone())?;
                    allow_verification.recv_timeout(Duration::from_secs(5))?;
                    let result = evidence::validate_capture(files, run);
                    verified.send(())?;
                    result
                })
            });
            let observed = queued_at_verifier.recv_timeout(Duration::from_secs(5))?;
            // Acquire before allowing the verifier to proceed. A regression fails
            // via try_lock (rather than timing image decode or deadlocking on enqueue).
            let free = runtime.store().try_lock().is_ok();
            let new = if free {
                enqueue_preview(runtime, target, key, "second", "720p")
            } else {
                Err(anyhow::anyhow!(
                    "Store held during completed PNG verification"
                ))
            };
            // Now deliberately hold the DB guard while the real PNG verifier
            // runs, and bound the wait even if that verifier regresses.
            let handle = runtime.store();
            let guard = free.then(|| handle.try_lock().expect("store should be free"));
            resume.send(())?;
            let verification = verification_done.recv_timeout(Duration::from_secs(5));
            drop(guard);
            let held = held.join().expect("preview reader panicked")?;
            verification?;
            ensure!(observed == first_id, "unexpected verifier run");
            Ok((held, new?))
        })?;
        assert_eq!(held, original);
        assert_ne!(next["runId"], first["runId"]);
        let current = latest_with(&f.runtime, &target, &key, |_, _| {
            panic!("queued capture must not verify PNG")
        })?;
        assert_eq!(current["target"], target);
        assert_eq!(current["run"]["id"], next["runId"]);
        assert_eq!(current["run"]["status"], "queued");
        assert_eq!(current["resolution"], json!({"width":1280,"height":720}));
        assert!(current["integrityError"].is_null());
    }
    Ok(())
}
