use super::{read, verify, INTEGRITY_ERROR, MAX_IMAGE};
use crate::{
    asset_feedback::Submission,
    asset_submission,
    asset_task::{self, Frame, Reference},
    files::Files,
    project_storage::ProjectStore,
    store::Store,
};
use anyhow::{Context, Result};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    fs::{self, FileTimes, OpenOptions},
    io::{self, Cursor, Seek, SeekFrom, Write},
    path::Path,
};

fn fixture<T>(
    work: impl FnOnce(&mut Store, &Files, Reference, &Path, Vec<u8>) -> Result<T>,
) -> Result<T> {
    let root = tempfile::tempdir()?;
    fs::write(root.path().join("project.godot"), "config_version=5\n")?;
    let runtime = ProjectStore::initialize(root.path(), "asset-project")?.into_runtime();
    let db = runtime.store();
    let mut store = db.lock().unwrap();
    let files = runtime.files();
    let session = "preview-session";
    let task = "asset-task";
    let mut state = asset_task::enable(
        &store,
        &json!({"id":task,"projectId":"asset-project","status":"running"}),
    )?;
    state.session_id = Some(session.into());
    asset_task::save(&store, &state)?;
    let mut image = Cursor::new(Vec::new());
    image::RgbImage::from_pixel(64, 64, image::Rgb([10, 20, 30]))
        .write_to(&mut image, image::ImageFormat::Png)?;
    let bytes = image.into_inner();
    let reference_id = "reference";
    let image_path = files.observer_reference_location(task, reference_id)?;
    let path = files.resolve_observer_reference(task, reference_id, &image_path)?;
    fs::create_dir_all(path.parent().context("Missing reference directory")?)?;
    fs::write(&path, &bytes)?;
    let reference = Reference {
        id: reference_id.into(),
        task_id: task.into(),
        project_id: state.project_id,
        frame: Frame {
            id: "frame".into(),
            session_id: session.into(),
            generation: "generation".into(),
            scene_revision: 1,
            view_revision: 1,
            captured_at: 1,
            width: 64,
            height: 64,
            view_matrix: [0.0; 16],
            projection_matrix: [0.0; 16],
        },
        pick: None,
        image_path,
        sha256: format!("{:x}", Sha256::digest(&bytes)),
        used: false,
    };
    store.put("asset-reference", reference_id, &reference)?;
    work(&mut store, &files, reference, &path, bytes)
}

fn replace_last_byte(path: &Path, last: u8) -> Result<()> {
    let modified = fs::metadata(path)?.modified()?;
    let mut file = OpenOptions::new().write(true).open(path)?;
    file.seek(SeekFrom::End(-1))?;
    file.write_all(&[last ^ 1])?;
    file.set_times(FileTimes::new().set_modified(modified))?;
    Ok(())
}

#[test]
fn observer_reference_verifier_keeps_file_bounds_scope_and_read_errors() -> Result<()> {
    fixture(|_, files, mut reference, path, bytes| {
        verify(files, &reference)?;
        assert_eq!(read(files, &reference)?, bytes);
        let mut wrong_location = reference.clone();
        wrong_location.image_path = files.observer_reference_location("other", &reference.id)?;
        assert_eq!(
            verify(files, &wrong_location).unwrap_err().to_string(),
            read(files, &wrong_location).unwrap_err().to_string()
        );
        replace_last_byte(path, *bytes.last().unwrap())?;
        assert_eq!(
            verify(files, &reference).unwrap_err().to_string(),
            INTEGRITY_ERROR
        );

        // This guard authenticates compressed bytes, not PNG decoding.
        let mut at_limit = bytes;
        at_limit.resize(MAX_IMAGE, 0);
        reference.sha256 = format!("{:x}", Sha256::digest(&at_limit));
        fs::write(path, &at_limit)?;
        verify(files, &reference)?;
        assert_eq!(read(files, &reference)?, at_limit);
        OpenOptions::new()
            .append(true)
            .open(path)?
            .write_all(&[0])?;
        assert_eq!(
            verify(files, &reference).unwrap_err().to_string(),
            read(files, &reference).unwrap_err().to_string()
        );
        fs::rename(path, path.with_extension("moved"))?;
        let missing = verify(files, &reference).unwrap_err();
        assert_eq!(
            missing.downcast_ref::<io::Error>().map(io::Error::kind),
            Some(io::ErrorKind::NotFound)
        );
        assert_eq!(
            missing.to_string(),
            read(files, &reference).unwrap_err().to_string()
        );
        Ok(())
    })
}

#[test]
fn asset_feedback_submission_verifies_current_image_before_pinning_it() -> Result<()> {
    fixture(|store, files, reference, path, bytes| {
        let request = Submission {
            id: reference.task_id.clone(),
            feedback_id: "feedback".into(),
            timing: "now".into(),
            text: "Adjust the scene".into(),
            reference_id: reference.id.clone(),
            annotations: Vec::new(),
        };
        let submit = |store: &mut Store, input| {
            asset_submission::submit(store, files, input, None, &json!([]), &json!([]))
        };
        replace_last_byte(path, *bytes.last().unwrap())?;
        assert_eq!(
            submit(store, request.clone()).unwrap_err().to_string(),
            INTEGRITY_ERROR
        );
        assert!(asset_task::get(store, &request.id)?.feedback.is_empty());
        assert!(
            !store
                .get::<Reference>("asset-reference", &reference.id)?
                .unwrap()
                .used
        );
        fs::write(path, &bytes)?;
        let accepted = submit(store, request.clone())?;
        assert_eq!(accepted.status, "received");
        assert!(accepted.reference.used);
        assert_eq!(read(files, &accepted.reference)?, bytes);

        replace_last_byte(path, *bytes.last().unwrap())?;
        let replay = submit(store, request.clone())?;
        assert_eq!(replay.fingerprint, accepted.fingerprint);
        assert_eq!(
            submit(
                store,
                Submission {
                    feedback_id: "new-feedback".into(),
                    ..request
                }
            )
            .unwrap_err()
            .to_string(),
            INTEGRITY_ERROR
        );
        Ok(())
    })
}
