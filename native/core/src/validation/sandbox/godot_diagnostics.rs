const HEADLINE_CHARS: usize = 480;
const PATH_BYTES: usize = 256;
const TRAILING_LINES: usize = 8;
const FALLBACK_CHARS: usize = 600;

pub(super) fn reports_error(text: &str) -> bool {
    text.contains("SCRIPT ERROR") || text.contains("ERROR:")
}

pub(super) fn failure_detail(code: i32, text: &str) -> Option<String> {
    // Keep the existing failure gate. Only the diagnostic shown to the user changes.
    if code == 0 && !reports_error(text) {
        return None;
    }

    let lines = text.lines().map(log_line);
    // Godot's generic error can report a failed resource load while the script
    // or shader error tells the developer which source to fix.
    if let Some((index, headline)) = lines
        .clone()
        .enumerate()
        .find(|(_, line)| line.starts_with("SCRIPT ERROR:") || line.starts_with("SHADER ERROR:"))
        .or_else(|| {
            lines
                .clone()
                .enumerate()
                .find(|(_, line)| line.starts_with("ERROR:") || line.starts_with("USER ERROR:"))
        })
    {
        let location = source_location(headline).or_else(|| {
            lines
                .skip(index + 1)
                .take(TRAILING_LINES)
                .take_while(|line| is_stack_entry(line))
                .find_map(|line| {
                    source_location(line).or_else(|| {
                        if headline.starts_with("SHADER ERROR:") {
                            embedded_shader_location(line)
                        } else {
                            None
                        }
                    })
                })
        });
        let mut detail: String = headline
            .split("\x1b[0m")
            .flat_map(str::chars)
            .filter(|ch| !ch.is_control())
            .take(HEADLINE_CHARS)
            .collect();
        if let Some(location) = location.filter(|location| !detail.contains(location)) {
            detail.push_str(" (");
            detail.push_str(location);
            detail.push(')');
        }
        return Some(detail);
    }

    // A nonstandard process failure may have no Godot header; retain a short tail.
    let text = text.trim_end();
    let start = text
        .char_indices()
        .rev()
        .nth(FALLBACK_CHARS - 1)
        .map_or(0, |(start, _)| start);
    let detail = text[start..].trim_start();
    Some(if detail.is_empty() {
        "No engine diagnostic output".into()
    } else {
        detail.into()
    })
}

fn log_line(line: &str) -> &str {
    let mut line = line.trim().trim_end_matches("\x1b[0m").trim_end();
    while let Some((params, rest)) = line.strip_prefix("\x1b[").and_then(|s| s.split_once('m')) {
        if !params.bytes().all(|b| b.is_ascii_digit() || b == b';') {
            break;
        }
        line = rest.trim_start();
    }
    line
}

fn is_stack_entry(line: &str) -> bool {
    line.is_empty()
        || line.starts_with("at:")
        || line.starts_with("GDScript backtrace")
        || line
            .strip_prefix('[')
            .and_then(|line| line.split_once(']'))
            .is_some_and(|(index, _)| index.parse::<u32>().is_ok())
}

fn source_location(line: &str) -> Option<&str> {
    let line = line.strip_suffix(')')?;
    let (prefix, resource) = line.rsplit_once("(res://")?;
    let (path, number) = resource.split_once(':')?;
    if path.len() > PATH_BYTES
        || path.contains('\\')
        || path.chars().any(char::is_control)
        || path.split('/').any(|part| matches!(part, "" | "." | ".."))
        || number.parse::<u32>().ok()? == 0
    {
        return None;
    }
    Some(&line[prefix.len() + 1..])
}

