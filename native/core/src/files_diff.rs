//! Ordered snapshot comparison without collecting an index of unchanged paths.
use super::{Change, Snapshot};
use std::cmp::Ordering;

fn added((path, hash): (&String, &String)) -> Change {
    Change {
        path: path.clone(),
        before: None,
        after: Some(hash.clone()),
    }
}

pub(super) fn changes(before: &Snapshot, after: &Snapshot) -> Vec<Change> {
    let mut after = after.iter().peekable();
    let mut changes = Vec::new();
    for (path, old) in before {
        let new = loop {
            let Some((next_path, next_hash)) = after.peek().copied() else {
                break None;
            };
            match next_path.cmp(path) {
                Ordering::Less => {
                    changes.push(added((next_path, next_hash)));
                    after.next();
                }
                Ordering::Equal => {
                    after.next();
                    break Some(next_hash);
                }
                Ordering::Greater => break None,
            }
        };
        if new != Some(old) {
            changes.push(Change {
                path: path.clone(),
                before: Some(old.clone()),
                after: new.cloned(),
            });
        }
    }
    changes.extend(after.map(added));
    changes
}

#[cfg(test)]
#[path = "files_diff_tests.rs"]
mod tests;
