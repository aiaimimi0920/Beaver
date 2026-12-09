use super::model::CodeCase;
use anyhow::{bail, ensure, Context, Result};
use quick_xml::{
    encoding::Decoder,
    escape::resolve_predefined_entity,
    events::{BytesStart, Event},
    Reader, XmlVersion,
};
use sha2::{Digest, Sha256};
use std::{
    borrow::Cow,
    fs::File,
    io::{self, BufRead, BufReader, Read},
    path::Path,
};

const MAX_REPORT_BYTES: usize = 16 * 1024 * 1024;
const MAX_CASES: usize = 32_768;
const MAX_DEPTH: usize = 64;

struct ParsedReport {
    cases: Vec<CodeCase>,
    reported_issues: bool,
}

#[derive(Debug)]
pub(super) struct ReportEvidence {
    pub cases: Vec<CodeCase>,
    pub reported_issues: bool,
    pub sha256: String,
}

struct HashingInput<R> {
    source: R,
    remaining: usize,
    hash: Sha256,
}

impl<R: Read> Read for HashingInput<R> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let request = buf.len().min(self.remaining.saturating_add(1));
        let length = self.source.read(&mut buf[..request])?;
        if length > self.remaining {
            return Err(io::Error::other("GUT report exceeds byte limit"));
        }
        self.hash.update(&buf[..length]);
        self.remaining -= length;
        Ok(length)
    }
}

pub(super) fn read_report_file(path: &Path) -> Result<ReportEvidence> {
    let file = File::open(path).context("GUT did not produce a complete report")?;
    read_report_source(file, MAX_REPORT_BYTES)
}

pub(super) fn verify_report(path: &Path, hash: &str, cases: &[CodeCase]) -> Result<()> {
    let observed = read_report_file(path)?;
    ensure!(observed.sha256 == hash, "GUT artifact changed: gut.xml");
    ensure!(
        !observed.reported_issues,
        "GUT reported failed assertions, errors or pending results"
    );
    ensure!(
        observed.cases == cases,
        "GUT cases differ from the recorded report"
    );
    Ok(())
}

pub(super) fn read_report_source(source: impl Read, max_bytes: usize) -> Result<ReportEvidence> {
    let mut input = HashingInput {
        source,
        remaining: max_bytes,
        hash: Sha256::new(),
    };
    let parsed = parse(BufReader::new(&mut input))?;
    Ok(ReportEvidence {
        cases: parsed.cases,
        reported_issues: parsed.reported_issues,
        sha256: format!("{:x}", input.hash.finalize()),
    })
}

type ReportAttribute<'a> = (&'a [u8], Cow<'a, str>);

// GUT emits up to five attributes per element. Keep additional valid XML
// attributes in order without changing their normalization or error checks.
struct ReportAttributes<'a> {
    inline: [Option<ReportAttribute<'a>>; 5],
    overflow: Vec<ReportAttribute<'a>>,
}

impl<'a> ReportAttributes<'a> {
    fn iter(&self) -> impl Iterator<Item = &ReportAttribute<'a>> {
        self.inline.iter().flatten().chain(&self.overflow)
    }

    fn into_values(self) -> impl Iterator<Item = ReportAttribute<'a>> {
        self.inline.into_iter().flatten().chain(self.overflow)
    }
}

fn attributes<'a>(start: &'a BytesStart<'_>, decoder: Decoder) -> Result<ReportAttributes<'a>> {
    let mut parsed = ReportAttributes {
        inline: std::array::from_fn(|_| None),
        overflow: Vec::new(),
    };
    for (index, attr) in start.attributes().enumerate() {
        let attr = attr?;
        let value = (
            attr.key.into_inner(),
            attr.decoded_and_normalized_value(XmlVersion::Implicit1_0, decoder)?,
        );
        if let Some(slot) = parsed.inline.get_mut(index) {
            *slot = Some(value);
        } else {
            parsed.overflow.push(value);
        }
    }
    Ok(parsed)
}

pub fn parse_report(xml: &str) -> Result<Vec<CodeCase>> {
    ensure!(
        xml.len() <= MAX_REPORT_BYTES,
        "GUT report exceeds byte limit"
    );
    Ok(parse(xml.as_bytes())?.cases)
}

