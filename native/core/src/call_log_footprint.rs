//! Count and hash compact JSON without allocating a full diagnostic payload.
use serde_json::Value;
use sha2::{Digest, Sha256};

use std::io::{self, Write};

const BUFFER_SIZE: usize = 4 * 1024;

// Collect small JSON writes into a fixed, stack-owned block before hashing.
struct Footprint {
    hash: Sha256,
    length: usize,
    buffer: [u8; BUFFER_SIZE],
    filled: usize,
}

impl Footprint {
    fn new() -> Self {
        Self {
            hash: Sha256::new(),
            length: 0,
            buffer: [0; BUFFER_SIZE],
            filled: 0,
        }
    }
}

impl Write for Footprint {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.length = self
            .length
            .checked_add(bytes.len())
            .ok_or_else(|| io::Error::other("summary byte count overflow"))?;
        if bytes.len() > self.buffer.len() - self.filled {
            self.flush()?;
        }
        if bytes.len() >= self.buffer.len() {
            self.hash.update(bytes);
        } else {
            let next = self.filled + bytes.len();
            self.buffer[self.filled..next].copy_from_slice(bytes);
            self.filled = next;
        }
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        if self.filled != 0 {
            self.hash.update(&self.buffer[..self.filled]);
            self.filled = 0;
        }
        Ok(())
    }
}

pub(super) fn summarize(value: &Value) -> (usize, String) {
    let mut output = Footprint::new();
    if serde_json::to_writer(&mut output, value).is_err() || output.flush().is_err() {
        // Preserve the existing Display behavior if the streaming pass fails.
        let bytes = value.to_string();
        return (
            bytes.len(),
            format!("{:x}", Sha256::digest(bytes.as_bytes())),
        );
    }
    (output.length, format!("{:x}", output.hash.finalize()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn footprint_matches_json_display_across_block_boundaries_and_nested_unicode(
    ) -> anyhow::Result<()> {
        let mut values = vec![
            Value::Null,
            json!(true),
            serde_json::from_str("-0.0")?,
            serde_json::from_str("1.234e250")?,
            json!(["\u{1} \"🦝\"\\\n\r\t", null, false, {"细节":[1, 2, 3]}]),
        ];
        for size in [0, 1, 63, 64, 65, 4093, 4094, 4095, 4096, 4097, 8192, 65_537] {
            values.push(json!({"large":"x".repeat(size),"末尾":["末\u{1} 🦝 \\","role\n",null]}));
        }
        values.push(json!((0..2048)
            .map(|i| json!({"i":i,"工作":[i as f64 / 8.0,"\"保留\""]}))
            .collect::<Vec<_>>()));
        for value in values {
            let original = value.to_string();
            assert_eq!(
                summarize(&value),
                (
                    original.len(),
                    format!("{:x}", Sha256::digest(original.as_bytes()))
                )
            );
        }
        Ok(())
    }
}
