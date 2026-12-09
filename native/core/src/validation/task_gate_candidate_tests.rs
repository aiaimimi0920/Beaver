use super::{candidate, changes, prepare, ready};
use crate::{
    files::{Change, Snapshot},
    validation::{model::Run, repository, test_support::Fixture},
};
use anyhow::Result;
use serde_json::{json, Value};
use std::fs;

#[test]
fn repeated_edits_always_compare_against_the_original_snapshot() -> Result<()> {
    let current = Snapshot::from([("one.gd".into(), "initial".into())]);
    let edit = |path: &str, before: Option<&str>, after: Option<&str>| Change {
        path: path.into(),
        before: before.map(str::to_owned),
        after: after.map(str::to_owned),
    };
    let plan = [
        edit("one.gd", Some("initial"), None),
        edit("one.gd", Some("initial"), Some("final")),
        edit("new.gd", None, Some("first")),
        edit("new.gd", None, Some("last")),
        edit("absent.gd", Some("recorded"), None),
    ];
    assert_eq!(
        candidate(&current, &plan)?,
        Snapshot::from([
            ("one.gd".into(), "final".into()),
            ("new.gd".into(), "last".into()),
        ])
    );
    let conflicts = [
        edit("one.gd", Some("initial"), Some("intermediate")),
        edit("one.gd", Some("intermediate"), Some("wrong")),
        edit("absent.gd", Some("missing"), Some("different")),
    ];
    assert_eq!(
        candidate(&current, &conflicts).unwrap_err().to_string(),
        "Merge conflict: one.gd"
    );
    assert_eq!(current["one.gd"], "initial");
    Ok(())
}

#[test]
fn final_gate_reobserves_live_files_without_changing_the_frozen_run() -> Result<()> {
    let f = Fixture::project()?;
    let baseline = repository::snapshot(&f.store, &f.files, "p")?;
    let workspace = f.files.workspace("t")?;
    f.files.restore_copy(&baseline, &workspace)?;
    let authored = "extends Node\nvar value = 2\n";
    fs::write(workspace.join("game.gd"), authored)?;
    let task = json!({
        "id":"t","status":"running","projectId":"p","capability":"code",
        "workspace":f.files.workspace_location("t")?,"baseline":baseline,
        "validationVersion":1,"changes":[]
    });
    f.store.put("task", "t", &task)?;
    let changes = changes(&f.files, &task)?;
    let mut run = prepare(&f.store, &f.files, "t")?.expect("new code candidate");
    assert_eq!(run.snapshot, f.files.capture(&workspace)?);
    assert_eq!(run.snapshot_id, repository::digest(&run.snapshot)?);
    f.passing_code(&mut run)?;
    let mut prepared: Value = repository::get(&f.store, "task", "t")?;
    assert!(ready(&f.store, &f.files, &mut prepared, &changes)?);

    fs::write(
        f.project.join("new-art.md"),
        "concurrent owned project edit",
    )?;
    assert!(!ready(&f.store, &f.files, &mut prepared, &changes)?);
    assert_eq!(prepared["status"], "queued");
    assert_eq!(prepared["validationOnly"], true);
    assert_eq!(prepared["validationRechecks"], 1);
    let saved: Run = repository::get(&f.store, "validationRun", &run.id)?;
    assert_eq!(saved.snapshot, run.snapshot);
    assert!(!saved.snapshot.contains_key("new-art.md"));

    fs::write(f.project.join("game.gd"), "extends Node\nvar value = 3\n")?;
    assert_eq!(
        ready(&f.store, &f.files, &mut prepared, &changes)
            .unwrap_err()
            .to_string(),
        "Merge conflict: game.gd"
    );
    Ok(())
}
