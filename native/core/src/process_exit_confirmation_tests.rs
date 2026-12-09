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
