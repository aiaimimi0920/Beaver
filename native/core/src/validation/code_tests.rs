use super::{
    code::{directories, parse_report, read_report},
    code_report::{read_report_source, verify_report},
};
use crate::process::Output;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::io::{Cursor, Read};

fn report(case: &str) -> String {
    format!("<testsuites tests=\"1\"><testsuite>{case}</testsuite></testsuites>")
}

#[test]
fn empty_failures_and_skips_cannot_be_false_green() {
    for (element, expected) in [
        ("failure", "fail"),
        ("error", "fail"),
        ("skipped", "pending"),
    ] {
        let xml = report(&format!("<testcase name=\"test_input\" classname=\"tests/test_input.gd\" status=\"pass\" assertions=\"1\"><{element} message=\"not executed\"/></testcase>"));
        let cases = parse_report(&xml).unwrap();
        assert_eq!(cases[0].status, expected);
        assert_eq!(cases[0].message, "not executed");
    }
    let cases = parse_report(&report(
        "<testcase name=\"test_input\" status=\"pass\" assertions=\"1\"/>",
    ))
    .unwrap();
    assert_eq!(cases.len(), 1);
    assert_eq!(cases[0].assertions, 1);
}

#[test]
fn report_must_be_complete_and_counts_must_match() {
    for xml in [
        "<testsuites tests=\"0\"/>",
        "<testsuites tests=\"1\"><testsuite><testcase/>",
        "<testsuites tests=\"2\"><testsuite><testcase/></testsuite></testsuites>",
        "<testcase/>",
        "<testsuites tests=\"1\"><testcase/></testsuites>",
        "<testsuites tests=\"1\"><testsuite tests=\"2\"><testcase/></testsuite></testsuites>",
        "<testsuites tests=\"1\"><testsuite><testcase/></testsuite></testsuites>trailing text",
    ] {
        assert!(parse_report(xml).is_err(), "{xml}");
    }
    let xml = report(
        "<testcase status=\"fail\"><failure><![CDATA[expected 2 < 3]]></failure></testcase>",
    );
    assert_eq!(parse_report(&xml).unwrap()[0].message, "expected 2 < 3");
    assert!(parse_report(&(xml.clone() + &xml)).is_err());
}

#[test]
fn formatted_junit_assertion_retains_standard_entities() {
    let xml = report(concat!(
        "<testcase status=\"fail\">",
        "<failure>预期 2 &lt; 3 &amp; &#x56FE; &#32;</failure>",
        "</testcase>"
    ));
    assert_eq!(parse_report(&xml).unwrap()[0].message, "预期 2 < 3 & 图  ");
    assert!(parse_report(&xml.replace("&lt;", "&unknown;")).is_err());
}

#[test]
fn gut_normalizes_inline_and_extra_attributes_without_losing_fields() -> anyhow::Result<()> {
    let xml = report(concat!(
        "<testcase name=\"中&amp;文&#10;标注\" classname=\"tests/art&#9;stage.gd\" ",
        "status=\"pass\" assertions=\"2\" time=\"0.001\" future=\"a &gt; b\" ",
        "spare=\"&#x56FE;\"/>"
    ));
    let evidence = read_report_source(xml.as_bytes(), xml.len())?;
    assert_eq!(evidence.sha256, format!("{:x}", Sha256::digest(&xml)));
    assert_eq!(evidence.cases.len(), 1);
    assert!(!evidence.reported_issues);
    let case = &evidence.cases[0];
    assert_eq!(case.name, "中&文\n标注");
    assert_eq!(case.file, "tests/art\tstage.gd");
    assert_eq!(case.status, "pass");
    assert_eq!(case.assertions, 2);
    Ok(())
}

#[test]
fn gut_checks_unknown_and_duplicate_attributes_after_inline_slots() {
    let fixture = concat!(
        "<testcase name=\"test_input\" classname=\"tests/test_input.gd\" ",
        "status=\"pass\" assertions=\"not-a-number\" time=\"0.001\" spare=\"1\" "
    );
    let unknown = report(&format!("{fixture}future=\"&unregistered;\"/>"));
    let error = parse_report(&unknown).unwrap_err().to_string();
    assert!(error.contains("unrecognized entity"), "{error}");
    assert!(error.contains("unregistered"), "{error}");

    let duplicate = report(&format!("{fixture}name=\"different\"/>"));
    let error = parse_report(&duplicate).unwrap_err().to_string();
    assert!(error.to_ascii_lowercase().contains("duplicat"), "{error}");
}

