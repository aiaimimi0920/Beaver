use super::*;
use std::io::{self, Cursor, Seek, SeekFrom, Write};

fn candidate(files: &Files, path: &str, bytes: &[u8]) -> Result<(Candidate, PathBuf)> {
    let hash = format!("{:x}", Sha256::digest(bytes));
    let file = files.blob(&hash)?;
    fs::create_dir_all(file.parent().context("Synthetic blob directory")?)?;
    fs::write(&file, bytes)?;
    Ok((
        Candidate {
            id: "synthetic-candidate".into(),
            task_id: "synthetic-task".into(),
            stage_id: "render".into(),
            template_id: "synthetic".into(),
            template_version: 1,
            input_candidates: vec![],
            attempt_ids: vec![],
            files: [(path.into(), hash)].into(),
            summary: String::new(),
            thread_id: "fixture-thread".into(),
            turn_id: "fixture-turn".into(),
            session_id: None,
            created_at: String::new(),
        },
        file,
    ))
}

#[test]
fn delivery_text_prefix_preserves_the_exact_bytes_but_checks_the_unseen_tail() -> Result<()> {
    let root = tempfile::tempdir()?;
    let files = Files::new(root.path().to_path_buf());
    let mut bytes = vec![b'x'; TEXT_PREVIEW_BYTES + 73];
    bytes[TEXT_PREVIEW_BYTES] = b'y';
    let path = "logs/review.LOG";
    let (record, frozen) = candidate(&files, path, &bytes)?;
    let result = read_text_preview(&files, &record, path)?;
    assert_eq!(result.bytes, &bytes[..TEXT_PREVIEW_BYTES]);
    assert_eq!(result.total_bytes, bytes.len());
    assert_eq!(read(&files, &record, path)?, bytes);

    let mut file = fs::OpenOptions::new().write(true).open(&frozen)?;
    file.seek(SeekFrom::End(-1))?;
    file.write_all(b"!")?;
    assert!(read_text_preview(&files, &record, path).is_err());
    assert!(read(&files, &record, path).is_err());
    file.set_len(TEXT_PREVIEW_BYTES as u64)?;
    assert!(read_text_preview(&files, &record, path).is_err());
    Ok(())
}

#[test]
fn delivery_text_prefix_leaves_unlisted_and_legacy_nontext_files_on_their_old_path() -> Result<()> {
    let root = tempfile::tempdir()?;
    let files = Files::new(root.path().to_path_buf());
    for path in ["portrait.png", ".log", "txt", "exports/hero.glb"] {
        let (record, _) = candidate(&files, path, b"fixtures only")?;
        assert!(read_text_preview(&files, &record, path).is_err());
        assert_eq!(read(&files, &record, path)?, b"fixtures only");
    }
    let (record, _) = candidate(&files, "notes.md", b"immutable text")?;
    assert!(read_text_preview(&files, &record, "other.md").is_err());
    let exact = read_text_preview(&files, &record, "notes.md")?;
    assert_eq!(
        (exact.bytes.as_slice(), exact.total_bytes),
        (&b"immutable text"[..], 14)
    );
    Ok(())
}

struct Fragmented {
    next: Cursor<Vec<u8>>,
    interrupt: bool,
}

impl Read for Fragmented {
    fn read(&mut self, output: &mut [u8]) -> io::Result<usize> {
        if std::mem::take(&mut self.interrupt) {
            return Err(ErrorKind::Interrupted.into());
        }
        let limit = output.len().min(7);
        self.next.read(&mut output[..limit])
    }
}

#[test]
fn delivery_text_prefix_bound_and_fragmented_reads_are_exact() -> Result<()> {
    let original = b"alpha beta gamma".to_vec();
    let sha = format!("{:x}", Sha256::digest(&original));
    let value = verified_text_prefix(
        Fragmented {
            next: Cursor::new(original.clone()),
            interrupt: true,
        },
        &sha,
        original.len(),
    )?;
    assert_eq!(value.bytes, original);
    let extra = io::repeat(b'x').take(MAX_INLINE_BYTES as u64 + 1);
    let result = verified_text_prefix(extra, &sha, MAX_INLINE_BYTES);
    assert!(result.is_err());
    Ok(())
}
