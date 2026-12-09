use super::*;
use crate::validation::test_support::Fixture;
use serde_json::json;
use std::{fs, io::Cursor, path::PathBuf};

fn setup() -> Result<(Fixture, PathBuf, Run)> {
    let mut fixture = Fixture::new()?;
    let flow = fixture.flow()?;
    let run = fixture.run(Some(flow))?;
    let output = fixture._temp.path().join("renderer-output");
    fs::create_dir(&output)?;
    Ok((fixture, output, run))
}

fn screenshot(path: &Path, width: u32) -> Result<()> {
    image::RgbImage::from_pixel(width, 64, image::Rgb([27, 38, 133])).save(path)?;
    Ok(())
}

fn frame(file: &str, point: &str) -> Value {
    json!({
        "file":file, "point":point, "start":0.0, "end":0.25,
        "references":[{"path":"game.gd","node":"Game","symbol":"play","source":"author"}],
        "state":{"scene":"res://game.tscn","step":"before","frame":12}
    })
}

fn write_record(output: &Path, record: &Value) -> Result<()> {
    fs::write(output.join("record.json"), serde_json::to_vec(record)?)?;
    Ok(())
}

#[test]
fn final_snapshot_freezes_the_same_visual_receipts_and_timeline() -> Result<()> {
    let (_fixture, output, mut run) = setup()?;
    collect(&output, &mut run)?;
    assert!(run.evidence.is_empty());
    let first = frame("frame-00000.png", "before:capture");
    let second = frame("frame-00001.png", "after:capture");
    screenshot(&output.join("frame-00000.png"), 64)?;
    screenshot(&output.join("frame-00001.png"), 64)?;
    write_record(
        &output,
        &json!({"complete":false,"completedSteps":1,"evidence":[first]}),
    )?;
    collect(&output, &mut run)?;
    let published = run.evidence[0].id.clone();
    assert_eq!(run.completed_steps, 1);
    let complete = json!({"complete":true,"completedSteps":2,"evidence":[first,second],
        "duration":2.5,"events":[{"step":"before","time":0},{"step":"after","time":2}]});
    write_record(&output, &complete)?;
    let snapshot = finish(&output, &mut run)?.context("missing final snapshot")?;
    write_record(
        &output,
        &json!({"complete":false,"duration":13,"evidence":[]}),
    )?;
    assert_eq!(snapshot, complete);
    assert_eq!(run.completed_steps, 2);
    assert_eq!(run.evidence[0].id, published);
    assert_eq!(run.evidence[1].point, "after:capture");
    assert_eq!(run.evidence[1].references[0].symbol, "play");
    assert_eq!(
        run.evidence[1].sha256,
        crate::files::file_hash(&output.join(&run.evidence[1].file))?.unwrap()
    );
    Ok(())
}

#[test]
fn final_snapshot_cannot_remove_or_relabel_registered_frames() -> Result<()> {
    let (_fixture, output, mut run) = setup()?;
    screenshot(&output.join("frame.png"), 64)?;
    let before = frame("frame.png", "before:capture");
    write_record(&output, &json!({"completedSteps":1,"evidence":[before]}))?;
    collect(&output, &mut run)?;
    let registered = serde_json::to_value(&run.evidence)?;
    for (items, cause) in [
        (json!([]), "removed a published frame"),
        (
            json!([frame("frame.png", "after:capture")]),
            "changed a published frame",
        ),
        (json!([before, before]), "Duplicate capture file"),
    ] {
        write_record(
            &output,
            &json!({"complete":true,"completedSteps":2,"evidence":items}),
        )?;
        assert!(finish(&output, &mut run)
            .unwrap_err()
            .to_string()
            .contains(cause));
        assert_eq!(serde_json::to_value(&run.evidence)?, registered);
        assert_eq!(run.completed_steps, 1);
    }
    Ok(())
}

#[test]
fn wrong_size_or_incomplete_png_is_never_registered_even_in_a_batch() -> Result<()> {
    let (_fixture, output, mut run) = setup()?;
    screenshot(&output.join("valid.png"), 64)?;
    let path = output.join("bad.png");
    screenshot(&path, 32)?;
    write_record(
        &output,
        &json!({"complete":true,"completedSteps":2,
            "evidence":[frame("valid.png","before:capture"),frame("bad.png","after:capture")]}),
    )?;
    let error = finish(&output, &mut run).unwrap_err();
    assert!(error.to_string().contains("Evidence resolution changed"));
    assert!(run.evidence.is_empty());
    let good = fs::read(output.join("valid.png"))?;
    let idat = good.windows(4).position(|bytes| bytes == b"IDAT").unwrap();
    fs::write(path, &good[..idat + 6])?;
    let error = finish(&output, &mut run).unwrap_err();
    assert!(error
        .to_string()
        .contains("Could not verify captured PNG bad.png"));
    assert!(run.evidence.is_empty());
    assert_eq!(run.completed_steps, 0);
    Ok(())
}

