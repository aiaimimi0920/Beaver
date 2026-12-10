//! Pure legacy plan eligibility over a single task snapshot.
use serde_json::Value;
use std::collections::HashMap;

const MIN_SNAPSHOT_ROWS: usize = 64;
const MAX_MEMO_ENTRIES: usize = 64;
const CHEAP_SCAN_ROWS: usize = 16;

#[derive(Clone, Copy)]
enum Need<'a> {
    WaitingParent(&'a str),
    AcceptedDependency(&'a Value),
}

#[derive(PartialEq, Eq, Hash)]
enum MemoKey<'a> {
    WaitingParent(&'a str),
    AcceptedDependency(&'a str),
}

impl<'a> Need<'a> {
    fn key(self) -> Option<MemoKey<'a>> {
        match self {
            Self::WaitingParent(id) => Some(MemoKey::WaitingParent(id)),
            Self::AcceptedDependency(id) => id.as_str().map(MemoKey::AcceptedDependency),
        }
    }

    fn matches(self, task: &Value) -> bool {
        match self {
            Self::WaitingParent(id) => {
                task["id"] == id
                    && task["status"] == "waitingChildren"
                    && task["planPaused"] != true
                    && !crate::object_framework::marked(task)
            }
            Self::AcceptedDependency(id) => {
                task["id"] == *id
                    && task["status"] == "completed"
                    && task["accepted"] == true
                    && !crate::object_framework::marked(task)
            }
        }
    }
}

fn eligible_by<'a>(task: &'a Value, mut found: impl FnMut(Need<'a>) -> bool) -> bool {
    if crate::external_run_recovery::blocked(task) || !task["supplementWithdrawal"].is_null() {
        return false;
    }
    // Legacy history retained by a partition activation is never scheduled until converted.
    if crate::object_framework::marked(task) || task.get("migrationRetained").is_some() {
        return false;
    }
    if let Some(parent) = task["parentTaskId"]
        .as_str()
        .filter(|_| task["workspacePrepared"].is_boolean())
    {
        if !found(Need::WaitingParent(parent)) {
            return false;
        }
    }
    task["dependsOn"]
        .as_array()
        .is_none_or(|ids| ids.iter().all(|id| found(Need::AcceptedDependency(id))))
}

pub fn eligible(task: &Value, tasks: &[Value]) -> bool {
    eligible_by(task, |need| tasks.iter().any(|record| need.matches(record)))
}

/// Memoize only expensive checks during one candidate-selection pass. A fresh
/// post-gate read still decides what may run; it never uses this memo.
pub(crate) struct SnapshotEligibility<'a> {
    rows: &'a [Value],
    memo: HashMap<MemoKey<'a>, bool>,
}

impl<'a> SnapshotEligibility<'a> {
    pub(crate) fn new(rows: &'a [Value]) -> Self {
        Self {
            rows,
            memo: HashMap::new(),
        }
    }

    pub(crate) fn eligible(&mut self, task: &'a Value) -> bool {
        if self.rows.len() < MIN_SNAPSHOT_ROWS {
            return eligible(task, self.rows);
        }
        eligible_by(task, |need| self.find(need))
    }

    fn find(&mut self, need: Need<'a>) -> bool {
        // Keep exact legacy JSON equality for non-string dependency IDs.
        let Some(key) = need.key() else {
            return self.rows.iter().any(|row| need.matches(row));
        };
        if let Some(result) = self.memo.get(&key) {
            return *result;
        }
        let at = self.rows.iter().position(|row| need.matches(row));
        let result = at.is_some();
        if self.memo.len() < MAX_MEMO_ENTRIES && at.is_none_or(|i| i >= CHEAP_SCAN_ROWS) {
            self.memo.insert(key, result);
        }
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn selection_memo_keeps_parent_and_dependency_distinct_and_bounds_legacy_checks() {
        let mut rows = (0..200)
            .map(|index| json!({"id":format!("history-{index}"),"status":"completed","accepted":true}))
            .collect::<Vec<_>>();
        rows.extend([
            json!({"id":"parent-only","status":"waitingChildren"}),
            json!({"id":"duplicate","status":"waitingChildren","planPaused":true}),
            json!({"id":"duplicate","status":"waitingChildren","planPaused":false}),
            json!({"id":"duplicate","status":"completed","accepted":true}),
            json!({"id":"paused","status":"waitingChildren","planPaused":true}),
            json!({"id":null,"status":"completed","accepted":true}),
            json!({"id":7,"status":"completed","accepted":true}),
            json!({"id":"marked","status":"completed","accepted":true,"objectFramework":null}),
        ]);
        let probes = [
            (
                json!({"parentTaskId":"parent-only","workspacePrepared":false}),
                true,
            ),
            (json!({"dependsOn":["parent-only"]}), false),
            (
                json!({"parentTaskId":"duplicate","workspacePrepared":true,
                    "dependsOn":["duplicate",null,7]}),
                true,
            ),
            (
                json!({"parentTaskId":"paused","workspacePrepared":true}),
                false,
            ),
            (
                json!({"parentTaskId":"no-parent","workspacePrepared":"malformed","dependsOn":true}),
                true,
            ),
            (json!({"dependsOn":["marked"]}), false),
            (json!({"dependsOn":[8]}), false),
            (
                json!({"externalRecoveryRequired":true,"dependsOn":["duplicate"]}),
                false,
            ),
            (
                json!({"migrationRetained":null,"dependsOn":["duplicate"]}),
                false,
            ),
            (
                json!({"supplementWithdrawal":{},"dependsOn":["duplicate"]}),
                false,
            ),
        ];
        let misses = (0..MAX_MEMO_ENTRIES * 2)
            .map(|index| json!({"dependsOn":[format!("missing-{index}")]}))
            .collect::<Vec<_>>();
        let mut selection = SnapshotEligibility::new(&rows);
        for _ in 0..2 {
            for (probe, expected) in &probes {
                assert_eq!(eligible(probe, &rows), *expected, "{probe}");
                assert_eq!(selection.eligible(probe), *expected, "{probe}");
            }
        }
        assert_eq!(
            selection.memo.get(&MemoKey::WaitingParent("parent-only")),
            Some(&true)
        );
        assert_eq!(
            selection
                .memo
                .get(&MemoKey::AcceptedDependency("parent-only")),
            Some(&false)
        );
        for probe in &misses {
            assert!(!selection.eligible(probe));
        }
        assert_eq!(selection.memo.len(), MAX_MEMO_ENTRIES);
        assert!(selection.eligible(&probes[2].0));

        let mut small = SnapshotEligibility::new(&rows[..16]);
        assert!(!small.eligible(&misses[0]));
        assert!(small.memo.is_empty());
    }
}
