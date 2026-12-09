use super::{checked_writes, Change};
use crate::files::file_hash;
use anyhow::{bail, Context, Result};
use std::{
    fs::{self, File, FileTimes},
    path::Path,
};

const BEFORE: &str = "past";
const AFTER: &str = "next";
const EXTERNAL: &str = "edit";

struct Fixture {
    temp: tempfile::TempDir,
    changes: Vec<Change>,
    next: String,
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let replacement = temp.path().join("replacement");
        fs::write(&replacement, AFTER)?;
        let next = file_hash(&replacement)?.context("fixture replacement missing")?;
        let mut changes = Vec::new();
        for relative in ["a", "b", "c", "d"] {
            let path = temp.path().join(relative);
            fs::write(&path, BEFORE)?;
            changes.push(Change {
                path: relative.into(),
                before: file_hash(&path)?,
                after: Some(next.clone()),
            });
        }
        Ok(Self {
            temp,
            changes,
            next,
        })
    }

    fn current(&self, relative: &str) -> Result<Option<String>> {
        file_hash(&self.temp.path().join(relative))
    }

    fn store(&self, relative: &str, content: &str) -> Result<()> {
        fs::write(self.temp.path().join(relative), content)?;
        Ok(())
    }

    fn expect(&self, relative: &str, content: &str) -> Result<()> {
        assert_eq!(
            fs::read_to_string(self.temp.path().join(relative))?,
            content
        );
        Ok(())
    }
}

fn external_same_size_edit(path: &Path) -> Result<()> {
    let original = fs::metadata(path)?;
    fs::write(path, EXTERNAL)?;
    File::options()
        .write(true)
        .open(path)?
        .set_times(FileTimes::new().set_modified(original.modified()?))?;
    let edited = fs::metadata(path)?;
    assert_eq!(original.len(), edited.len());
    assert_eq!(original.modified()?, edited.modified()?);
    Ok(())
}

#[test]
fn failed_write_only_reverses_the_successful_prefix_in_reverse_order() -> Result<()> {
    let f = Fixture::new()?;
    let mut writes = Vec::new();
    let result = checked_writes(
        &f.changes,
        |path| f.current(path),
        |path, hash| {
            let forward = hash == Some(f.next.as_str());
            writes.push(format!("{path}:{forward}"));
            f.store(path, if forward { AFTER } else { BEFORE })?;
            if path == "c" {
                bail!("failed after a side effect on c");
            }
            Ok(())
        },
    );
    assert_eq!(
        result.unwrap_err().to_string(),
        "failed after a side effect on c"
    );
    assert_eq!(writes, ["a:true", "b:true", "c:true", "b:false", "a:false"]);
    f.expect("a", BEFORE)?;
    f.expect("b", BEFORE)?;
    f.expect("c", AFTER)?;
    f.expect("d", BEFORE)?;
    Ok(())
}

#[test]
fn fresh_digests_detect_edits_before_write_and_skip_human_changes_on_reversal() -> Result<()> {
    let f = Fixture::new()?;
    let mut writes = Vec::new();
    let result = checked_writes(
        &f.changes,
        |path| f.current(path),
        |path, hash| {
            let forward = hash == Some(f.next.as_str());
            writes.push(format!("{path}:{forward}"));
            f.store(path, if forward { AFTER } else { BEFORE })?;
            if path == "b" && forward {
                external_same_size_edit(&f.temp.path().join("a"))?;
                external_same_size_edit(&f.temp.path().join("c"))?;
            }
            Ok(())
        },
    );
    assert_eq!(result.unwrap_err().to_string(), "写入前文件发生变化：c");
    assert_eq!(writes, ["a:true", "b:true", "b:false"]);
    f.expect("a", EXTERNAL)?;
    f.expect("b", BEFORE)?;
    f.expect("c", EXTERNAL)?;
    f.expect("d", BEFORE)?;
    Ok(())
}

#[test]
fn rollback_failure_still_takes_precedence_over_the_original_write_error() -> Result<()> {
    let f = Fixture::new()?;
    let result = checked_writes(
        &f.changes,
        |path| f.current(path),
        |path, hash| match (path, hash == Some(f.next.as_str())) {
            ("a", true) => f.store(path, AFTER),
            ("a", false) => bail!("rollback failed"),
            _ => bail!("write failed"),
        },
    );
    assert_eq!(result.unwrap_err().to_string(), "rollback failed");
    f.expect("a", AFTER)?;
    f.expect("b", BEFORE)?;
    Ok(())
}
