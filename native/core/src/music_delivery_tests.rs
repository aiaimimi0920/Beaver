use super::*;
use std::io::Cursor;

const START: &str = "music/first.bmus";
const OTHER: &str = "music/second.bmus";
const TAKE: &str = "music/show.btake";
const FIRST: &[u8] = include_bytes!("../../../resources/music/harbor.bmus");
const SECOND: &[u8] = include_bytes!("../../../resources/music/rain.bmus");

// Godot v2 sidecar with an absolute data base. The integration contract
// independently exercises a real exported v3 executable with two scores.
fn sidecar(entries: &[(&str, &[u8])]) -> Cursor<Vec<u8>> {
    let mut bytes = vec![];
    let mut payload = vec![];
    for word in [u32::from_le_bytes(*b"GDPC"), 2, 4, 4, 0, 0] {
        bytes.extend(word.to_le_bytes());
    }
    bytes.resize(96, 0);
    bytes.extend((entries.len() as u32).to_le_bytes());
    for (name, data) in entries {
        let mut path = format!("res://{name}").into_bytes();
        path.resize(path.len().next_multiple_of(4), 0);
        bytes.extend((path.len() as u32).to_le_bytes());
        bytes.extend(path);
        bytes.extend((payload.len() as u64).to_le_bytes());
        bytes.extend((data.len() as u64).to_le_bytes());
        bytes.extend([0; 20]);
        payload.extend_from_slice(data);
    }
    let base = bytes.len() as u64;
    bytes[24..32].copy_from_slice(&base.to_le_bytes());
    bytes.extend(payload);
    Cursor::new(bytes)
}

fn freeze(entries: &[(&str, &[u8])]) -> Delivery {
    let mut source = Snapshot::from([(SCENE.to_owned(), digest(b"startup"))]);
    for (name, raw) in entries {
        source.insert(name.to_string(), digest(raw));
    }
    Delivery::freeze(&source)
}

#[test]
fn all_packed_rules_are_compiled_but_unpublished_drafts_stay_private() -> Result<()> {
    let mut session = Session::live(std::str::from_utf8(SECOND)?)?;
    session.render(&mut [[0.0; 2]; 257], |_| {});
    let take = session.snapshot()?;
    let rules = [(START, FIRST), (OTHER, SECOND), (TAKE, take.as_bytes())];
    let delivery = freeze(&rules);
    let audit = delivery.audit(&mut sidecar(&rules), true, START, FIRST)?;
    let records = audit.rules;
    assert_eq!(records.len(), 3);
    for (row, (name, data)) in records.iter().zip(rules) {
        assert_eq!(row.path, name);
        assert_eq!(row.bytes, data.len() as u64);
        assert_eq!(row.sha256, digest(data));
    }
    let public = delivery.audit(&mut sidecar(&rules[..2]), true, START, FIRST)?;
    assert_eq!(public.rules, records[..2]);
    assert!(!public.comparisons.contains_key(TAKE));
    assert_eq!(audit.comparisons[TAKE], audit.comparisons[OTHER]);
    assert_eq!(audit.comparisons[TAKE]["sameScoreAs"], json!(["rain"]));
    assert_eq!(audit.comparisons[TAKE]["scoreSha256"], digest(SECOND));
    assert_eq!(audit.comparisons[START]["instrumentMatches"], json!([]));
    let hidden = freeze(&[(START, FIRST), (OTHER, b"OggS")]);
    assert_eq!(
        hidden
            .audit(&mut sidecar(&rules[..1]), true, START, FIRST)?
            .rules
            .len(),
        1
    );
    Ok(())
}

#[test]
fn startup_take_has_its_own_budget_and_must_be_present_verbatim() -> Result<()> {
    let mut session = Session::live(std::str::from_utf8(SECOND)?)?;
    session.render(&mut [[0.0; 2]; 127], |_| {});
    let small = session.snapshot()?;
    let mut full = small.clone();
    full.push_str(&" ".repeat(MAX_TAKE_BYTES - full.len()));
    let entries = [(TAKE, full.as_bytes())];
    let job = freeze(&entries);
    let audit = job.audit(&mut sidecar(&entries), true, TAKE, full.as_bytes())?;
    assert_eq!(audit.rules[0].bytes, MAX_TAKE_BYTES as u64);
    assert_eq!(audit.comparisons[TAKE]["scoreSha256"], digest(SECOND));
    for mut bad in [
        sidecar(&[(START, FIRST)]),
        sidecar(&[(TAKE, small.as_bytes())]),
    ] {
        assert!(job.audit(&mut bad, true, TAKE, full.as_bytes()).is_err());
    }
    full.push(' ');
    let oversized = [(TAKE, full.as_bytes())];
    assert!(freeze(&oversized)
        .audit(&mut sidecar(&oversized), true, TAKE, full.as_bytes())
        .is_err());
    Ok(())
}

