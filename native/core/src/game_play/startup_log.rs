const TAIL_BYTES: usize = 8_000;
const LINE_BYTES: usize = 1_024;
const HEADLINE_BYTES: usize = 400;
const PATH_BYTES: usize = 256;

pub(super) struct PlayerLog {
    tail: Vec<u8>,
    startup: Option<StartupDiagnostic>,
}

impl Default for PlayerLog {
    fn default() -> Self {
        Self {
            tail: Vec::new(),
            startup: Some(StartupDiagnostic::default()),
        }
    }
}

impl PlayerLog {
    pub(super) fn append(&mut self, bytes: &[u8], stderr: bool) {
        self.tail.extend_from_slice(bytes);
        let discard = self.tail.len().saturating_sub(TAIL_BYTES);
        self.tail.drain(..discard);
        if let Some(startup) = self.startup.as_mut().filter(|_| stderr) {
            startup.feed(bytes);
        }
    }

    pub(super) fn started(&mut self) {
        self.startup = None;
    }

    pub(super) fn failure(&self, verified_failed_exit: bool) -> String {
        let tail = String::from_utf8_lossy(&self.tail);
        if let Some((headline, location)) = self
            .startup
            .as_ref()
            .filter(|_| verified_failed_exit)
            .and_then(|log| log.detail.as_ref())
        {
            if !tail.contains(headline) || !tail.contains(location) {
                let lead = format!("{headline} ({location})\n");
                let budget = TAIL_BYTES - lead.len();
                return lead + bounded_tail(&tail, budget);
            }
        }
        bounded_tail(&tail, TAIL_BYTES).to_owned()
    }
}

fn bounded_tail(text: &str, budget: usize) -> &str {
    let mut start = text.len().saturating_sub(budget);
    while !text.is_char_boundary(start) {
        start += 1;
    }
    &text[start..]
}
#[derive(Default)]
struct StartupDiagnostic {
    line: Vec<u8>,
    overflow: bool,
    pending: Option<String>,
    detail: Option<(String, String)>,
}

impl StartupDiagnostic {
    fn feed(&mut self, bytes: &[u8]) {
        if self.detail.is_some() {
            return;
        }
        for chunk in bytes.split_inclusive(|&byte| byte == b'\n') {
            if self.line.len() + chunk.len() <= LINE_BYTES && !self.overflow {
                self.line.extend_from_slice(chunk);
            } else {
                self.overflow = true;
            }
            if chunk.ends_with(b"\n") {
                self.finish_line();
                self.line.clear();
                self.overflow = false;
                if self.detail.is_some() {
                    return;
                }
            }
        }
    }

    fn finish_line(&mut self) {
        let previous = self.pending.take();
        if self.overflow {
            return;
        }
        let Ok(line) = std::str::from_utf8(&self.line) else {
            return;
        };
        let line = clean_line(line);
        if let Some((headline, location)) = previous.zip(scene_location(line)) {
            self.detail = Some((headline, location.to_owned()));
        } else if line.starts_with("SCRIPT ERROR:") && !line.chars().any(char::is_control) {
            let mut end = line.len().min(HEADLINE_BYTES);
            while !line.is_char_boundary(end) {
                end -= 1;
            }
            self.pending = Some(line[..end].to_owned());
        }
    }
}

fn clean_line(line: &str) -> &str {
    let mut result = line.trim().trim_end_matches("\x1b[0m").trim_end();
    while let Some((parameters, rest)) = result
        .strip_prefix("\x1b[")
        .and_then(|text| text.split_once('m'))
    {
        if !parameters
            .bytes()
            .all(|byte| byte.is_ascii_digit() || byte == b';')
        {
            break;
        }
        result = rest.trim_start();
    }
    result
}

fn scene_location(line: &str) -> Option<&str> {
    let frame = line.strip_prefix("at: ")?.strip_suffix(')')?;
    let (before, relative) = frame.rsplit_once("(res://")?;
    let (path, source_line) = relative.rsplit_once(':')?;
    if path.len() > PATH_BYTES
        || !path.ends_with(".gd")
        || path.contains(['\\', ':'])
        || path.chars().any(char::is_control)
        || path
            .split('/')
            .any(|component| matches!(component, "" | "." | ".."))
        || source_line.len() > 10
        || !source_line.bytes().all(|byte| byte.is_ascii_digit())
        || source_line.parse::<u32>().ok()? == 0
    {
        return None;
    }
    Some(&frame[before.len() + 1..])
}

#[cfg(test)]
mod tests {
    use super::*;

    const ERROR: &str = "SCRIPT ERROR: Invalid access to property or key 'position' on a base object of type 'Nil'.";
    const STACK: &[u8] = b"   at: _ready (res://broken.gd:5)\r\n";

    #[test]
    fn startup_failure_keeps_one_actual_location_under_the_existing_byte_budget() {
        let mut log = PlayerLog::default();
        let first = format!("\x1b[31m{ERROR}\x1b[0m\r\n");
        for chunk in first.as_bytes().chunks(9).chain(STACK.chunks(5)) {
            log.append(chunk, true);
        }
        log.append(&b"x".repeat(29_000), false);
        log.append("输出完成".as_bytes(), false);

        let failure = log.failure(true);
        assert!(failure.starts_with(&format!("{ERROR} (res://broken.gd:5)\n")));
        assert!(failure.ends_with("输出完成"));
        assert!(failure.len() <= TAIL_BYTES);
        assert!(log.failure(false).len() <= TAIL_BYTES);
        assert_eq!(log.tail.len(), TAIL_BYTES);
        assert!(!log.failure(false).contains(ERROR));

        log.started();
        assert!(!log.failure(true).contains(ERROR));
    }

    #[test]
    fn byte_budget_preserves_utf8_boundaries_and_bounds_lossy_output() {
        assert_eq!(bounded_tail("甲乙丙", 4), "丙");
        let mut log = PlayerLog::default();
        log.append(&vec![0xff; TAIL_BYTES], false);
        assert!(log.failure(false).len() <= TAIL_BYTES);
        log.append(format!("{ERROR}\n").as_bytes(), true);
        log.append(STACK, true);
        log.append(&vec![0xff; TAIL_BYTES], false);
        let failure = log.failure(true);
        assert!(failure.starts_with(&format!("{ERROR} (res://broken.gd:5)\n")));
        assert!(failure.len() <= TAIL_BYTES);
    }

    #[test]
    fn startup_summary_requires_adjacent_engine_stderr_location() {
        for (stderr, location) in [
            (false, STACK),
            (
                true,
                b"not an engine frame (res://broken.gd:5)\n".as_slice(),
            ),
            (
                true,
                b"   at: _ready (C:\\private\\broken.gd:5)\n".as_slice(),
            ),
            (
                true,
                b"noise followed by \n   at: _ready (res://broken.gd:5)\n".as_slice(),
            ),
            (true, b"   at: _ready (res://../broken.gd:5)\n".as_slice()),
        ] {
            let mut log = PlayerLog::default();
            log.append(format!("{ERROR}\n").as_bytes(), stderr);
            log.append(location, stderr);
            log.append(&b"x".repeat(TAIL_BYTES), false);
            assert!(!log.failure(true).contains(ERROR));
        }
    }
}
