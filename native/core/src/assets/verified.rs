use super::{body_too_large, describe, AssetResponse, MAX_ASSET_BODY};
use anyhow::{ensure, Context, Result};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, Read},
    ops::Range,
    path::Path,
};

const BLOCK: usize = 64 * 1024;
const INTEGRITY_ERROR: &str = "Evidence is missing or changed";

/// Authenticate the entire current evidence file, including bytes outside any
/// requested range. Return bytes from that exact stream, not a later path open.
pub(crate) fn read(
    path: &Path,
    expected: &str,
    range: Option<&str>,
    head: bool,
) -> Result<AssetResponse> {
    let file = File::open(path).context(INTEGRITY_ERROR)?;
    let metadata = file.metadata()?;
    ensure!(metadata.is_file(), INTEGRITY_ERROR);
    let length = metadata.len();
    let (mut response, start) = describe(path, length, range);
    let (window, oversized) = body_window(&response, start, head);
    response.bytes = authenticate(file, length, expected, window)?;
    if oversized {
        return body_too_large();
    }
    Ok(response)
}

fn body_window(response: &AssetResponse, start: u64, head: bool) -> (Option<Range<u64>>, bool) {
    let oversized = !head && response.length > MAX_ASSET_BODY;
    let window =
        (!head && !oversized && response.status != 416).then(|| start..start + response.length);
    (window, oversized)
}

fn authenticate(
    mut input: impl Read,
    length: u64,
    expected: &str,
    window: Option<Range<u64>>,
) -> Result<Vec<u8>> {
    let mut digest = Sha256::new();
    let mut body = Vec::new();
    let mut position = 0_u64;
    let mut block = [0; BLOCK];
    loop {
        // The opened length is the limit. Read one discriminating byte if it grew.
        let requested = (length - position).saturating_add(1).min(BLOCK as u64) as usize;
        let count = match input.read(&mut block[..requested]) {
            Ok(0) => break,
            Ok(count) => count,
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            Err(error) => return Err(error.into()),
        };
        ensure!(count as u64 <= length - position, INTEGRITY_ERROR);
        let end = position + count as u64;
        let chunk = &block[..count];
        digest.update(chunk);
        if let Some(window) = &window {
            let start = position.max(window.start);
            let last = end.min(window.end);
            if start < last {
                if body.is_empty() {
                    body.try_reserve_exact((window.end - window.start) as usize)?;
                }
                body.extend_from_slice(
                    &chunk[(start - position) as usize..(last - position) as usize],
                );
            }
        }
        position = end;
    }
    ensure!(
        position == length && format!("{:x}", digest.finalize()) == expected,
        INTEGRITY_ERROR
    );
    Ok(body)
}

#[cfg(test)]
mod tests;
