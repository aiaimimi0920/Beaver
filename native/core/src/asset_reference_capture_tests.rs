use super::*;
use crate::project_storage::ProjectStore;
use serde_json::{json, Value};
use std::{io::Cursor, path::PathBuf};

const TASK: &str = "current-task";
const OLDER: &str = "older-task";

fn fixture(work: impl FnOnce(&Store, &Files, &Frame, &[u8]) -> Result<()>) -> Result<()> {
    let root = tempfile::tempdir()?;
    fs::write(root.path().join("project.godot"), "config_version=5\n")?;
    let runtime = ProjectStore::initialize(root.path(), "asset-project")?.into_runtime();
    let db = runtime.store();
    let store = db.lock().unwrap();
    let files = runtime.files();
    let mut state = asset_task::enable(
        &store,
        &json!({"id":TASK,"projectId":"asset-project","status":"running"}),
    )?;
    state.session_id = Some("session".into());
    asset_task::save(&store, &state)?;
    let frame = Frame {
        id: "new-frame".into(),
        session_id: "session".into(),
        generation: "generation".into(),
        scene_revision: 1,
        view_revision: 1,
        captured_at: 100,
        width: 64,
        height: 64,
        view_matrix: [0.0; 16],
        projection_matrix: [0.0; 16],
    };
    let mut png = Cursor::new(Vec::new());
    image::RgbImage::from_pixel(64, 64, image::Rgb([19, 71, 87]))
        .write_to(&mut png, image::ImageFormat::Png)?;
    work(&store, &files, &frame, &png.into_inner())
}

struct History<'a> {
    store: &'a Store,
    files: &'a Files,
    frame: &'a Frame,
    png: &'a [u8],
}

impl History<'_> {
    fn add(
        &self,
        task: &str,
        id: &str,
        captured_at: u64,
        used: bool,
        write_image: bool,
    ) -> Result<PathBuf> {
        let location = self.files.observer_reference_location(task, id)?;
        let path = self.files.resolve_observer_reference(task, id, &location)?;
        if write_image {
            fs::create_dir_all(path.parent().unwrap())?;
            fs::write(&path, self.png)?;
        }
        let mut frame = self.frame.clone();
        frame.captured_at = captured_at;
        let record = Reference {
            id: id.into(),
            task_id: task.into(),
            project_id: "asset-project".into(),
            frame,
            pick: None,
            image_path: location,
            sha256: format!("{:x}", Sha256::digest(self.png)),
            used,
        };
        self.store.put("asset-reference", id, &record)?;
        Ok(path)
    }
}

#[test]
fn capture_scans_old_rows_then_prunes_only_current_unused_in_stable_order() -> Result<()> {
    fixture(|store, files, frame, png| {
        let history = History {
            store,
            files,
            frame,
            png,
        };
        let foreign = history.add(OLDER, "foreign", 0, false, true)?;
        let pinned = history.add(TASK, "pinned", 0, true, true)?;
        let mut unused = vec![];
        for i in 0..9 {
            let tick = if i % 2 == 0 { 2 } else { 1 };
            unused.push(history.add(TASK, &format!("unused-{i}"), tick, false, true)?);
        }

        // Same older SQLite rowid. The other task's invalid record must not be
        // skipped by retention, and no image may be removed during the scan.
        store.put(
            "asset-reference",
            "foreign",
            &json!({"id":"foreign","taskId":OLDER}),
        )?;
        let before = store.list::<Value>("asset-reference")?;
        let mut wrong_dimensions = frame.clone();
        wrong_dimensions.width += 1;
        let error = capture(store, files, TASK, wrong_dimensions, png).unwrap_err();
        assert_eq!(error.to_string(), "Frame dimensions do not match pixels");
        let error = capture(store, files, TASK, frame.clone(), png).unwrap_err();
        assert!(error.is::<serde_json::Error>());
        assert_eq!(store.list::<Value>("asset-reference")?, before);
        assert!(unused.iter().all(|path| path.is_file()));
        assert!(asset_task::get(store, TASK)?.last_frame.is_none());

        history.add(OLDER, "foreign", 0, false, false)?;
        let reference = capture(store, files, TASK, frame.clone(), png)?;
        assert_eq!(reference.frame, *frame);
        assert_eq!(read(files, &reference)?, png);
        assert_eq!(
            asset_task::get(store, TASK)?.last_frame.unwrap().id,
            reference.id
        );
        assert_eq!(fs::read(pinned)?, png);
        assert_eq!(fs::read(foreign)?, png);
        for (i, path) in unused.iter().enumerate() {
            // Equal timestamps keep the prior SQLite rowid-descending order.
            assert_eq!(path.is_file(), ![5, 7].contains(&i));
        }
        let retained = store.list::<Reference>("asset-reference")?;
        assert_eq!(
            retained
                .iter()
                .filter(|r| r.task_id == TASK && !r.used)
                .count(),
            8
        );
        Ok(())
    })
}

