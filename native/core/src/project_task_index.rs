use crate::store::Store;
use anyhow::{ensure, Result};
use std::{
    collections::BTreeMap,
    sync::{Arc, Mutex, Weak},
};

/// A fast unchanged check, not task ownership evidence. Both counters are
/// connection-relative, so a reopened project's Store never matches by value.
pub(super) struct Revision {
    store: Weak<Mutex<Store>>,
    local_changes: u64,
    data_version: i64,
}

impl Revision {
    pub(super) fn sample(handle: &Arc<Mutex<Store>>, store: &Store) -> Option<Self> {
        let connection = &store.connection;
        if !connection.is_autocommit() {
            return None;
        }
        let data_version = connection
            .pragma_query_value(None, "data_version", |row| row.get(0))
            .ok()?;
        Some(Self {
            store: Arc::downgrade(handle),
            local_changes: connection.total_changes(),
            data_version,
        })
    }

    pub(super) fn matches(&self, other: &Self) -> bool {
        Weak::ptr_eq(&self.store, &other.store)
            && self.local_changes == other.local_changes
            && self.data_version == other.data_version
    }
}

#[derive(Default)]
pub(super) struct TaskIndex {
    owners: BTreeMap<String, String>,
    revisions: BTreeMap<String, Revision>,
}

impl TaskIndex {
    pub(super) fn get(&self, task: &str) -> Option<&String> {
        self.owners.get(task)
    }

    pub(super) fn is_current(&self, project: &str, current: &Revision) -> bool {
        self.revisions
            .get(project)
            .is_some_and(|previous| previous.matches(current))
    }

    pub(super) fn insert_unverified(&mut self, task: &str, project: &str) -> Result<()> {
        if let Some(owner) = self.get(task) {
            ensure!(owner == project, "任务 ID 同时归属于多个项目：{task}");
            // Re-inserting the same route makes no change to a checked index.
            return Ok(());
        }
        self.owners.insert(task.to_owned(), project.to_owned());
        self.revisions.remove(project);
        Ok(())
    }

    pub(super) fn replace_checked(
        &mut self,
        project: &str,
        tasks: BTreeMap<String, String>,
        revision: Option<Revision>,
    ) -> Result<()> {
        for task in tasks.keys() {
            ensure!(
                self.get(task).is_none_or(|owner| owner == project),
                "任务 ID 同时归属于多个项目：{task}"
            );
        }
        self.remove_projects(|owner| owner == project);
        self.owners.extend(tasks);
        if let Some(revision) = revision {
            self.revisions.insert(project.to_owned(), revision);
        }
        Ok(())
    }

    pub(super) fn remove_projects(&mut self, removes: impl Fn(&str) -> bool) {
        self.owners.retain(|_, owner| !removes(owner));
        self.revisions.retain(|project, _| !removes(project));
    }
}