/// Read through EOF, including any trailing whitespace, so the digest is of the
/// same bytes that supplied the cases. Empty elements have normal start/end semantics.
fn parse(input: impl BufRead) -> Result<ParsedReport> {
    let mut reader = Reader::from_reader(input);
    let mut buffer = Vec::new();
    let mut stack: Vec<Vec<u8>> = vec![];
    let mut cases = vec![];
    let mut case: Option<CodeCase> = None;
    let mut declared = None;
    let mut suite = None;
    let mut reported_issues = false;
    let mut complete = false;
    loop {
        let event = reader.read_event_into(&mut buffer)?;
        std::str::from_utf8(&event).context("GUT report is not valid UTF-8")?;
        let empty = matches!(&event, Event::Empty(_));
        let closing = match event {
            Event::Start(start) | Event::Empty(start) => {
                let name = start.name().as_ref().to_vec();
                ensure!(!complete, "Content follows completed GUT report");
                ensure!(stack.len() < MAX_DEPTH, "GUT report nesting exceeds limit");
                if stack.is_empty() {
                    ensure!(
                        name == b"testsuites" && declared.is_none(),
                        "Invalid GUT report root"
                    );
                }
                let attrs = attributes(&start, reader.decoder())?;
                match name.as_slice() {
                    b"testsuites" | b"testsuite" => {
                        let count = attrs
                            .iter()
                            .find(|(key, _)| *key == b"tests")
                            .map(|(_, value)| value.parse::<usize>())
                            .transpose()?;
                        ensure!(
                            count.is_none_or(|count| count <= MAX_CASES),
                            "GUT report exceeds testcase limit"
                        );
                        // GUT counts failed/pending assertions (including setup
                        // and teardown), not necessarily the number of red rows.
                        for (key, value) in attrs.iter() {
                            if matches!(*key, b"failures" | b"errors" | b"skipped") {
                                reported_issues |= value.parse::<usize>()? != 0;
                            }
                        }
                        if name == b"testsuites" {
                            ensure!(stack.is_empty(), "Nested GUT report");
                            declared = count;
                        } else {
                            ensure!(
                                stack.len() == 1 && stack[0] == b"testsuites",
                                "Invalid GUT testsuite nesting"
                            );
                            suite = Some((cases.len(), count));
                        }
                    }
                    b"testcase" => {
                        ensure!(
                            case.is_none() && stack.last().is_some_and(|v| v == b"testsuite"),
                            "Invalid GUT testcase nesting"
                        );
                        let mut next = CodeCase::default();
                        for (key, value) in attrs.into_values() {
                            match key {
                                b"name" => next.name = value.into_owned(),
                                b"classname" => next.file = value.into_owned(),
                                b"status" => next.status = value.into_owned(),
                                b"assertions" => next.assertions = value.parse()?,
                                _ => {}
                            }
                        }
                        case = Some(next);
                    }
                    b"failure" | b"error" | b"skipped" => {
                        let current = case.as_mut().context("Failure/skip outside a testcase")?;
                        if name != b"skipped" || current.status != "fail" {
                            current.status = if name == b"skipped" {
                                "pending"
                            } else {
                                "fail"
                            }
                            .into();
                        }
                        if let Some((_, message)) = attrs.iter().find(|(key, _)| *key == b"message")
                        {
                            current.message.push_str(message);
                        }
                    }
                    _ => {}
                }
                stack.push(name.clone());
                empty.then_some(name)
            }
            Event::End(end) => Some(end.name().as_ref().to_vec()),
            Event::Text(text) => {
                if let Some(c) = &mut case {
                    c.message.push_str(&text.decode()?);
                } else if stack.is_empty() {
                    ensure!(
                        text.iter()
                            .all(|b| matches!(b, b' ' | b'\t' | b'\r' | b'\n')),
                        "Unexpected text outside GUT report"
                    );
                }
                None
            }
            Event::CData(text) => {
                ensure!(!stack.is_empty(), "Unexpected CDATA outside GUT report");
                if let Some(c) = &mut case {
                    c.message.push_str(&text.decode()?);
                }
                None
            }
            Event::GeneralRef(reference) => {
                ensure!(!stack.is_empty(), "Unexpected entity outside GUT report");
                let character = reference.resolve_char_ref()?;
                let entity = if character.is_none() {
                    Some(
                        resolve_predefined_entity(&reference.decode()?)
                            .context("Unknown entity in GUT report")?,
                    )
                } else {
                    None
                };
                if let Some(c) = &mut case {
                    if let Some(ch) = character {
                        c.message.push(ch);
                    } else if let Some(entity) = entity {
                        c.message.push_str(entity);
                    }
                }
                None
            }
            Event::DocType(_) => bail!("Unexpected document type in GUT report"),
            Event::Eof => break,
            _ => None,
        };
        if let Some(name) = closing {
            ensure!(stack.pop().as_ref() == Some(&name), "Unbalanced GUT report");
            match name.as_slice() {
                b"testcase" => {
                    ensure!(cases.len() < MAX_CASES, "GUT report exceeds testcase limit");
                    cases.push(case.take().context("Unexpected testcase end")?);
                }
                b"testsuite" => {
                    let (first, count) = suite.take().context("Unexpected testsuite end")?;
                    ensure!(
                        count.is_none_or(|count| cases.len() - first == count),
                        "GUT testsuite count differs from the actual cases"
                    );
                }
                b"testsuites" => complete = true,
                _ => {}
            }
        }
        buffer.clear();
    }
    ensure!(
        complete
            && stack.is_empty()
            && case.is_none()
            && declared == Some(cases.len())
            && !cases.is_empty(),
        "GUT report is empty, truncated or inconsistent"
    );
    Ok(ParsedReport {
        cases,
        reported_issues,
    })
}
