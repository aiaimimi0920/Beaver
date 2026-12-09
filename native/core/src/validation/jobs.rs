use super::{
    comparison,
    model::Run,
    repository, runner,
    service::{State, Storage, ToolContext},
    settings,
};
use anyhow::{anyhow, Result};
use std::{
    collections::{hash_map::Entry, BTreeSet, HashMap},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    thread,
    time::Duration,
};

mod capture_progress;

fn save(state: &State, storage: &Storage, run: &Run) -> Result<()> {
    storage
        .store
        .lock()
        .map_err(|_| anyhow!("Database lock unavailable"))?
        .put("validationRun", &run.id, run)?;
    (state.changed)();
    Ok(())
}

fn owned_projects(
    storage: &Storage,
    store: &crate::store::Store,
    local: &BTreeSet<String>,
) -> Result<BTreeSet<String>> {
    if let Some(id) = &storage.project_id {
        return Ok(BTreeSet::from([id.clone()]));
    }
    Ok(store
        .list_with_ids::<serde_json::Value>("project")?
        .into_iter()
        .map(|(id, _)| id)
        .filter(|id| !local.contains(id))
        .collect())
}

fn claim(state: &State, kind: &str) -> Result<Option<(Run, Arc<AtomicBool>, Storage)>> {
    claim_with_upgrade_gate(state, kind, crate::workflows::upgrade_blocked)
}

fn claim_with_upgrade_gate(
    state: &State,
    kind: &str,
    mut upgrade_blocked: impl FnMut(&crate::store::Store, &str) -> Result<bool>,
) -> Result<Option<(Run, Arc<AtomicBool>, Storage)>> {
    if state.stop.load(Ordering::SeqCst) {
        return Ok(None);
    }
    let storages = (state.enumerate)()?;
    let project_ids: BTreeSet<String> = storages
        .iter()
        .filter_map(|storage| storage.project_id.clone())
        .collect();
    let mut candidates = vec![];
    for storage in storages {
        if storage.draining {
            continue;
        }
        let Some(_permit) = storage.work_gate.acquire()? else {
            continue;
        };
        let store = storage
            .store
            .lock()
            .map_err(|_| anyhow!("Database lock unavailable"))?;
        let owned = owned_projects(&storage, &store, &project_ids)?;
        let mut upgrade_gates = HashMap::new();
        let mut gate_order = Vec::new();
        let mut queued = Vec::new();
        // The original list decoded every row before the first gate probe.
        // Keep that error precedence without retaining terminal run payloads.
        store.visit_entities::<Run>("validationRun", |_, run| {
            let Some(project) = owned.get(run.project_id.as_str()).map(String::as_str) else {
                return;
            };
            if let Entry::Vacant(entry) = upgrade_gates.entry(project) {
                entry.insert(false);
                gate_order.push(project);
            }
            if run.managed && matches_lane(&run.kind, kind) && run.status == "queued" {
                queued.push((project, run.created_at, run.id));
            }
        })?;
        for project in gate_order {
            upgrade_gates.insert(project, upgrade_blocked(&store, project)?);
        }
        candidates.extend(queued.into_iter().filter_map(|(project, created_at, id)| {
            (!upgrade_gates[project]).then(|| (created_at, id, storage.clone()))
        }));
    }
    candidates.sort_by(|(left_at, left_id, _), (right_at, right_id, _)| {
        left_at.cmp(right_at).then_with(|| left_id.cmp(right_id))
    });
    let Some((_, id, storage)) = candidates.into_iter().next() else {
        return Ok(None);
    };
    let Some(permit) = storage.work_gate.acquire()? else {
        return Ok(None);
    };
    let store = storage
        .store
        .lock()
        .map_err(|_| anyhow!("Database lock unavailable"))?;
    let current: Run = repository::get(&store, "validationRun", &id)?;
    // Never reuse a discovery result for authoritative admission.
    if !owned_projects(&storage, &store, &project_ids)?.contains(&current.project_id)
        || upgrade_blocked(&store, &current.project_id)?
        || !current.managed
        || !matches_lane(&current.kind, kind)
        || current.status != "queued"
    {
        return Ok(None);
    }
    let mut run = current;
    let token = Arc::new(AtomicBool::new(false));
    state
        .active
        .lock()
        .map_err(|_| anyhow!("Validation lock unavailable"))?
        .insert(run.id.clone(), token.clone());
    run.status = "running".into();
    run.phase = "preparing".into();
    store.put("validationRun", &run.id, &run)?;
    drop(store);
    drop(permit);
    Ok(Some((run, token, storage)))
}