#[test]
fn streaming_gut_receipt_hashes_one_bounded_read_of_original_bytes() -> anyhow::Result<()> {
    struct Chunked<R>(R);
    impl<R: Read> Read for Chunked<R> {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            let size = buf.len().min(7);
            self.0.read(&mut buf[..size])
        }
    }

    let xml = format!(
        "\u{feff}{}\r\n{}",
        report("<testcase name=\"测试\" status=\"pass\" assertions=\"1\"/>"),
        " ".repeat(18_000)
    );
    let mut source = Cursor::new(xml.as_bytes());
    let evidence = read_report_source(Chunked(&mut source), xml.len())?;
    assert_eq!(evidence.cases[0].name, "测试");
    assert_eq!(evidence.sha256, format!("{:x}", Sha256::digest(&xml)));
    assert_eq!(source.position(), xml.len() as u64);

    // A valid document at the exact limit is accepted; unseen trailing
    // whitespace is not allowed to evade the cap or escape the digest.
    let error = read_report_source(Chunked(xml.as_bytes()), xml.len() - 1).unwrap_err();
    assert!(error.to_string().contains("GUT report exceeds byte limit"));
    let invalid_utf8 = [xml.trim_end().as_bytes(), b"<!--\xff-->"].concat();
    assert!(read_report_source(invalid_utf8.as_slice(), invalid_utf8.len()).is_err());
    Ok(())
}

#[test]
fn stored_gut_receipt_rejects_summary_issues_and_same_cases_with_changed_bytes(
) -> anyhow::Result<()> {
    let temp = tempfile::tempdir()?;
    let path = temp.path().join("gut.xml");
    let clean = concat!(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n",
        "<testsuites name=\"GutTests\" failures=\"0\" tests=\"1\">",
        "<testsuite name=\"tests/test_input.gd\" tests=\"1\" failures=\"0\" skipped=\"0\">",
        "<testcase name=\"test_input\" classname=\"tests/test_input.gd\" status=\"pass\" assertions=\"1\"/>",
        "</testsuite></testsuites>"
    );
    let output = Output {
        code: 0,
        text: String::new(),
    };
    std::fs::write(&path, clean)?;
    let original = read_report(&path, &output)?;
    verify_report(&path, &original.sha256, &original.cases)?;
    let mut mismatched = original.cases.clone();
    mismatched[0].name = "another_case".into();
    assert!(verify_report(&path, &original.sha256, &mismatched).is_err());

    std::fs::write(&path, format!("{clean}\n"))?;
    assert!(verify_report(&path, &original.sha256, &original.cases).is_err());

    // _after_all can fail multiple assertions without changing the testcase
    // rows. GUT exports assertion counts, not one failure per testcase.
    for (attribute, modified) in [
        (
            "failures",
            clean.replacen("failures=\"0\"", "failures=\"2\"", 1),
        ),
        ("skipped", clean.replace("skipped=\"0\"", "skipped=\"1\"")),
    ] {
        std::fs::write(&path, modified)?;
        let flagged = read_report(&path, &output)?;
        assert_eq!(flagged.cases[0].status, "pass");
        assert!(flagged.reported_issues, "{attribute}");
        let error = verify_report(&path, &flagged.sha256, &flagged.cases).unwrap_err();
        assert!(error.to_string().contains("GUT reported"), "{error}");
    }
    Ok(())
}

#[test]
fn missing_gut_report_preserves_the_engine_diagnostic_without_green() -> anyhow::Result<()> {
    let temp = tempfile::tempdir()?;
    let path = temp.path().join("gut.xml");
    let output = Output {
        code: 0,
        text: "SCRIPT ERROR: Parse Error: bad token\n  at: GDScript::reload (res://tests/test_input.gd:9)"
            .into(),
    };
    let error = read_report(&path, &output).unwrap_err().to_string();
    assert!(error.contains("res://tests/test_input.gd:9"), "{error}");
    assert!(error.contains("GUT did not produce a complete report"));

    std::fs::write(&path, "<testsuites tests=\"0\"/>")?;
    let error = read_report(&path, &output).unwrap_err().to_string();
    assert!(error.contains("res://tests/test_input.gd:9"), "{error}");
    assert!(error.contains("GUT report is empty, truncated or inconsistent"));

    // A readable report is still available for review; execute checks engine
    // output independently of its test counts before setting the verdict.
    std::fs::write(
        &path,
        report("<testcase status=\"fail\"><failure message=\"wrong score\"/></testcase>"),
    )?;
    assert_eq!(read_report(&path, &output)?.cases[0].message, "wrong score");
    Ok(())
}

