use crate::{asset_preview::Client, asset_reference, asset_task, files::Files, store::Store};
use anyhow::{Context, Result};
use serde_json::Value;
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
};

/// Never remove recovery files referenced by any task, including a late follow-up.
pub fn prune(store: &Store, files: &Files, task_id: &str, directory: &Path) -> Result<()> {
    files.check_checkpoint_directory(task_id, directory)?;
    if !directory.is_dir() {
        return Ok(());
    }
    let directory = fs::canonicalize(directory)?;
    let mut pinned = HashSet::new();
    // Retain only checkpoint locators, not the full feedback and work history.
    // Complete both original typed scans before any removal, and release each
    // SQLite cursor before resolving that table's paths.
    let mut locations = Vec::new();
    store.visit_entities::<asset_task::State>("asset-task", |_, state| {
        locations.extend(state.checkpoint);
        locations.extend(state.feedback.into_iter().filter_map(|f| f.checkpoint));
        locations.extend(
            state
                .work
                .attempts
                .into_iter()
                .flat_map(|a| a.checkpoint.into_iter().chain(a.end_checkpoint)),
        );
    })?;
    pin(files, locations, &mut pinned);

    // Follow-ups can be queued before their asset state has been initialized.
    let mut locations = Vec::new();
    store.visit_entities::<Value>("task", |_, mut task| {
        if let Some(Value::String(path)) = task.get_mut("assetRestore").map(Value::take) {
            locations.push(path);
        }
        if let Some(Value::String(path)) = task
            .pointer_mut("/assetFeedbackSeed/checkpoint")
            .map(Value::take)
        {
            locations.push(path);
        }
    })?;
    pin(files, locations, &mut pinned);
    let mut unused = Vec::new();
    for entry in fs::read_dir(&directory)? {
        let entry = entry?;
        if entry.file_type()?.is_file() && entry.path().extension().is_some_and(|e| e == "blend") {
            let path = fs::canonicalize(entry.path())?;
            if path.parent() == Some(directory.as_path()) && !pinned.contains(&path) {
                unused.push((entry.metadata()?.modified()?, path));
            }
        }
    }
    unused.sort_by_key(|item| item.0);
    for (_, path) in unused.iter().take(unused.len().saturating_sub(2)) {
        fs::remove_file(path)?;
    }
    Ok(())
}

fn pin(files: &Files, locations: Vec<String>, pinned: &mut HashSet<PathBuf>) {
    for recorded in locations {
        if let Ok(path) = files
            .resolve_checkpoint(&recorded)
            .and_then(|path| Ok(fs::canonicalize(path)?))
        {
            pinned.insert(path);
        }
    }
}

pub async fn save(store: &Arc<Mutex<Store>>, files: &Files, client: &Client) -> Result<String> {
    {
        let db = store
            .lock()
            .map_err(|_| anyhow::anyhow!("Database lock unavailable"))?;
        anyhow::ensure!(
            asset_task::get(&db, &client.task_id)?.session_id.as_deref()
                == Some(&client.session_id),
            "Blender session changed before saving"
        );
        prune(&db, files, &client.task_id, &client.checkpoints)?;
    }
    let path = client.checkpoint().await?;
    let path = files.checkpoint_location(&client.task_id, Path::new(&path))?;
    let db = store
        .lock()
        .map_err(|_| anyhow::anyhow!("Database lock unavailable"))?;
    let mut state = asset_task::get(&db, &client.task_id)?;
    anyhow::ensure!(
        state.session_id.as_deref() == Some(&client.session_id),
        "Blender session changed while saving"
    );
    state.checkpoint = Some(path.clone());
    asset_task::save(&db, &state)?;
    Ok(path)
}

pub async fn final_frame(store: &Arc<Mutex<Store>>, files: &Files, client: &Client) -> Result<()> {
    let (frame, bytes) = client
        .latest()
        .await
        .context("Final observer frame unavailable")?;
    let db = store
        .lock()
        .map_err(|_| anyhow::anyhow!("Database lock unavailable"))?;
    let mut reference = asset_reference::capture(&db, files, &client.task_id, frame, &bytes)?;
    reference.used = true;
    db.put("asset-reference", &reference.id, &reference)?;
    let mut state = asset_task::get(&db, &client.task_id)?;
    state.last_frame = Some(reference);
    asset_task::save(&db, &state)
}