fn embedded_shader_location(line: &str) -> Option<&str> {
    // Godot's shader compiler reports an embedded resource and a line within
    // the shader text, not a line in the parent scene file.
    const FRAME: &str = "at: (null) (";
    let location = line.strip_prefix(FRAME)?.strip_suffix(')')?;
    let (resource, number) = location.strip_prefix("res://")?.rsplit_once(':')?;
    let (path, subresource) = resource.split_once("::")?;
    if resource.len() > PATH_BYTES
        || !path.ends_with(".tscn")
        || path.contains(['\\', ':', '"', '%', '<', '>', '|', '?', '*'])
        || path.chars().any(char::is_control)
        || path.split('/').any(|part| matches!(part, "" | "." | ".."))
        || subresource.is_empty()
        || !subresource
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
        || !number.bytes().all(|b| b.is_ascii_digit())
        || number.parse::<u32>().ok()? == 0
    {
        return None;
    }
    Some(location)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn early_parse_error_survives_noisy_stdout_and_zero_exit() {
        let log = format!(
            "ERROR: Failed to start the scene.\n\x1b[1;31mSCRIPT ERROR:\x1b[0m Parse Error: bad token\n          at: GDScript::reload (res://main.gd:42)\n{}",
            "routine importer progress; local debug sentinel\n".repeat(900)
        );
        assert_eq!(
            failure_detail(0, &log).as_deref(),
            Some("SCRIPT ERROR: Parse Error: bad token (res://main.gd:42)")
        );
    }

    #[test]
    fn source_is_taken_only_from_the_same_engine_diagnostic() {
        let log = "SCRIPT ERROR: Null instance\n  at: runtime (C:\\private\\secret.txt:9)\n  GDScript backtrace (most recent call first):\n      [0] _ready (res://scene/game (logic).gd:12)\nERROR: unrelated (res://other.gd:1)";
        assert_eq!(
            failure_detail(0, log).unwrap(),
            "SCRIPT ERROR: Null instance (res://scene/game (logic).gd:12)"
        );
        let log = "ERROR: Load failed\narbitrary log (res://madeup.gd:12)\n  at: another message (res://other.gd:1)";
        assert_eq!(failure_detail(0, log).unwrap(), "ERROR: Load failed");
    }

    #[test]
    fn output_is_bounded_and_failure_detection_is_unchanged() {
        assert!(failure_detail(0, "WARNING: Script may be unused").is_none());
        assert!(failure_detail(0, "reported SCRIPT ERROR without a colon").is_some());
        assert_eq!(
            failure_detail(1, "").unwrap(),
            "No engine diagnostic output"
        );
        let noisy_failure = format!("{}failure", "静".repeat(FALLBACK_CHARS));
        assert_eq!(
            failure_detail(1, &noisy_failure).unwrap().chars().count(),
            FALLBACK_CHARS
        );
        let long_error = format!(
            "SCRIPT ERROR: {}\n  at: main (res://main.gd:9)",
            "书".repeat(700)
        );
        let detail = failure_detail(0, &long_error).unwrap();
        assert_eq!(
            detail.chars().count(),
            HEADLINE_CHARS + " (res://main.gd:9)".len()
        );
        assert!(detail.ends_with(" (res://main.gd:9)"));
    }

    #[test]
    fn embedded_shader_detail_keeps_the_qualified_source_location() {
        let headline = "SHADER ERROR: Unknown identifier in expression";
        let frame = "  at: (null) (res://scene/UI & Hue (layout).tscn::Shader_theme_1:4)";
        assert_eq!(
            failure_detail(0, &format!("{headline}\n{frame}")).unwrap(),
            format!("{headline} (res://scene/UI & Hue (layout).tscn::Shader_theme_1:4)")
        );
        let ordinary = "  at: (null) (res://scene/tint.gdshaderinc:2)";
        assert_eq!(
            failure_detail(0, &format!("{headline}\n{ordinary}")).unwrap(),
            format!("{headline} (res://scene/tint.gdshaderinc:2)")
        );
    }

    #[test]
    fn embedded_shader_detail_rejects_invalid_or_unrelated_frames() {
        let headline = "SHADER ERROR: Compiler failed";
        let oversized = format!("at: (null) (res://{}.tscn::Shader:1)", "x".repeat(255));
        for frame in [
            "at: (null) (res://../scene.tscn::Shader:1)",
            "at: (null) (res://scene\\main.tscn::Shader:1)",
            "at: (null) (res://%2e%2e/main.tscn::Shader:1)",
            "at: (null) (res://scene/\"main\".tscn::Shader:1)",
            "at: (null) (res://scene/main.tscn::Shader:0)",
            "at: (null) (res://scene/main.tscn::Shader:+1)",
            "at: (null) (res://scene/main.tscn::Shader:4294967296)",
            "at: (null) (res://scene/main.tscn::Shader::Part:2)",
            "at: (null) (res://scene/main.tres::Shader:1)",
            "at: (null) (res://scene/main.tscn::Shader\nShader:1)",
            "at: (null) (user://scene/main.tscn::Shader:1)",
            "at: _ready (res://scene/main.tscn::Shader:1)",
            "arbitrary output\nat: (null) (res://scene/main.tscn::Shader:1)",
            &oversized,
        ] {
            assert_eq!(
                failure_detail(0, &format!("{headline}\n{frame}")).as_deref(),
                Some(headline),
                "{frame:?}",
            );
        }
        let script = "SCRIPT ERROR: Not a shader\n  at: (null) (res://scene/main.tscn::Shader:1)";
        assert_eq!(
            failure_detail(0, script).as_deref(),
            Some("SCRIPT ERROR: Not a shader")
        );
    }
}
