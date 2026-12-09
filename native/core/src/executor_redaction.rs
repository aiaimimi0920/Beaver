//! Stream events borrow unchanged text without changing their redaction rules.
use std::{borrow::Cow, cmp::Reverse, sync::OnceLock};

pub(super) fn text<'a>(secrets: &[String], text: &'a str) -> Cow<'a, str> {
    let mut cleaned = Cow::Borrowed(text);
    if secrets
        .iter()
        .any(|key| !key.is_empty() && text.contains(key.as_str()))
    {
        // Keep all nonempty keys in their original stable order for equal
        // lengths. A replacement can introduce a match for a later key.
        let mut keys: Vec<_> = secrets.iter().filter(|key| !key.is_empty()).collect();
        keys.sort_by_key(|key| Reverse(key.len()));
        for key in keys {
            if cleaned.contains(key.as_str()) {
                cleaned = Cow::Owned(cleaned.replace(key.as_str(), "[REDACTED_SECRET]"));
            }
        }
    }
    static BEARER: OnceLock<regex::Regex> = OnceLock::new();
    let output = BEARER
        .get_or_init(|| regex::Regex::new(r"(?i)Bearer\s+[A-Za-z0-9._~+/\-]+").unwrap())
        .replace_all(cleaned.as_ref(), "Bearer [REDACTED_SECRET]");
    if let Cow::Owned(value) = output {
        Cow::Owned(value)
    } else {
        cleaned
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::store::Store;
    use anyhow::Result;

    fn original(secrets: &[String], text: &str) -> String {
        let mut text = text.to_string();
        let mut keys: Vec<_> = secrets.iter().filter(|s| !s.is_empty()).collect();
        keys.sort_by_key(|s| Reverse(s.len()));
        for key in keys {
            text = text.replace(key, "[REDACTED_SECRET]");
        }
        static BEARER: OnceLock<regex::Regex> = OnceLock::new();
        BEARER
            .get_or_init(|| regex::Regex::new(r"(?i)Bearer\s+[A-Za-z0-9._~+/\-]+").unwrap())
            .replace_all(&text, "Bearer [REDACTED_SECRET]")
            .into_owned()
    }

    fn synthetic_keys(keys: &[&str]) -> Vec<String> {
        keys.iter().map(|key| (*key).to_owned()).collect()
    }

    #[test]
    fn redaction_preserves_overlaps_replacement_order_and_stream_chunks() {
        let tests: &[(&[&str], &[&str])] = &[
            (
                &["fixture", "fixture-long", "fixture", "key", ""],
                &["key fixture-long, then fixture-long; untouched"],
            ),
            (
                &["礁", "礁石边缘", "🦫", "x"],
                &["礁石边缘 🦫\n新的场景 xx", "stage progress"],
            ),
            (
                &["fixture-long-credential", "REDACTED", "SECRET"],
                &["fixture-long-credential for an artificial error"],
            ),
            (
                &["local-synthetic"],
                &["BeArEr\t\r\n  local-synthetic\nanother Bearer fixture-synthetic"],
            ),
            (
                &["fixture-binding"],
                &[
                    "partial fixture-",
                    "binding in a separate event",
                    "fixture-binding",
                ],
            ),
        ];
        for (keys, events) in tests {
            let secrets = synthetic_keys(keys);
            for event in *events {
                assert_eq!(
                    text(&secrets, event).into_owned(),
                    original(&secrets, event)
                );
            }
        }

        let atoms = [
            "",
            "abc",
            "ABC",
            " scene ",
            "fixture key",
            "临时",
            "🐾",
            "\n",
            "Bearer fixture",
        ];
        let mut seed = 60_786_987_u64;
        fn next(seed: &mut u64) -> usize {
            *seed ^= *seed << 13;
            *seed ^= *seed >> 7;
            *seed ^= *seed << 17;
            *seed as usize
        }
        for _ in 0..256 {
            let event = (0..next(&mut seed) % 18)
                .map(|_| atoms[next(&mut seed) % atoms.len()])
                .collect::<String>();
            let secrets = (0..next(&mut seed) % 9)
                .map(|_| atoms[next(&mut seed) % atoms.len()].to_owned())
                .collect::<Vec<_>>();
            assert_eq!(text(&secrets, &event).as_ref(), original(&secrets, &event));
        }
    }

    #[test]
    fn unchanged_executor_progress_borrows_the_original_text() {
        let secrets = synthetic_keys(&["", "fictional-only"]);
        let progress = "Continue projecting the mesh 🦫";
        let clean = text(&secrets, progress);
        assert!(matches!(clean, Cow::Borrowed(_)));
        assert_eq!(clean.as_ptr(), progress.as_ptr());
        assert_eq!(
            text(&secrets, "Bearer another-fictional-value").as_ref(),
            "Bearer [REDACTED_SECRET]"
        );
        assert_eq!(
            text(&secrets, "fixture fictional-only").as_ref(),
            "fixture [REDACTED_SECRET]"
        );
    }

    #[test]
    fn redacted_executor_events_keep_sqlite_receipts_and_errors() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let old_directory = tmp.path().join("old");
        let new_directory = tmp.path().join("new");
        let old = Store::open(&old_directory)?;
        let new = Store::open(&new_directory)?;
        let secrets = synthetic_keys(&["fixture-only"]);
        let examples = [
            "ordinary model delta".to_owned(),
            "Bearer fixture-only\nplaceholder".to_owned(),
            format!("{}\0fixture-only", "界".repeat(31_990)),
            format!("{}fixture-only", "🦫".repeat(15_999)),
        ];
        for value in &examples {
            old.event("task", "time", "assistant", &original(&secrets, value))?;
            new.event("task", "time", "assistant", text(&secrets, value).as_ref())?;
        }
        assert_eq!(old.events("task")?, new.events("task")?);

        // A DB write failure still reaches the caller; borrowing does not
        // change persistence, timestamps, truncation or error handling.
        for directory in [&old_directory, &new_directory] {
            let writer = rusqlite::Connection::open(directory.join("beaver.sqlite"))?;
            writer.execute("DROP TABLE events", [])?;
        }
        let tried = "ordinary fixture-only";
        let old_error = old.event("task", "time", "assistant", &original(&secrets, tried));
        let new_error = new.event("task", "time", "assistant", text(&secrets, tried).as_ref());
        assert_eq!(
            old_error.unwrap_err().to_string(),
            new_error.unwrap_err().to_string()
        );
        Ok(())
    }
}
