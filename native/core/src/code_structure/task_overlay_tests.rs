use super::*;
use serde_json::json;
use std::{fs, path::PathBuf};

const SCRIPT: &str = "level.gd";

struct Fixture {
    _temp: tempfile::TempDir,
    project: PathBuf,
    files: Files,
    baseline: Snapshot,
}

fn script(entries: usize, value: usize) -> String {
    let mut text = String::from("extends Node\n");
    for i in 0..entries {
        text.push_str(&format!("var tile_{i}: int = {}\n", value + i));
    }
    text
}

fn update(path: &str, target: Option<&String>) -> Change {
    Change {
        path: path.into(),
        before: None,
        after: target.cloned(),
    }
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let project = temp.path().join("project");
        let files = Files::new(temp.path().join("data"));
        fs::create_dir(&project)?;
        fs::write(project.join(SCRIPT), script(510, 0))?;
        fs::write(project.join("stable.asset"), "unrelated, not a source file")?;
        let baseline = files.capture(&project)?;
        Ok(Self {
            _temp: temp,
            project,
            files,
            baseline,
        })
    }

    fn except(&self, text: &str) -> Result<()> {
        let stamp = measure(SCRIPT, text.as_bytes())?;
        let exception = json!({
            "schemaVersion": 1,
            "files": {SCRIPT: {
                "effectiveLines": stamp.effective_lines,
                "sha256": stamp.sha256,
                "responsibility": "synthetic scene",
                "reason": "verify exact source selection",
                "tests": ["scene fixture"]
            }}
        });
        fs::write(
            self.project.join(EXCEPTIONS_FILE),
            serde_json::to_vec(&exception)?,
        )?;
        Ok(())
    }

    fn check(&self, changes: &[Change]) -> Result<Report> {
        check_changes(&self.files, &self.baseline, changes)
    }
}

#[test]
fn check_overlay_keeps_final_set_or_delete_for_source_and_exception() -> Result<()> {
    let f = Fixture::new()?;
    let current = script(520, 88);
    fs::write(f.project.join(SCRIPT), &current)?;
    f.except(&current)?;
    let after = f.files.capture(&f.project)?;
    let source = update(SCRIPT, after.get(SCRIPT));
    let exception = update(EXCEPTIONS_FILE, after.get(EXCEPTIONS_FILE));
    let source_delete = update(SCRIPT, None);
    let exception_delete = update(EXCEPTIONS_FILE, None);

    // Workspace changes after capture must not change what this check reads.
    fs::write(f.project.join(SCRIPT), b"not this captured version")?;
    let retained = f.check(&[source_delete.clone(), exception.clone(), source.clone()])?;
    assert!(retained.ok);
    assert_eq!(retained.files.len(), 1);
    assert_eq!(retained.files[0].status, "exception");
    assert_eq!(
        retained.files[0].stamp,
        measure(SCRIPT, current.as_bytes())?
    );

    let removed = f.check(&[source.clone(), exception.clone(), source_delete])?;
    assert!(!removed.ok);
    assert!(removed.files.is_empty());
    assert!(removed.violations[0].contains("stale or invalid"));

    let gone = f.check(&[exception, source, exception_delete])?;
    assert!(!gone.ok);
    assert_eq!(gone.files[0].status, "exceptionRequired");
    Ok(())
}

#[test]
fn check_overlay_validates_unchanged_exception_paths_and_keeps_error_order() -> Result<()> {
    let mut f = Fixture::new()?;
    let initial = fs::read_to_string(f.project.join(SCRIPT))?;
    f.except(&initial)?;
    f.baseline = f.files.capture(&f.project)?;
    let unchanged = f.check(&[])?;
    assert!(unchanged.ok);
    assert_eq!(unchanged.files.len(), 1);
    assert_eq!(unchanged.files[0].status, "legacy");
    assert_eq!(
        unchanged.files[0].stamp,
        measure(SCRIPT, initial.as_bytes())?
    );

    fs::write(f.project.join(EXCEPTIONS_FILE), b"{not json}")?;
    let invalid_exception = f.files.capture(&f.project)?;
    let replace = update(EXCEPTIONS_FILE, invalid_exception.get(EXCEPTIONS_FILE));
    let invalid_source = update(SCRIPT, Some(&"not-a-digest".to_owned()));
    let error = f.check(&[invalid_source.clone(), replace]).err().unwrap();
    assert!(error.to_string().contains(EXCEPTIONS_FILE));

    let error = f.check(&[invalid_source]).err().unwrap();
    assert!(error.to_string().contains("非法内容摘要"));
    Ok(())
}