fn coordinate(storage: &Storage, local: &BTreeSet<String>) -> Result<bool> {
    if storage.draining {
        return Ok(false);
    }
    let Some(_permit) = storage.work_gate.acquire()? else {
        return Ok(false);
    };
    let mut store = storage
        .store
        .lock()
        .map_err(|_| anyhow!("Database lock unavailable"))?;
    let owned = owned_projects(storage, &store, local)?;
    super::coordinator::refresh_matching(&mut store, &storage.files, |id| owned.contains(id))
}

fn matches_lane(run: &str, lane: &str) -> bool {
    run == lane || (lane == "visual" && run == "objectPreview")
}

fn execute(state: &State, storage: &Storage, run: &mut Run, cancelled: &AtomicBool) -> Result<()> {
    let context = {
        let store = storage
            .store
            .lock()
            .map_err(|_| anyhow!("Database lock unavailable"))?;
        ToolContext {
            engine: super::blender_preview::engine(run),
            project: repository::project(&store, &run.project_id)?,
            settings: settings::read(&store, &run.project_id)?,
        }
    };
    let tools = (state.resolve)(&context)?;
    let persistence_failed = AtomicBool::new(false);
    let progress = capture_progress::RunProgress::default();
    runner::execute(
        &storage.files,
        &tools.engine,
        tools.ffmpeg.as_deref(),
        run,
        cancelled,
        |update| {
            if progress
                .publish(update, |update| save(state, storage, update))
                .is_err()
            {
                persistence_failed.store(true, Ordering::SeqCst);
                cancelled.store(true, Ordering::SeqCst);
            }
        },
    );
    anyhow::ensure!(
        !persistence_failed.load(Ordering::SeqCst),
        "Cannot persist validation progress"
    );
    if run.status == "completed" && run.kind == "visual" {
        // Freeze the comparison input once, then release the store during image processing.
        let baseline = {
            let store = storage
                .store
                .lock()
                .map_err(|_| anyhow!("Database lock unavailable"))?;
            comparison::baseline_run(&store, run)?
        };
        comparison::compare_with(&storage.files, run, baseline.as_ref())?;
    }
    if cancelled.load(Ordering::SeqCst) {
        run.status = "cancelled".into();
        run.verdict = "needsReview".into();
        run.error = Some("Run cancelled; partial evidence retained".into());
    }
    Ok(())
}

pub(crate) fn work(state: Arc<State>, kind: &str) {
    while !state.stop.load(Ordering::SeqCst) {
        if kind == "code" {
            match (state.enumerate)() {
                Ok(storages) => {
                    let mut changed = false;
                    let local = storages
                        .iter()
                        .filter_map(|s| s.project_id.clone())
                        .collect();
                    for storage in storages {
                        let result = coordinate(&storage, &local);
                        match result {
                            Ok(value) => changed |= value,
                            Err(error) => eprintln!("Validation coordination: {error}"),
                        }
                    }
                    if changed {
                        (state.changed)();
                    }
                }
                Err(error) => eprintln!("Validation coordination: {error}"),
            }
        }
        match claim(&state, kind) {
            Ok(Some((mut run, token, storage))) => {
                if let Err(error) = execute(&state, &storage, &mut run, &token) {
                    run.status = if token.load(Ordering::SeqCst) {
                        "cancelled"
                    } else {
                        "failed"
                    }
                    .into();
                    run.verdict = "needsReview".into();
                    run.error = Some(error.to_string());
                }
                run.phase = run.status.clone();
                run.finished_at = Some(repository::now());
                if let Err(error) = save(&state, &storage, &run) {
                    eprintln!("Validation result {}: {error}", run.id);
                }
                if let Ok(mut active) = state.active.lock() {
                    active.remove(&run.id);
                }
            }
            Ok(None) => thread::sleep(Duration::from_millis(500)),
            Err(error) => {
                eprintln!("Validation queue: {error}");
                thread::sleep(Duration::from_secs(2));
            }
        }
    }
}

#[cfg(test)]
#[path = "jobs_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "jobs_lifecycle_tests.rs"]
mod lifecycle_tests;

#[cfg(test)]
#[path = "jobs_registration_tests.rs"]
mod registration_tests;

#[cfg(test)]
#[path = "jobs_upgrade_gate_tests.rs"]
mod upgrade_gate_tests;
