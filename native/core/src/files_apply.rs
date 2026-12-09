//! Write a preflighted batch, with fresh digest checks on both forward and reverse writes.
use super::Change;
use anyhow::{bail, Result};

pub(super) fn checked_writes(
    changes: &[Change],
    mut current: impl FnMut(&str) -> Result<Option<String>>,
    mut write: impl FnMut(&str, Option<&str>) -> Result<()>,
) -> Result<()> {
    // Sequential writes can only succeed on a contiguous prefix. A failed
    // write does not become owned by this batch, even if it had a side effect.
    let mut applied = 0;
    let result = (|| -> Result<()> {
        for change in changes {
            if current(&change.path)? != change.before {
                bail!("写入前文件发生变化：{}", change.path);
            }
            write(&change.path, change.after.as_deref())?;
            applied += 1;
        }
        Ok(())
    })();
    if result.is_err() {
        for change in changes[..applied].iter().rev() {
            if current(&change.path)? == change.after {
                write(&change.path, change.before.as_deref())?;
            }
        }
    }
    result
}

#[cfg(test)]
#[path = "files_apply_tests.rs"]
mod tests;
