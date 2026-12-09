use super::{publish, Output};
use crate::files::file_hash;
use anyhow::Result;
use serde_json::{json, Value};
use std::{fs, io::ErrorKind};

#[test]
fn replacement_keeps_destination_refusal_ahead_of_a_bad_staged_source() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("workspace");
    fs::create_dir(&root)?;
    let destination = root.join("model.blend");
    fs::write(&destination, b"kept revision")?;
    let directory = temp.path().join("not-a-staged-file");
    fs::create_dir(&directory)?;
    let absent = temp.path().join("missing-staged-file");
    let unapproved = Output {
        path: "model.blend".into(),
        expected_sha256: json!("0".repeat(64)),
    };
    let approved = Output {
        expected_sha256: json!(file_hash(&destination)?),
        ..unapproved.clone()
    };
    for source in [&directory, &absent] {
        let refused = publish(&root, &unapproved, source).unwrap_err();
        assert!(refused
            .to_string()
            .contains("File changed or overwrite not approved"));
    }
    assert_eq!(
        publish(&root, &approved, &directory)
            .unwrap_err()
            .to_string(),
        "Invalid or oversized staged output"
    );
    assert!(publish(&root, &approved, &absent)
        .unwrap_err()
        .downcast_ref::<std::io::Error>()
        .is_some_and(|error| error.kind() == ErrorKind::NotFound));
    assert_eq!(fs::read(&destination)?, b"kept revision");
    assert_eq!(fs::read_dir(root)?.count(), 1);
    Ok(())
}

#[test]
fn verified_replacement_and_nested_creation_keep_exact_bytes_and_authority() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path().join("workspace");
    fs::create_dir(&root)?;
    let source = temp.path().join("staged-file");
    fs::write(&source, b"exact new revision")?;
    let original = root.join("model.blend");
    fs::write(&original, b"exact old revision")?;
    let host_owned = root.join("beaver.runtime.json");
    fs::write(&host_owned, b"host settings")?;
    let denied = Output {
        path: "beaver.runtime.json".into(),
        expected_sha256: json!(file_hash(&host_owned)?),
    };
    assert!(publish(&root, &denied, &source)
        .unwrap_err()
        .to_string()
        .contains("configuration is read-only"));
    assert_eq!(fs::read(&host_owned)?, b"host settings");

    let replacement = Output {
        path: "model.blend".into(),
        expected_sha256: json!(file_hash(&original)?),
    };
    let new = Output {
        path: "layers/model.blend".into(),
        expected_sha256: Value::Null,
    };
    for output in [&replacement, &new] {
        let receipt = publish(&root, output, &source)?;
        let target = root.join(&output.path);
        assert_eq!(receipt["path"], output.path);
        assert_eq!(receipt["sha256"], json!(file_hash(&source)?));
        assert_eq!(receipt["bytes"], 18);
        assert_eq!(fs::read(target)?, b"exact new revision");
    }
    for output in [&replacement, &new] {
        assert!(publish(&root, output, &source)
            .unwrap_err()
            .to_string()
            .contains("File changed or overwrite not approved"));
    }
    assert_eq!(fs::read_dir(&root)?.count(), 3);
    assert_eq!(fs::read_dir(root.join("layers"))?.count(), 1);
    Ok(())
}