#[test]
fn whole_final_record_has_an_exact_byte_limit() -> Result<()> {
    let clean = br#"{"complete":true,"evidence":[]}"#;
    assert_eq!(parse(&clean[..], clean.len() as u64)?["complete"], true);
    let mut with_trailing = clean.to_vec();
    with_trailing.extend([b' '; 64]);
    let mut source = Cursor::new(with_trailing);
    let error = parse(&mut source, clean.len() as u64).unwrap_err();
    assert_eq!(
        error.to_string(),
        "Visual capture record exceeds size limit"
    );
    assert_eq!(source.position(), clean.len() as u64 + 1);
    Ok(())
}

#[test]
fn visual_progress_reuses_only_identical_successfully_applied_bytes() -> Result<()> {
    let (fixture, output, mut run) = setup()?;
    let mut progress = ProgressReader::default();
    let path = output.join("record.json");
    assert!(!progress.collect(&output, &mut run)?);
    screenshot(&output.join("first.png"), 64)?;
    let first = frame("first.png", "before:capture");
    let mut record = json!({"complete":false,"completedSteps":1,"evidence":[first]});
    write_record(&output, &record)?;
    let prior = fs::read(&path)?;
    assert!(progress.collect(&output, &mut run)?);
    let id = run.evidence[0].id.clone();
    assert!(!progress.collect(&output, &mut run)?);

    record["completedSteps"] = json!(2);
    write_record(&output, &record)?;
    let updated = fs::read(&path)?;
    assert_eq!(prior.len(), updated.len());
    assert_ne!(prior, updated);
    assert!(progress.collect(&output, &mut run)?);
    assert_eq!(run.completed_steps, 2);
    assert!(!progress.collect(&output, &mut run)?);

    for invalid in [b"not JSON".as_slice(), b"{}".as_slice()] {
        fs::write(&path, invalid)?;
        assert!(progress.collect(&output, &mut run).is_err());
        assert!(progress.collect(&output, &mut run).is_err());
        fs::write(&path, &updated)?;
        assert!(progress.collect(&output, &mut run)?);
        assert!(!progress.collect(&output, &mut run)?);
    }

    let staged = output.join("record.saved");
    fs::rename(&path, &staged)?;
    // On Windows an open of a directory may fail before the regular-file guard.
    fs::create_dir(&path)?;
    assert!(progress.collect(&output, &mut run).is_err());
    fs::remove_dir(&path)?;
    assert!(!progress.collect(&output, &mut run)?);
    fs::rename(&staged, &path)?;
    assert!(progress.collect(&output, &mut run)?);
    assert_eq!(run.evidence[0].id, id);

    let mut restarted = fixture.run(run.flow.clone())?;
    assert!(ProgressReader::default().collect(&output, &mut restarted)?);
    assert_eq!(restarted.completed_steps, 2);
    assert_eq!(restarted.evidence.len(), 1);
    assert_eq!(restarted.evidence[0].sha256, run.evidence[0].sha256);
    Ok(())
}

#[test]
fn visual_progress_retries_asset_verification_and_never_replaces_final_validation() -> Result<()> {
    let (_fixture, output, mut run) = setup()?;
    let mut progress = ProgressReader::default();
    let item = frame("late.png", "before:capture");
    let mut record = json!({"complete":false,"completedSteps":1,"evidence":[item]});
    write_record(&output, &record)?;
    assert!(progress.collect(&output, &mut run).is_err());
    assert!(progress.collect(&output, &mut run).is_err());
    assert!(run.evidence.is_empty());

    screenshot(&output.join("late.png"), 64)?;
    assert!(progress.collect(&output, &mut run)?);
    assert!(!progress.collect(&output, &mut run)?);
    record["evidence"][0]["point"] = json!("after:capture");
    write_record(&output, &record)?;
    assert!(progress.collect(&output, &mut run)?);
    assert!(!progress.collect(&output, &mut run)?);
    assert!(finish(&output, &mut run)
        .unwrap_err()
        .to_string()
        .contains("Final visual record changed a published frame"));
    assert_eq!(run.evidence[0].point, "before:capture");
    Ok(())
}

#[test]
fn unchanged_progress_preserves_published_asset_verification_boundaries() -> Result<()> {
    let (fixture, _output, mut run) = setup()?;
    let output = repository::run_dir(&fixture.files, &run.id)?;
    fs::create_dir_all(&output)?;
    let png = output.join("published.png");
    screenshot(&png, 64)?;
    write_record(
        &output,
        &json!({"complete":false,"completedSteps":1,
            "evidence":[frame("published.png", "before:capture")]}),
    )?;
    let mut progress = ProgressReader::default();
    assert!(progress.collect(&output, &mut run)?);
    let receipt = run.evidence[0].clone();
    assert_eq!(
        crate::validation::evidence::media_path(&fixture.files, &run, &receipt.id)?,
        png
    );

    fs::write(&png, b"replacement bytes")?;
    collect(&output, &mut run)?;
    assert!(!progress.collect(&output, &mut run)?);
    assert_eq!(run.evidence[0].sha256, receipt.sha256);
    assert!(crate::validation::evidence::media_path(&fixture.files, &run, &receipt.id).is_err());

    fs::remove_file(&png)?;
    collect(&output, &mut run)?;
    assert!(!progress.collect(&output, &mut run)?);
    assert_eq!(run.evidence[0].sha256, receipt.sha256);
    assert!(crate::validation::evidence::media_path(&fixture.files, &run, &receipt.id).is_err());
    Ok(())
}
