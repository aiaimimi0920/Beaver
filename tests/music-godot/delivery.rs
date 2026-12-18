//! Additional assets in the fixed host contract, never in the release build.
use anyhow::{ensure, Context, Result};
use beaver_core::{export_bundle::Record, files::Files, game_export};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, io::Write, path::Path, sync::atomic::AtomicBool};

pub const OTHER: &str = "music/second.bmus";
pub const HARBOR: &[u8] = include_bytes!("../../resources/music/harbor.bmus");

pub fn negative_export(
    files: &Files,
    project: &Value,
    output: &Path,
    godot: &Path,
    cancel: &AtomicBool,
) -> Result<()> {
    let root = Path::new(project["path"].as_str().context("project directory")?);
    let other = root.join(OTHER);
    let target = output.join("negative");
    fs::create_dir(&target)?;
    // Not audio: a four-byte invalid signature to exercise actual inclusion.
    fs::File::create_new(&other)?.write_all(b"OggS")?;
    let job = game_export::prepare(
        files,
        &output.join("data"),
        project,
        &target,
        "Windows Desktop",
    )?;
    // Repair the live project *after* freezing. The invalid captured job must
    // still be rejected, not checked against the later valid live document.
    fs::write(&other, HARBOR)?;
    let err = game_export::execute(job, godot, cancel).expect_err("invalid extra score exported");
    let detail = format!("{err:#}");
    ensure!(
        detail.contains(OTHER) && detail.contains("乐谱无效"),
        "{detail}"
    );
    fs::write(target.join("rejection.txt"), detail)?;
    let mut bundles = 0;
    for entry in fs::read_dir(&target)? {
        let path = entry?.path();
        if path.is_dir() {
            ensure!(
                path.join("Game.exe").is_file(),
                "negative run did not export a pack"
            );
            ensure!(
                !path.join("export-manifest.json").try_exists()?
                    && !path.join("BEAVER-MUSIC-RULES.json").try_exists()?,
                "rejected package has a success receipt"
            );
            bundles += 1;
        }
    }
    ensure!(bundles == 1, "expected one failed export");
    Ok(())
}

pub fn verify(folder: &Path, path: &str, pack: &[Record], duet: bool, host: &Value) -> Result<()> {
    let report: Value = serde_json::from_slice(&fs::read(folder.join("BEAVER-MUSIC-RULES.json"))?)?;
    let expected = pack
        .iter()
        .filter(|r| r.path == path || r.path == OTHER)
        .collect::<Vec<_>>();
    ensure!(
        report["format"] == "beaver.music.inventory/1"
            && report["startup"] == path
            && report["runtimeVerified"] == false
            && expected.len() == if duet { 2 } else { 1 }
            && report["rules"] == serde_json::to_value(&expected)?,
        "rule inventory does not match the independently inspected pack"
    );
    let provenance = &report["provenance"];
    let sha = |file: &str| -> Result<String> {
        Ok(format!(
            "{:x}",
            Sha256::digest(fs::read(folder.join(file))?)
        ))
    };
    let scores = &provenance["scores"];
    ensure!(
        provenance["rightsVerified"] == false
            && provenance["noticesSha256"] == sha("BEAVER-MUSIC-NOTICES.txt")?
            && provenance["pluginSha256"] == sha("beaver_music_godot.dll")?
            && scores
                .as_object()
                .is_some_and(|s| s.len() == expected.len())
            && scores[path]["scoreSha256"] == host["sha256"],
        "source comparison must refer to the delivered files"
    );
    let preset = match path {
        "music/rain.bmus" => json!(["rain"]),
        "music/harbor.bmus" => json!(["harbor"]),
        _ => json!([]),
    };
    ensure!(
        scores[path]["sameScoreAs"] == preset,
        "incorrect score attribution"
    );
    if matches!(
        path,
        "music/mixer.bmus" | super::instruments::PATH | super::tracks::PATH
    ) {
        ensure!(
            scores[path]["sameMelodyGridAs"] == json!(["rain"])
                && scores[path]["instrumentMatches"]
                    .as_array()
                    .is_some_and(|p| p.len() == 3),
            "modified arrangement should still match melody and three presets"
        );
    }
    if duet {
        let other = pack
            .iter()
            .find(|r| r.path == OTHER)
            .context("missing second score")?;
        ensure!(
            host["secondSha256"] == other.sha256
                && scores[OTHER]["scoreSha256"] == other.sha256
                && scores[OTHER]["sameScoreAs"]
                    == if path == super::passage::START {
                        json!([])
                    } else {
                        json!(["harbor"])
                    },
            "host didn't read the second score"
        );
    } else {
        ensure!(host["secondSha256"] == "", "unexpected second score");
    }
    Ok(())
}
