use super::*;

#[test]
fn check_context_reuses_exact_owned_bytes_for_each_private_file() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let value = json!({
        "protocolVersion":1,
        "snapshot":{"assets/scene.gd":"digest","对象":"another-digest"},
        "attemptInputs":[{"manifest":{"assets/scene.gd":"same"}},{"unknown":[u64::MAX,-0.0,null,true,"🦫\""]}]
    });
    let expected = serde_json::to_vec(&value)?;
    let mut context = CheckContext::Pending(value);
    let first = context.bytes()?.as_ptr();
    for name in ["rule-one.json", "rule-two.json", "rule-three.json"] {
        let file = temp.path().join(name);
        let current = context.bytes()?;
        assert_eq!(current.as_ptr(), first);
        std::fs::write(&file, current)?;
        assert_eq!(std::fs::read(file)?, expected);
    }
    assert!(matches!(context, CheckContext::Encoded(_)));
    Ok(())
}

fn pinned(temp: &tempfile::TempDir) -> Result<Command> {
    // Never run real adapters in these ownership tests. A plain file verifies
    // against its pin, but would fail to spawn if a gate were accidentally skipped.
    let path = temp.path().join("must-not-spawn.bin");
    std::fs::write(&path, "synthetic pin")?;
    Ok(Command {
        executable: path.to_string_lossy().into_owned(),
        sha256: file_hash_limited(&path, None)?.unwrap(),
        args: vec![],
        timeout_seconds: 1,
        files: BTreeMap::new(),
    })
}

#[test]
fn check_context_is_not_encoded_before_pin_or_cancellation_gate() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let mut command = pinned(&temp)?;
    let mut context = CheckContext::Pending(json!({"protocolVersion":1}));
    let cancelled = AtomicBool::new(true);
    let error = run_check(&command, temp.path(), &mut context, &cancelled).unwrap_err();
    assert!(error.to_string().contains("Operation cancelled"));
    assert!(matches!(context, CheckContext::Pending(_)));

    command.sha256 = "0".repeat(64);
    let active = AtomicBool::new(false);
    let error = run_check(&command, temp.path(), &mut context, &active).unwrap_err();
    assert!(error.to_string().contains("Pinned adapter file changed"));
    assert!(matches!(context, CheckContext::Pending(_)));
    Ok(())
}

#[test]
fn check_context_write_failure_stops_dispatch_and_cleans_private_file() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let command = pinned(&temp)?;
    let cancelled = AtomicBool::new(false);
    let mut context_path = None;
    let expected = "simulated write failure";
    let error = run_writing_context(&command, temp.path(), &cancelled, |path| {
        context_path = Some(path.to_owned());
        std::fs::write(path, b"{ incomplete")?;
        Err(std::io::Error::new(std::io::ErrorKind::WriteZero, expected).into())
    })
    .unwrap_err();
    assert_eq!(error.to_string(), expected);
    let path = context_path.expect("context file path was handed to private writer");
    assert!(!path.exists());
    assert!(!path.parent().unwrap().exists());
    Ok(())
}
