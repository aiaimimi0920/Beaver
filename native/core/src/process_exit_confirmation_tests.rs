use super::*;

#[test]
fn logged_and_retention_errors_preserve_only_real_exit_uncertainty() {
    for unconfirmed in [false, true] {
        let base = if unconfirmed {
            ProcessExitUnconfirmed::error(
                "stopped; cannot confirm process exit: injected wait failure",
            )
        } else {
            anyhow!("stopped after confirmed process exit")
        };
        assert_eq!(exit_unconfirmed(&base), unconfirmed);
        let base = after_retention_failure(base, anyhow!("injected write failure"));
        assert_eq!(exit_unconfirmed(&base), unconfirmed);
        let logged = logged_error(base, Path::new("preview-fixture.log"));
        assert_eq!(exit_unconfirmed(&logged), unconfirmed);
        assert!(logged.is::<ProcessLogError>());
        assert!(logged.to_string().contains("injected write failure"));
        assert!(logged.to_string().contains("preview-fixture.log"));
    }
    // A renderer's error text is untrusted and never assigns process authority.
    assert!(!exit_unconfirmed(&anyhow!("cannot confirm process exit")));
}

#[test]
fn captured_text_preserves_original_bytes_without_retaining_capture_slack() {
    let cases: &[&[u8]] = &[
        b"",
        b"Godot Engine v4.6.stable\r\nerror and output remain observable\r\n",
        b"\xef\xbb\xbf\xef\xbb\xbfleading BOMs\r\nnot leading: \xef\xbb\xbf",
        "保留字面内容\r\n".as_bytes(),
        b"\xef\xbb\xbf\xf0\x28\x8c\xbc\r\n\x00 trailing code-unit: \xe2\x82",
    ];
    for bytes in cases {
        let mut raw = Vec::with_capacity(32 * 1024);
        raw.extend_from_slice(bytes);
        let expected = String::from_utf8_lossy(bytes)
            .trim_start_matches('\u{feff}')
            .to_owned();
        let text = captured_text(raw);
        assert_eq!(text.as_bytes(), expected.as_bytes());
        assert_eq!(text.capacity(), text.len());
    }
}