#[test]
fn capture_still_prunes_unused_rows_before_reporting_used_limit() -> Result<()> {
    fixture(|store, files, frame, png| {
        let history = History {
            store,
            files,
            frame,
            png,
        };
        let limit = 2 * asset_task::MAX_FEEDBACK + 4;
        for i in 0..limit {
            history.add(TASK, &format!("pinned-{i}"), 0, true, false)?;
        }
        let unused: Vec<_> = (0..9)
            .map(|i| history.add(TASK, &format!("unused-{i}"), i, false, true))
            .collect::<Result<_>>()?;
        let error = capture(store, files, TASK, frame.clone(), png).unwrap_err();
        assert_eq!(error.to_string(), "Task reference retention limit reached");
        assert!(!unused[0].exists() && !unused[1].exists());
        assert!(unused[2..].iter().all(|path| path.is_file()));
        let retained = store.list::<Reference>("asset-reference")?;
        assert_eq!(retained.len(), limit + 7);
        assert_eq!(retained.iter().filter(|r| r.used).count(), limit);
        assert!(asset_task::get(store, TASK)?.last_frame.is_none());
        Ok(())
    })
}

#[test]
fn plain_capture_checks_idat_and_dimensions_before_retaining_exact_png() -> Result<()> {
    fixture(|store, files, frame, png| {
        let size = (frame.width, frame.height);
        assert!(plain_capture_pixels(png, size)?);
        let mut damaged_crc = png.to_vec();
        let idat_len = u32::from_be_bytes(png[33..37].try_into()?) as usize;
        damaged_crc[41 + idat_len] ^= 1;
        for bytes in [&damaged_crc[..], &png[..(41 + idat_len / 2)]] {
            assert!(plain_capture_pixels(bytes, size).is_err());
            let expected = decode(bytes).unwrap_err();
            let error = capture(store, files, TASK, frame.clone(), bytes).unwrap_err();
            assert_eq!(format!("{error:#}"), format!("{expected:#}"));
            assert!(store.list::<Reference>("asset-reference")?.is_empty());
            assert!(asset_task::get(store, TASK)?.last_frame.is_none());
        }
        assert!(store
            .list::<Value>(&format!("framework-observation/{TASK}"))?
            .is_empty());
        let mut wrong = frame.clone();
        wrong.height -= 1;
        assert_eq!(
            capture(store, files, TASK, wrong, png)
                .unwrap_err()
                .to_string(),
            "Frame dimensions do not match pixels"
        );
        let saved = capture(store, files, TASK, frame.clone(), png)?;
        assert_eq!(saved.sha256, format!("{:x}", Sha256::digest(png)));
        assert_eq!(read(files, &saved)?, png);
        let location = files.resolve_observer_reference(TASK, &saved.id, &saved.image_path)?;
        assert_eq!(fs::read(location)?, png);
        assert_eq!(
            asset_task::get(store, TASK)?.last_frame.unwrap().id,
            saved.id
        );
        Ok(())
    })
}

#[test]
fn capture_preserves_trailing_png_metadata_and_keeps_existing_fallback() -> Result<()> {
    fixture(|store, files, frame, _| {
        let mut with_text = Vec::new();
        {
            let mut encoder = png::Encoder::new(&mut with_text, frame.width, frame.height);
            encoder.set_color(png::ColorType::Rgba);
            let mut writer = encoder.write_header()?;
            writer.write_image_data(
                &[17, 65, 91, 255].repeat((frame.width * frame.height) as usize),
            )?;
            writer.write_text_chunk(&png::text_metadata::TEXtChunk::new(
                "Note".to_owned(),
                "retained after IDAT".to_owned(),
            ))?;
            writer.finish()?;
        }
        assert!(with_text.windows(4).any(|chunk| chunk == b"tEXt"));
        assert!(plain_capture_pixels(
            &with_text,
            (frame.width, frame.height)
        )?);
        assert_eq!(decode(&with_text)?.width(), frame.width);
        let saved = capture(store, files, TASK, frame.clone(), &with_text)?;
        assert_eq!(read(files, &saved)?, with_text);

        let mut grayscale = Cursor::new(Vec::new());
        image::GrayImage::from_pixel(frame.width, frame.height, image::Luma([41]))
            .write_to(&mut grayscale, image::ImageFormat::Png)?;
        let grayscale = grayscale.into_inner();
        assert!(!plain_capture_pixels(
            &grayscale,
            (frame.width, frame.height)
        )?);
        let saved = capture(store, files, TASK, frame.clone(), &grayscale)?;
        assert_eq!(saved.sha256, format!("{:x}", Sha256::digest(&grayscale)));
        assert_eq!(read(files, &saved)?, grayscale);
        Ok(())
    })
}