#[test]
fn renamed_and_edited_presets_are_compared_by_content_without_claiming_origin() -> Result<()> {
    let mut score: Value = serde_json::from_slice(SECOND)?;
    let renamed = "music/harbor.bmus";
    let compare = |score: &Value| -> Result<Value> {
        let raw = serde_json::to_vec(score)?;
        let entries = [(renamed, raw.as_slice())];
        let audit = freeze(&entries).audit(&mut sidecar(&entries), true, renamed, &raw)?;
        Ok(audit.comparisons[renamed].clone())
    };
    let original = compare(&score)?;
    assert_eq!(original["sameScoreAs"], json!(["rain"]));
    assert_ne!(original["scoreSha256"], digest(SECOND));
    score["bars"][4]["drums"] = json!("................");
    let drums = compare(&score)?;
    assert_eq!(drums["sameScoreAs"], json!([]));
    assert_eq!(drums["sameMelodyGridAs"], json!(["rain"]));
    score["bars"][1]["melody"][0][1] = json!(5);
    score["studio"]["instruments"][1]["gain"] = json!(80);
    score["studio"]["instruments"][2]["id"] = json!("haze");
    score["performance"]["tracks"][0]["voice"] = json!("haze");
    score["performance"]["cues"][2]["voice"] = json!("haze");
    let changed = compare(&score)?;
    assert_eq!(changed["sameMelodyGridAs"], json!([]));
    assert_eq!(
        changed["instrumentMatches"],
        json!([
            {"id":"silk","preset":"rain","instrument":"silk"},
            {"id":"haze","preset":"rain","instrument":"mist"}
        ])
    );
    Ok(())
}

#[test]
fn old_source_notes_cannot_describe_a_new_player() -> Result<()> {
    if super::super::NOTICES.is_empty() {
        return Ok(());
    }
    let notes = std::str::from_utf8(super::super::NOTICES)?;
    provenance::check_notes(notes)?;
    for key in [
        "lowbias32",
        "godot/player.gd",
        "godot/beaver_music.gdextension",
    ] {
        assert!(provenance::check_notes(&notes.replace(key, "old")).is_err());
    }
    Ok(())
}

#[test]
fn a_valid_startup_does_not_authorize_untrusted_siblings() {
    for (path, data, reason) in [
        (OTHER, &b"OggS"[..], "乐谱无效"),
        (OTHER, &b"RIFF....WAVE"[..], "乐谱无效"),
        (TAKE, &b"{}"[..], "演奏记录无效"),
        (OTHER, &[255, 254][..], "不是 UTF-8"),
        ("music/SECOND.BMUS", SECOND, "无效"),
        ("music/../second.bmus", SECOND, "路径无效"),
        ("music/second.bmus\0.fake", SECOND, "路径无效"),
    ] {
        let entries = [(START, FIRST), (path, data)];
        let error = freeze(&entries)
            .audit(&mut sidecar(&entries), true, START, FIRST)
            .unwrap_err();
        assert!(format!("{error:#}").contains(reason), "{error:#}");
    }
    let original = [(START, FIRST), (OTHER, SECOND)];
    let delivery = freeze(&original);
    for (name, data, reason) in [
        (OTHER, FIRST, "快照不符"),
        (START, FIRST, "重复"),
        ("Music/first.bmus", FIRST, "重复"),
        ("music/added.bmus", FIRST, "不在导出快照"),
    ] {
        let mut pack = sidecar(&[(START, FIRST), (name, data)]);
        let error = delivery.audit(&mut pack, true, START, FIRST).unwrap_err();
        assert!(format!("{error:#}").contains(reason), "{error:#}");
    }
}

#[test]
fn import_cannot_silently_remove_or_redirect_the_frozen_player() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = temp.path();
    let delivery = || freeze(&[(START, FIRST)]);
    let missing = delivery().capture(root, root).unwrap_err();
    assert!(missing.to_string().contains("启动场景发生变化"));
    std::fs::create_dir_all(root.join("addons/beaver_music"))?;
    std::fs::write(root.join(SCENE), "changed")?;
    let err = delivery().capture(root, root).unwrap_err();
    assert!(err.to_string().contains("启动场景发生变化"));
    Ok(())
}
