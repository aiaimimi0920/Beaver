//! Passive media formats permitted in frozen file previews.
use base64::{engine::general_purpose::STANDARD, Engine};
use std::path::Path;

pub enum Media {
    Image { mime: String, base64: String },
    Audio { mime: String, base64: String },
}

pub(crate) enum MediaType {
    Image(&'static str),
    Audio(&'static str),
}

fn has_m4a_brand(bytes: &[u8]) -> bool {
    let Some(header) = bytes.first_chunk::<16>() else {
        return false;
    };
    if &header[4..8] != b"ftyp" {
        return false;
    }
    let size = u32::from_be_bytes([header[0], header[1], header[2], header[3]]) as usize;
    let Some(compatible_brands) = bytes.get(16..size) else {
        return false;
    };
    // The extension alone must not turn an ordinary video into an audio preview.
    compatible_brands.len() % 4 == 0
        && (&header[8..12] == b"M4A "
            || compatible_brands
                .chunks_exact(4)
                .any(|brand| brand == b"M4A "))
}

pub(crate) fn media_type(path: &str, bytes: &[u8]) -> Option<MediaType> {
    let extension = Path::new(path).extension()?.to_str()?.to_ascii_lowercase();
    let (image, mime) = match extension.as_str() {
        "png" => (true, "image/png"),
        "jpg" | "jpeg" => (true, "image/jpeg"),
        "gif" => (true, "image/gif"),
        "webp" => (true, "image/webp"),
        "wav" => (false, "audio/wav"),
        "mp3" => (false, "audio/mpeg"),
        "m4a" if has_m4a_brand(bytes) => (false, "audio/mp4"),
        "ogg" => (false, "audio/ogg"),
        "flac" => (false, "audio/flac"),
        _ => return None,
    };
    Some(if image {
        MediaType::Image(mime)
    } else {
        MediaType::Audio(mime)
    })
}

pub fn classify(path: &str, bytes: &[u8]) -> Option<Media> {
    let kind = media_type(path, bytes)?;
    let base64 = STANDARD.encode(bytes);
    Some(match kind {
        MediaType::Image(mime) => Media::Image {
            mime: mime.into(),
            base64,
        },
        MediaType::Audio(mime) => Media::Audio {
            mime: mime.into(),
            base64,
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn m4a_becomes_passive_audio_only_with_an_exact_audio_brand() {
        for bytes in [
            b"\0\0\0\x10ftypM4A \0\0\0\0".as_slice(),
            b"\0\0\0\x14ftypisom\0\0\0\0M4A ".as_slice(),
        ] {
            let Some(Media::Audio { mime, base64 }) = classify("tracks/主题.M4A", bytes) else {
                panic!("valid M4A marker must produce audio");
            };
            assert_eq!(mime, "audio/mp4");
            assert_eq!(STANDARD.decode(base64).unwrap(), bytes);
            assert!(classify("tracks/movie.mp4", bytes).is_none());
            assert!(classify("tracks/unknown.bin", bytes).is_none());
        }
        for bytes in [
            b"not actually an audio file".as_slice(),
            b"\0\0\0\x14ftypisom\0\0\0\0mp42".as_slice(),
            b"\0\0\0\x18ftypM4A \0\0\0\0".as_slice(),
            b"\0\0\0\x11ftypM4A \0\0\0\0x".as_slice(),
        ] {
            assert!(classify("wrong.m4a", bytes).is_none());
        }
    }
}
