use super::{model::Run, repository};
use crate::files::{file_hash, safe_path, Files, Snapshot};
use anyhow::{ensure, Context, Result};
use serde_json::Value;
use std::{borrow::Cow, fs, path::Path};

pub fn freeze_feedback(files: &Files, workspace: &Path, run: &Run, record: &Value) -> Result<()> {
    let directory = safe_path(workspace, ".beaver-context/validation")?;
    freeze(files, &directory, run, "feedback.json", record)
}

pub fn freeze_repair(files: &Files, workspace: &Path, run: &Run, record: &Value) -> Result<()> {
    uuid::Uuid::parse_str(&run.id).context("Invalid repair run ID")?;
    let directory = safe_path(
        workspace,
        &format!(".beaver-context/validation/repairs/{}", run.id),
    )?;
    freeze(files, &directory, run, "repair.json", record)
}

fn freeze(files: &Files, directory: &Path, run: &Run, name: &str, record: &Value) -> Result<()> {
    fs::create_dir_all(&directory)?;
    fs::write(
        safe_path(directory, name)?,
        serde_json::to_vec_pretty(record)?,
    )?;
    fs::write(
        safe_path(directory, "run.json")?,
        serde_json::to_vec_pretty(run)?,
    )?;
    fs::write(safe_path(directory, "run.log")?, &run.log)?;
    let media = safe_path(directory, "media")?;
    fs::create_dir_all(&media)?;
    let original = repository::run_dir(files, &run.id)?;
    for evidence in &run.evidence {
        let path = safe_path(&original, &evidence.file)?;
        ensure!(
            file_hash(&path)?.as_ref() == Some(&evidence.sha256),
            "Evidence changed before feedback was captured"
        );
        let suffix = if evidence.kind == "image" {
            "png"
        } else {
            "webm"
        };
        uuid::Uuid::parse_str(&evidence.id).context("Invalid evidence ID")?;
        fs::copy(
            path,
            safe_path(&media, &format!("{}.{suffix}", evidence.id))?,
        )?;
    }
    files.restore_copy(
        frozen_sources(run)?.as_ref(),
        &safe_path(directory, "source")?,
    )?;
    Ok(())
}

fn frozen_sources(run: &Run) -> Result<Cow<'_, Snapshot>> {
    let refs = run
        .evidence
        .iter()
        .flat_map(|e| &e.references)
        .chain(run.flow.iter().flat_map(|f| &f.definition.references));
    // A code repair needs the complete candidate. Explicit references must
    // still pass the same relative-path validation before any source copy.
    if run.kind == "code" {
        for reference in refs {
            super::flow::relative(&reference.path)?;
        }
        return Ok(Cow::Borrowed(&run.snapshot));
    }
    let mut sources = Snapshot::new();
    for reference in refs {
        let path = super::flow::relative(&reference.path)?;
        if let Some(hash) = run.snapshot.get(path) {
            sources.insert(path.into(), hash.clone());
        }
    }
    for case in run.code.iter().flat_map(|c| &c.cases) {
        if let Ok(path) = super::flow::relative(&case.file) {
            if let Some(hash) = run.snapshot.get(path) {
                sources.insert(path.into(), hash.clone());
            }
        }
    }
    Ok(Cow::Owned(sources))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        store::Store,
        validation::{
            flow::Reference,
            model::{CodeCase, CodeReport, Evidence},
        },
    };
    use serde_json::json;

    #[test]
    fn code_repair_borrows_exact_candidate_and_preserves_restore_guards() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let project = temp.path().join("project");
        fs::create_dir_all(project.join("tests"))?;
        fs::write(project.join("a.gd"), "extends Node\n")?;
        fs::write(project.join("b.gd"), "extends Node2D\n")?;
        fs::write(project.join("tests/check.gd"), "extends GUTTest\n")?;
        let files = Files::new(temp.path().join("content"));
        let store = Store::open(&temp.path().join("state"))?;
        store.put("project", "p", &json!({"path":project}))?;
        let snapshot = files.capture(&project)?;
        let mut run = repository::build_run(&store, "p", snapshot, None, None, None)?;
        run.status = "failed".into();
        run.code = Some(CodeReport {
            cases: vec![
                CodeCase {
                    file: "res://tests/check.gd".into(),
                    ..Default::default()
                },
                CodeCase {
                    file: "../not-an-authored-candidate.gd".into(),
                    ..Default::default()
                },
            ],
            ..Default::default()
        });
        let original = repository::run_dir(&files, &run.id)?;
        fs::create_dir_all(&original)?;
        let media = original.join("fixture.png");
        image::RgbaImage::from_pixel(64, 64, image::Rgba([20, 70, 140, 255])).save(&media)?;
        run.evidence.push(Evidence {
            id: "d1791f5b-1ec4-40aa-9b72-5145eacb5b9d".into(),
            file: "fixture.png".into(),
            sha256: file_hash(&media)?.context("Missing synthetic media")?,
            kind: "image".into(),
            point: "selection:capture".into(),
            start: 0.0,
            end: 0.0,
            references: vec![Reference {
                path: "res://a.gd".into(),
                node: "".into(),
                symbol: "".into(),
                source: "author".into(),
            }],
            state: json!({}),
        });
        let sources = frozen_sources(&run)?;
        assert!(matches!(sources, Cow::Borrowed(_)));
        assert!(std::ptr::eq(sources.as_ref(), &run.snapshot));

        let code = temp.path().join("code");
        let visual = temp.path().join("visual");
        fs::create_dir(&code)?;
        fs::create_dir(&visual)?;
        let record = json!({"active":true});
        freeze_repair(&files, &code, &run, &record)?;
        run.kind = "visual".into();
        freeze_repair(&files, &visual, &run, &record)?;
        run.kind = "code".into();
        let sub = format!(".beaver-context/validation/repairs/{}", run.id);
        let code = code.join(&sub);
        let visual = visual.join(sub);
        let b = code.join("source/b.gd");
        let original_b = fs::read(&b)?;
        assert!(!visual.join("source/b.gd").exists());
        for path in ["source/a.gd", "source/tests/check.gd"] {
            assert_eq!(fs::read(code.join(path))?, fs::read(visual.join(path))?);
        }
        let media_path = format!("media/{}.png", run.evidence[0].id);
        assert_eq!(fs::read(code.join(&media_path))?, fs::read(&media)?);
        assert_eq!(fs::read(visual.join(media_path))?, fs::read(&media)?);

        let blob = files.blob(&run.snapshot["b.gd"])?;
        fs::write(&blob, vec![b'x'; original_b.len()])?;
        let error = freeze_repair(&files, &temp.path().join("code"), &run, &record).unwrap_err();
        assert!(error.to_string().contains("快照内容缺失或损坏"));
        assert_eq!(fs::read(&b)?, original_b);
        fs::remove_file(blob)?;
        assert!(freeze_repair(&files, &temp.path().join("code"), &run, &record).is_err());
        assert_eq!(fs::read(b)?, original_b);
        run.evidence[0].references[0].path = "../not-an-authored-candidate.gd".into();
        assert!(frozen_sources(&run)
            .unwrap_err()
            .to_string()
            .contains("Invalid project relative path"));
        Ok(())
    }
}
