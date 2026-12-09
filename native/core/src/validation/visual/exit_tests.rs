use super::{check_output, check_render_exit, Output, Value};
use serde_json::json;

const BANNER: &str = "Godot Engine 4.6\nOpenGL API 3.3 - Compatibility\n";
const RECORDED_ERROR: &str = "Step ready-transition: State wait timed out: /root/Actor:ready_value";

fn output(code: i32, text: &str) -> Output {
    Output {
        code,
        text: text.into(),
    }
}

fn failed_terminal(reason: &str) -> Value {
    json!({
        "complete": false,
        "completedSteps": 1,
        "duration": 0.2,
        "error": reason,
        "evidence": [],
    })
}

#[test]
fn controlled_visual_exit_surfaces_the_terminal_step() {
    let input = output(2, BANNER);
    let failure = failed_terminal(RECORDED_ERROR);
    assert_eq!(
        check_render_exit(&input, Some(&failure), 3)
            .unwrap_err()
            .to_string(),
        format!("Visual flow incomplete: {RECORDED_ERROR}")
    );
}

#[test]
fn actual_engine_errors_retain_precedence_even_at_exit_zero() {
    let error = format!("{BANNER}ERROR: Invalid scene\n  at: _ready (res://fixture.gd:7)\n");
    let failure = failed_terminal(RECORDED_ERROR);
    for code in [2, 0] {
        let input = output(code, &error);
        let current = check_render_exit(&input, Some(&failure), 3)
            .unwrap_err()
            .to_string();
        assert_eq!(current, check_output(&input).unwrap_err().to_string());
        assert!(current.ends_with("ERROR: Invalid scene (res://fixture.gd:7)"));
    }
    let valid = output(0, BANNER);
    assert!(check_render_exit(&valid, Some(&json!({"complete":true})), 3).is_ok());
}

#[test]
fn uncertain_or_nonterminal_receipts_keep_the_original_failure() {
    let input = output(2, BANNER);
    let original = check_output(&input).unwrap_err().to_string();
    assert_eq!(
        check_render_exit(&input, None, 3).unwrap_err().to_string(),
        original
    );
    for (field, value) in [
        ("complete", json!(true)),
        ("complete", json!("false")),
        ("duration", Value::Null),
        ("duration", json!(-1.0)),
        ("completedSteps", json!(4)),
        ("completedSteps", json!("1")),
        ("error", json!(["unknown"])),
        ("error", json!("\n\t\u{7}")),
    ] {
        let mut record = failed_terminal(RECORDED_ERROR);
        record[field] = value;
        assert_eq!(
            check_render_exit(&input, Some(&record), 3)
                .unwrap_err()
                .to_string(),
            original,
            "{field}: {}",
            record[field]
        );
    }
    let other = output(3, BANNER);
    assert_eq!(
        check_render_exit(&other, Some(&failed_terminal(RECORDED_ERROR)), 3)
            .unwrap_err()
            .to_string(),
        check_output(&other).unwrap_err().to_string()
    );
}

#[test]
fn controlled_visual_reason_is_bounded_to_a_single_line() {
    let input = output(2, BANNER);
    let detailed = failed_terminal(&format!("Step first:\n\t\u{7}原因 {}", "长".repeat(700)));
    let message = check_render_exit(&input, Some(&detailed), 3)
        .unwrap_err()
        .to_string();
    let reason = message.strip_prefix("Visual flow incomplete: ").unwrap();
    assert!(reason.starts_with("Step first:  原因 "));
    assert!(reason.chars().count() <= 480);
    assert!(!reason.chars().any(char::is_control));
}
