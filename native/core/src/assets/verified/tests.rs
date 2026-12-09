use super::*;
use std::{fs, io::Cursor};

fn sample() -> Vec<u8> {
    (0..3 * BLOCK + 31)
        .map(|index| ((index * 29 + index / 251) & 255) as u8)
        .collect()
}

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

#[test]
fn verified_reply_matches_generic_full_range_suffix_head_and_416() -> Result<()> {
    let temporary = tempfile::tempdir()?;
    let path = temporary.path().join("recording.webm");
    let source = sample();
    fs::write(&path, &source)?;
    let expected = sha(&source);
    let length = source.len() as u64;
    let start = BLOCK - 3;
    let end = BLOCK + 6;
    let crossing = format!("bytes={start}-{end}");
    for (range, head, status, content_range, body) in [
        (None, false, 200, None, &source[..]),
        (
            Some(crossing.as_str()),
            false,
            206,
            Some(format!("bytes {start}-{end}/{length}")),
            &source[start..=end],
        ),
        (
            Some("bytes=-11"),
            false,
            206,
            Some(format!("bytes {}-{}/{length}", length - 11, length - 1)),
            &source[source.len() - 11..],
        ),
        (
            Some(crossing.as_str()),
            true,
            206,
            Some(format!("bytes {start}-{end}/{length}")),
            &[][..],
        ),
        (None, true, 200, None, &[][..]),
        (
            Some("bytes=0-1,10-11"),
            false,
            416,
            Some(format!("bytes */{length}")),
            &[][..],
        ),
        (
            Some("bytes=-0"),
            true,
            416,
            Some(format!("bytes */{length}")),
            &[][..],
        ),
    ] {
        let actual = read(&path, &expected, range, head)?;
        let regular = crate::assets::read_asset(&path, range, head)?;
        assert_eq!(actual.status, status);
        assert_eq!(actual.content_range, content_range);
        assert_eq!(actual.bytes, body);
        assert_eq!(actual.status, regular.status);
        assert_eq!(actual.length, regular.length);
        assert_eq!(actual.content_range, regular.content_range);
        assert_eq!(actual.content_type, regular.content_type);
        assert_eq!(actual.bytes, regular.bytes);
    }
    Ok(())
}

struct Counted<R> {
    inner: R,
    bytes: usize,
}

impl<R: Read> Read for Counted<R> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        let count = self.inner.read(buffer)?;
        self.bytes += count;
        Ok(count)
    }
}

#[test]
fn logical_read_authenticates_all_bytes_without_a_second_body_pass() -> Result<()> {
    let temporary = tempfile::tempdir()?;
    let path = temporary.path().join("recording.webm");
    let source = sample();
    let length = source.len();
    let expected = sha(&source);
    fs::write(&path, &source)?;
    let start = BLOCK - 3;
    let end = 2 * BLOCK + 7;
    for (window, expected_body) in [
        (Some(0..length as u64), &source[..]),
        (Some(start as u64..end as u64), &source[start..end]),
        (None, &[]),
    ] {
        let mut wire = Counted {
            inner: File::open(&path)?,
            bytes: 0,
        };
        let body = authenticate(&mut wire, length as u64, &expected, window)?;
        assert_eq!(body, expected_body);
        assert_eq!(wire.bytes, length);
    }
    Ok(())
}

#[test]
fn rejects_tampered_bytes_on_either_side_of_the_window_even_for_head_and_416() -> Result<()> {
    let temporary = tempfile::tempdir()?;
    let path = temporary.path().join("recording.webm");
    let mut source = sample();
    let expected = sha(&source);
    for altered in [0, 5, source.len() - 1] {
        source[altered] ^= 1;
        fs::write(&path, &source)?;
        for (range, head) in [
            (None, false),
            (Some("bytes=3-7"), false),
            (None, true),
            (Some("bad-range"), false),
        ] {
            assert!(matches!(read(&path, &expected, range, head),
                Err(error) if error.to_string() == INTEGRITY_ERROR));
        }
        source[altered] ^= 1;
    }
    fs::write(&path, &source)?;
    assert_eq!(
        read(&path, &expected, Some("bytes=3-7"), false)?.bytes,
        &source[3..8]
    );
    Ok(())
}

#[test]
fn the_opened_file_length_allows_only_one_byte_of_growth_and_no_truncation() {
    let bytes = b"recorded content";
    let mut input = Counted {
        inner: Cursor::new([bytes.as_slice(), b"new trailing data"].concat()),
        bytes: 0,
    };
    let error = authenticate(&mut input, bytes.len() as u64, &sha(bytes), None).unwrap_err();
    assert_eq!(error.to_string(), INTEGRITY_ERROR);
    assert_eq!(input.bytes, bytes.len() + 1);
    let error = authenticate(&bytes[..3], bytes.len() as u64, &sha(bytes), None).unwrap_err();
    assert_eq!(error.to_string(), INTEGRITY_ERROR);
}

#[test]
fn huge_files_only_buffer_an_allowed_body_window() {
    let path = Path::new("recording.webm");
    let length = MAX_ASSET_BODY + 1;
    let (full, start) = describe(path, length, None);
    assert_eq!(body_window(&full, start, false), (None, true));
    assert_eq!(body_window(&full, start, true), (None, false));
    let (suffix, start) = describe(path, length, Some("bytes=-4"));
    assert_eq!(
        body_window(&suffix, start, false),
        (Some(length - 4..length), false)
    );
    let (invalid, start) = describe(path, length, Some("bytes=-0"));
    assert_eq!(body_window(&invalid, start, false), (None, false));
    let (at_limit, start) = describe(path, MAX_ASSET_BODY, None);
    assert_eq!(
        body_window(&at_limit, start, false),
        (Some(0..MAX_ASSET_BODY), false)
    );
}