#[test]
fn explicit_missing_suites_never_shrink_required_scope() {
    let config = json!({"code":{"directories":["tests", "integration"]}});
    assert!(directories(&config, |d| d == "tests").is_err());
    assert_eq!(
        directories(&config, |_| true).unwrap(),
        ["tests", "integration"]
    );
    assert_eq!(
        directories(&json!({}), |d| d == "tests").unwrap(),
        ["tests"]
    );
    assert!(directories(&json!({"code":{"directories":[]}}), |_| true).is_err());
    assert!(directories(&json!({"code":{"directories":"tests"}}), |_| true).is_err());
}

#[test]
fn archived_code_receipt_requires_every_explicit_directory_from_the_frozen_manifest(
) -> anyhow::Result<()> {
    use super::{code, repository, test_support::Fixture};
    use std::fs;

    let fixture = Fixture::new()?;
    let extra = fixture.project.join("integration");
    fs::create_dir(&extra)?;
    fs::write(extra.join("test_io.gd"), "extends GutTest\n")?;
    let manifest = fixture.project.join("beaver.validation.json");
    fs::write(
        &manifest,
        r#"{"code":{"directories":["tests","integration"]}}"#,
    )?;
    let mut run = fixture.run(None)?;
    fixture.passing_code(&mut run)?;
    run.code
        .as_mut()
        .unwrap()
        .directories
        .push("integration".into());

    // Neither a reported all-pass count nor changing the live project scope
    // can excuse the missing directory in this frozen candidate.
    fs::write(&manifest, r#"{"code":{"directories":["tests"]}}"#)?;
    let error = code::validate(&fixture.files, &run).unwrap_err();
    assert_eq!(error.to_string(), "GUT 未在必测目录执行用例：integration");

    let xml = concat!(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n",
        "<testsuites name=\"GutTests\" failures=\"0\" tests=\"2\">",
        "<testsuite name=\"tests/test_game.gd\" tests=\"1\" failures=\"0\" skipped=\"0\">",
        "<testcase name=\"test_default_value\" classname=\"tests/test_game.gd\" status=\"pass\" assertions=\"1\"/>",
        "</testsuite>",
        "<testsuite name=\"integration/test_io.gd.TestIO\" tests=\"1\" failures=\"0\" skipped=\"0\">",
        "<testcase name=\"test_io\" classname=\"integration/test_io.gd.TestIO\" status=\"pass\" assertions=\"1\"/>",
        "</testsuite></testsuites>"
    );
    let report_path = repository::run_dir(&fixture.files, &run.id)?.join("gut.xml");
    fs::write(&report_path, xml)?;
    let report = run.code.as_mut().unwrap();
    report.cases = parse_report(xml)?;
    report.report_sha256 = format!("{:x}", Sha256::digest(xml.as_bytes()));
    report.passed = 2;
    code::validate(&fixture.files, &run)?;
    Ok(())
}

#[test]
fn archived_code_validation_checks_actual_frozen_manifest_bytes() -> anyhow::Result<()> {
    use super::{code, repository, test_support::Fixture};
    use std::fs;

    let fixture = Fixture::new()?;
    let original = br#" {"code":{"directories":["tests"]}}"#;
    let manifest = fixture.project.join("beaver.validation.json");
    fs::write(&manifest, original)?;
    let mut run = fixture.run(None)?;
    fixture.passing_code(&mut run)?;
    code::validate(&fixture.files, &run)?;

    let frozen = fixture
        .files
        .blob(&run.snapshot["beaver.validation.json"])?;
    let mut replaced = *original;
    replaced[0] = b'\t';
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(original)?,
        serde_json::from_slice::<serde_json::Value>(&replaced)?
    );
    // Editing the working project is not a change to the historical candidate.
    fs::write(&manifest, replaced)?;
    code::validate(&fixture.files, &run)?;

    fs::write(&frozen, replaced)?;
    assert_eq!(
        code::validate(&fixture.files, &run)
            .unwrap_err()
            .to_string(),
        "Frozen validation manifest changed"
    );
    let log = repository::run_dir(&fixture.files, &run.id)?.join("gut.log");
    fs::write(&log, "Changed GUT output")?;
    assert!(code::validate(&fixture.files, &run)
        .unwrap_err()
        .to_string()
        .contains("gut.log"));

    fs::write(log, "Unit fixture: 1 passed")?;
    fs::write(frozen, original)?;
    code::validate(&fixture.files, &run)
}
