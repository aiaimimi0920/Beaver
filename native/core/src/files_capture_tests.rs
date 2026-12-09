use super::{commit, stage, Files};
use crate::files::file_hash;
use anyhow::Result;
use std::{
    fs::{self, File, FileTimes},
    io::{self, Read},
    path::{Path, PathBuf},
    time::{Duration, SystemTime},
};

const NAME: &str = "mesh.bin";

struct Fixture {
    _temp: tempfile::TempDir,
    project: PathBuf,
    blobs: PathBuf,
    files: Files,
}

impl Fixture {
    fn new() -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let project = temp.path().join("project");
        let files = Files::new(temp.path().join("storage"));
        let blobs = files.blob_directory()?;
        fs::create_dir(&project)?;
        fs::create_dir_all(&blobs)?;
        Ok(Self {
            _temp: temp,
            project,
            blobs,
            files,
        })
    }

    fn source(&self) -> PathBuf {
        self.project.join(NAME)
    }
}

struct Counted<R>(R, u64);

impl<R: Read> Read for Counted<R> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        let n = self.0.read(buffer)?;
        self.1 += n as u64;
        Ok(n)
    }
}

fn set_modified(path: &Path, time: SystemTime) -> Result<()> {
    File::options()
        .write(true)
        .open(path)?
        .set_times(FileTimes::new().set_modified(time))?;
    Ok(())
}

#[test]
fn fresh_capture_digests_one_staging_stream_and_stores_the_same_bytes() -> Result<()> {
    const SIZE: u64 = 32 * 1024 * 1024;
    const SHA256: &str = "edeadec8f638055689d5be63b4bcf2654fb64bf91fb6651e9a924f052a9c7db0";
    let f = Fixture::new()?;
    io::copy(
        &mut io::repeat(0xa5).take(SIZE),
        &mut File::create(f.source())?,
    )?;

    let mut source = Counted(File::open(f.source())?, 0);
    let staged = stage(&mut source, &f.blobs, Some(SIZE))?;
    assert_eq!(source.1, SIZE);
    assert_eq!(staged.bytes, SIZE);
    assert_eq!(staged.hash, SHA256);
    assert_eq!(fs::metadata(staged.file.path())?.len(), SIZE);
    // Capture now needs this stream and one independent source hash in commit,
    // instead of those two streams plus a full scratch-file reread.
    let hash = commit(&f.files, &f.project, NAME, None, staged, Some(SIZE))?;
    assert_eq!(hash, SHA256);
    assert_eq!(file_hash(&f.files.blob(&hash)?)?.as_deref(), Some(SHA256));
    assert_eq!(fs::read_dir(&f.blobs)?.count(), 1);
    Ok(())
}

#[test]
fn fresh_capture_rejects_source_changes_even_with_same_size_and_mtime() -> Result<()> {
    let f = Fixture::new()?;
    fs::write(f.source(), "original")?;
    let before = fs::metadata(f.source())?;
    let staged = stage(&mut File::open(f.source())?, &f.blobs, None)?;
    fs::write(f.source(), "changed!")?;
    set_modified(&f.source(), before.modified()?)?;
    let after = fs::metadata(f.source())?;
    assert_eq!(before.len(), after.len());
    assert_eq!(before.modified()?, after.modified()?);
    let error = commit(&f.files, &f.project, NAME, None, staged, None).unwrap_err();
    assert!(
        error.to_string().contains("文件在快照时发生变化"),
        "{error}"
    );
    assert_eq!(fs::read_dir(&f.blobs)?.count(), 0);
    Ok(())
}

#[test]
fn fresh_capture_revalidates_the_winning_blob_without_overwriting_it() -> Result<()> {
    for (bytes, correct) in [("original", true), ("corrupt!", false)] {
        let f = Fixture::new()?;
        fs::write(f.source(), "original")?;
        let staged = stage(&mut File::open(f.source())?, &f.blobs, None)?;
        let destination = f.files.blob(&staged.hash)?;
        fs::write(&destination, bytes)?;
        set_modified(
            &destination,
            SystemTime::UNIX_EPOCH + Duration::from_secs(1_600_000_000),
        )?;
        let retained_time = fs::metadata(&destination)?.modified()?;

        let committed = commit(&f.files, &f.project, NAME, None, staged, None);
        if correct {
            assert_eq!(file_hash(&destination)?.as_ref(), Some(&committed?));
        } else {
            let error = committed.unwrap_err();
            assert!(error.to_string().contains("已有快照内容损坏"), "{error}");
        }
        assert_eq!(fs::read_to_string(&destination)?, bytes);
        assert_eq!(fs::metadata(&destination)?.modified()?, retained_time);
        assert_eq!(fs::read_dir(&f.blobs)?.count(), 1);
    }
    Ok(())
}

#[test]
fn fresh_capture_refuses_changed_scratch_and_over_limit_capture() -> Result<()> {
    let f = Fixture::new()?;
    fs::write(f.source(), "original")?;
    let staged = stage(&mut File::open(f.source())?, &f.blobs, None)?;
    fs::write(staged.file.path(), "unexpected size")?;
    let error = commit(&f.files, &f.project, NAME, None, staged, None).unwrap_err();
    assert!(
        error.to_string().contains("快照临时文件在提交前发生变化"),
        "{error}"
    );
    assert_eq!(fs::read_dir(&f.blobs)?.count(), 0);

    let mut source = Counted(File::open(f.source())?, 0);
    assert!(stage(&mut source, &f.blobs, Some(4)).is_err());
    assert_eq!(source.1, 5);
    assert_eq!(fs::read_dir(&f.blobs)?.count(), 0);
    Ok(())
}
