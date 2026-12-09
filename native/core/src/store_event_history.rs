use super::TaskEvent;
use anyhow::Result;
use rusqlite::{params, Connection, Row};
use serde::Serialize;
use sha2::{Digest, Sha256};
use uuid::Uuid;

const LIMIT: i64 = 500;

#[derive(Debug, Serialize)]
pub struct TaskEventWindow {
    pub cursor: String,
    /// Keep this many entries from the end of the previous window before appending events.
    pub retained: usize,
    pub events: Vec<TaskEvent>,
}

fn event(row: &Row<'_>) -> rusqlite::Result<TaskEvent> {
    Ok(TaskEvent {
        time: row.get(0)?,
        kind: row.get(1)?,
        text: row.get(2)?,
    })
}

pub(super) fn events(db: &Connection, task: &str, after: Option<i64>) -> Result<Vec<TaskEvent>> {
    let mut statement = db.prepare_cached(if after.is_some() {
        "SELECT time,kind,text FROM events WHERE task=?1 AND seq>?3 ORDER BY seq DESC LIMIT ?2"
    } else {
        "SELECT time,kind,text FROM events WHERE task=?1 ORDER BY seq DESC LIMIT ?2"
    })?;
    let rows = match after {
        Some(after) => statement.query_map(params![task, LIMIT, after], event)?,
        None => statement.query_map(params![task, LIMIT], event)?,
    };
    let mut events = rows.collect::<rusqlite::Result<Vec<_>>>()?;
    events.reverse();
    Ok(events)
}

fn sequences(db: &Connection, task: &str, through: Option<i64>) -> Result<Vec<i64>> {
    // Both branches are covering-index reads; a quiet poll never reads event text.
    let mut statement = db.prepare_cached(if through.is_some() {
        "SELECT seq FROM events WHERE task=?1 AND seq<=?3 ORDER BY seq DESC LIMIT ?2"
    } else {
        "SELECT seq FROM events WHERE task=?1 ORDER BY seq DESC LIMIT ?2"
    })?;
    fn sequence(row: &Row<'_>) -> rusqlite::Result<i64> {
        row.get(0)
    }
    let rows = match through {
        Some(through) => statement.query_map(params![task, LIMIT, through], sequence)?,
        None => statement.query_map(params![task, LIMIT], sequence)?,
    };
    Ok(rows.collect::<rusqlite::Result<Vec<_>>>()?)
}

fn fingerprint(sequences: &[i64]) -> String {
    let mut hash = Sha256::new();
    for sequence in sequences {
        hash.update(sequence.to_le_bytes());
    }
    format!("{:x}", hash.finalize())
}

fn retained_range(
    db: &Connection,
    task: &str,
    prefix: &str,
    latest: &[i64],
    latest_digest: &str,
    cursor: Option<&str>,
) -> Result<(usize, Option<i64>)> {
    let Some((last, digest)) = cursor
        .filter(|cursor| cursor.len() <= 180)
        .and_then(|cursor| cursor.strip_prefix(prefix))
        .and_then(|cursor| cursor.split_once(':'))
        .and_then(|(last, digest)| last.parse::<i64>().ok().map(|last| (last, digest)))
    else {
        return Ok((0, None));
    };
    let Some(added) = latest.iter().position(|seq| *seq == last) else {
        return Ok((0, None));
    };
    let unchanged = if added == 0 {
        latest_digest == digest
    } else {
        fingerprint(&sequences(db, task, Some(last))?) == digest
    };
    if !unchanged {
        return Ok((0, None));
    }
    Ok((latest.len() - added, Some(last)))
}

pub(super) fn window(
    db: &Connection,
    identity: Uuid,
    task: &str,
    cursor: Option<&str>,
) -> Result<TaskEventWindow> {
    // Runtime writers append immutable event rows. History rewrites happen on offline
    // copies, never the active connection. Any other connection's commit invalidates
    // this cursor, including in-place replacements at the same sequence.
    let snapshot = db.unchecked_transaction()?;
    let revision: i64 =
        snapshot.pragma_query_value(Some("main"), "data_version", |row| row.get(0))?;
    let mut scope = Sha256::new();
    scope.update(identity.as_bytes());
    scope.update(task.as_bytes());
    let prefix = format!("{:x}:{revision}:", scope.finalize());
    let latest = sequences(&snapshot, task, None)?;
    let digest = fingerprint(&latest);
    let (retained, after) = retained_range(&snapshot, task, &prefix, &latest, &digest, cursor)?;
    let events = if retained == latest.len() {
        Vec::new()
    } else {
        events(&snapshot, task, after)?
    };
    let cursor = match latest.first() {
        Some(last) => format!("{prefix}{last}:{digest}"),
        None => format!("{prefix}empty"),
    };
    snapshot.commit()?;
    Ok(TaskEventWindow {
        cursor,
        retained,
        events,
    })
}

#[cfg(test)]
#[path = "store_event_history_tests.rs"]
mod tests;
