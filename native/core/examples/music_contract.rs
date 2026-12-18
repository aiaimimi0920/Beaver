//! Host contract, not a game creation or a listening acceptance test.
use anyhow::{ensure, Context, Result};
use beaver_core::{
    documents, export_bundle, files::Files, game_export, media::Media, music_runtime, process,
    projects, store::Store,
};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
    time::Duration,
};

#[path = "../../../tests/music-godot/backing.rs"]
mod backing;
#[path = "../../../tests/music-godot/delivery.rs"]
mod delivery;
#[path = "../../../tests/music-godot/device.rs"]
mod device;
#[path = "../../../tests/music-godot/fidelity.rs"]
mod fidelity;
#[path = "../../../tests/music-godot/impact.rs"]
mod impact;
#[path = "../../../tests/music-godot/instruments.rs"]
mod instruments;
#[path = "../../../tests/music-godot/interaction.rs"]
mod interaction;
#[path = "../../../tests/music-godot/mixer.rs"]
mod mixer;
#[path = "../../../tests/music-godot/passage.rs"]
mod passage;
#[path = "../../../tests/music-godot/sections.rs"]
mod sections;
#[path = "../../../tests/music-godot/startup.rs"]
mod startup;
#[path = "../../../tests/music-godot/stress.rs"]
mod stress;
#[path = "../../../tests/music-godot/tracks.rs"]
mod tracks;

fn host(exe: &Path, work: &Path, editor: bool, log: &Path, device: bool) -> Result<Value> {
    timed_host(exe, work, editor, log, device, if device { 25 } else { 60 })
}

fn timed_host(
    exe: &Path,
    work: &Path,
    editor: bool,
    log: &Path,
    device: bool,
    seconds: u64,
) -> Result<Value> {
    let cwd = work.to_str().context("cwd")?;
    let mut args = if device {
        vec![
            "--display-driver",
            "headless",
            "--audio-driver",
            "WASAPI",
            "--max-fps",
            "60",
            "--verbose",
        ]
    } else {
        vec!["--headless"]
    };
    if editor {
        args.extend(["--path", "."]);
    }
    let run = process::run(
        exe,
        &args,
        Some(Path::new(cwd.trim_start_matches(r"\\?\"))),
        Duration::from_secs(seconds),
    )?;
    fs::write(log, &run.text)?;
    ensure!(
        run.code == 0 && !run.text.contains("ERROR:") && !run.text.contains("SCRIPT ERROR"),
        "host failure {}: {}",
        run.code,
        run.text
    );
    let line = run
        .text
        .lines()
        .find_map(|s| s.strip_prefix("BEAVER_MUSIC_OK "))
        .with_context(|| format!("no receipt: {}", run.text))?;
    let proof: Value = serde_json::from_str(line)?;
    ensure!(proof["editor"] == editor, "wrong host: {proof}");
    Ok(proof)
}

fn probe(
    exe: &Path,
    work: &Path,
    editor: bool,
    log: &Path,
    revision: &Value,
    device: bool,
    pair: bool,
) -> Result<Value> {
    // Each of the two 84 BPM scores plays through beat 21 and replays,
    // before the independent two-cycle digest passes.
    let proof = if pair {
        timed_host(exe, work, editor, log, false, 105)?
    } else {
        host(exe, work, editor, log, device)?
    };
    ensure!(
        &proof["sha256"] == revision
            && &proof["output"]["loadedSha256"] == revision
            && proof["output"]["loadedPath"] == proof["score"],
        "wrong host or score: {proof}"
    );
    ensure!(proof["output"]["skips"] == 0, "generator underrun: {proof}");
    if device || proof["score"] == "res://music/tracks.bmus" {
        device::verify_stalls(&proof, device)?;
    }
    if device {
        device::verify(&proof)?;
    }
    ensure!(
        proof["replayOutput"]["skips"] == 0
            && proof["replayOutput"]["takeFrames"] == proof["output"]["frames"]
            && proof["replayOutput"]["peak"] == proof["output"]["peak"],
        "invalid replay: {proof}"
    );
    Ok(proof)
}

#[tokio::main]
async fn main() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let output = PathBuf::from(args.next().context("evidence parent required")?)
        .join(format!("music-{}", uuid::Uuid::new_v4()));
    let godot = fs::canonicalize(PathBuf::from(
        args.next().context("Godot executable required")?,
    ))?;
    fs::create_dir(&output)?;
    println!("evidence: {}", output.display());
    let data = output.join("data");
    let mut store = Store::open(&data)?;
    let designs = serde_json::from_str(include_str!("../../../dist-native/design-catalog.json"))?;
    let plans: Value =
        serde_json::from_str(include_str!("../../../dist-native/blueprint-catalog.json"))?;
    let templates = serde_json::from_str(include_str!("../../../dist-native/templates.json"))?;
    let project = projects::create_project(
        &store,
        &data,
        json!({"parent":output,"name":"MusicContract","template":"blank","blueprint":plans["default"]}),
        &designs,
        &plans,
        &templates,
    )?;
    let root = Path::new(project["path"].as_str().context("project directory")?);
    fs::write(
        root.join("main.tscn"),
        include_str!("../../../tests/music-godot/main.tscn"),
    )?;
    let files = Files::new(data.clone());
    let variant = args.next();
    let variant = variant.as_deref().and_then(|v| v.to_str());
    if variant == Some("take") {
        return startup::verify(
            &mut store,
            &files,
            &project,
            &output,
            &godot,
            args.collect(),
        );
    }
    fs::write(
        root.join("probe.gd"),
        include_str!("../../../tests/music-godot/probe.gd"),
    )?;
    fs::write(
        root.join("burst.gd"),
        include_str!("../../../tests/music-godot/burst.gd"),
    )?;
    let passage = variant == Some("passage");
    let duet = variant == Some("duet") || passage;
    let device = matches!(variant, Some("device" | "strike-device"));
    let media = Media::new(root.to_path_buf(), "{}")?;
    let mut second = None;
    let (path, score): (&str, Value) = match variant {
        Some("passage") => {
            let blobs = PathBuf::from(
                args.next()
                    .context("passage needs the .60 blob directory")?,
            );
            ensure!(args.next().is_none(), "unexpected passage argument");
            second = Some(
                passage::restore(&mut store, &files, &project, &output, &blobs, &media).await?,
            );
            (passage::START, Value::Null)
        }
        None | Some("rain" | "duet") => (
            "music/rain.bmus",
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        Some("harbor") => (
            "music/harbor.bmus",
            serde_json::from_str(include_str!("../../../resources/music/harbor.bmus"))?,
        ),
        Some("stress") => ("music/stress.bmus", stress::score(true)?),
        Some("device" | "strike-device") => {
            // Same synthesis load as stress. Only the final three faders
            // are attenuated, without changing user or system volume.
            let mut score = stress::score(true)?;
            score["performance"]["mixer"] =
                json!({"music":8,"ambience":8,"effects":8,"duck":50,"recover":200});
            if variant == Some("strike-device") {
                stress::use_impacts(&mut score);
                ("music/strike-device.bmus", score)
            } else {
                ("music/device.bmus", score)
            }
        }
        Some("mixer") => ("music/mixer.bmus", mixer::score()?),
        Some("bowed") => {
            let mut score: Value =
                serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?;
            let silk = &mut score["studio"]["instruments"][0];
            silk["model"] = json!("bowed");
            silk["attack"] = json!(65);
            silk["vibrato"] = json!(23);
            score["bars"][0]["melody"] = json!([[0, 7, 12], [13, 4, 3]]);
            score["studio"]["pickup"]["instrument"] = json!("silk");
            ("music/bowed.bmus", score)
        }
        Some("bindings") => (
            "music/bindings.bmus",
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        Some("backing") => (
            backing::PATH,
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        Some("impact") => (
            impact::PATH,
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        Some("sections") => (
            sections::PATH,
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        Some("split") => (
            instruments::PATH,
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        Some("tracks") => (
            tracks::PATH,
            serde_json::from_str(include_str!("../../../resources/music/rain.bmus"))?,
        ),
        _ => anyhow::bail!(
            "expected rain, harbor, bowed, stress, device, strike-device, duet, passage, mixer, split, tracks, backing, sections, impact or bindings"
        ),
    };
    if !passage {
        let created = media
            .call("beaver_music_score", json!({"path":path,"score":score}))
            .await?;
        if variant == Some("mixer") {
            mixer::edit(&media, root, path, &created).await?;
        }
        if matches!(
            variant,
            Some("bindings" | "tracks" | "backing" | "sections" | "impact")
        ) {
            interaction::edit(&media, root, path, &created).await?;
        }
        if path == impact::PATH {
            impact::edit(&media, root, &output).await?;
        }
        if path == sections::PATH {
            sections::edit(&media, root, &output).await?;
        }
        if path == backing::PATH {
            backing::edit(&media, root, &output).await?;
        }
        if path == tracks::PATH {
            tracks::edit(&media, root, &output).await?;
        }
        if path == instruments::PATH {
            instruments::edit(&media, root, &created, &output).await?;
        }
    }
    let doc = documents::read_document(root, path)?;
    let revision = &doc["revision"];
    let quality: Value = serde_json::from_str(
        &media
            .call("beaver_music_check", json!({"path":path}))
            .await?,
    )?;
    ensure!(
        &quality["revision"] == revision && quality["report"]["warnings"] == json!([]),
        "unexpected rehearsal diagnostics: {quality}"
    );
    fs::write(
        output.join("quality.json"),
        serde_json::to_vec_pretty(&quality)?,
    )?;
    let task = music_runtime::attach(
        &mut store,
        &files,
        project["id"].as_str().context("project id")?,
        path,
        revision.as_str().context("revision")?,
    )?;
    ensure!(task["status"] == "completed", "installation failed");
    // Optional prior host-contract artifact. No previous code is ever loaded.
    let upgraded = if let Some(prior) = args.next() {
        let relative = "addons/beaver_music";
        for name in [
            "beaver_music_godot.dll",
            "player.gd",
            "beaver_music.gdextension",
        ] {
            fs::copy(
                Path::new(&prior).join(relative).join(name),
                root.join(relative).join(name),
            )?;
        }
        let id = project["id"].as_str().context("project id")?;
        let rev = revision.as_str().context("revision")?;
        let old = files.capture(root)?;
        ensure!(
            music_runtime::attach(&mut store, &files, id, path, rev).is_err()
                && files.capture(root)? == old,
            "silently upgraded a previous installation"
        );
        let task = music_runtime::attach_with_upgrade(&mut store, &files, id, path, rev, true)?;
        ensure!(
            task["status"] == "completed" && files.capture(root)? != old,
            "upgrade failed"
        );
        beaver_core::task_actions::rollback(
            &mut store,
            &files,
            task["id"].as_str().context("task id")?,
            vec![],
        )?;
        ensure!(
            files.capture(root)? == old,
            "upgrade rollback did not restore old version"
        );
        music_runtime::attach_with_upgrade(&mut store, &files, id, path, rev, true)?;
        true
    } else {
        false
    };
    let cancel = AtomicBool::new(false);
    if variant == Some("duet") {
        delivery::negative_export(&files, &project, &output, &godot, &cancel)?;
    }
    game_export::import_project(&godot, root, &output.join("import.log"), &cancel)?;
    let editor = probe(
        &godot,
        root,
        true,
        &output.join("editor.log"),
        revision,
        device,
        passage,
    )?;
    let frozen = files.capture(root)?;
    let job = game_export::prepare(&files, &data, &project, &output, "Windows Desktop")?;
    let result = game_export::execute(job, &godot, &cancel)?;
    let folder = Path::new(result["path"].as_str().context("export directory")?);
    let bundle = export_bundle::verify(folder)?;
    let delivery = export_bundle::capture(folder)?;
    for record in &delivery {
        ensure!(
            matches!(
                record.path.as_str(),
                "Game.exe"
                    | "Game.pck"
                    | "beaver_music_godot.dll"
                    | "BEAVER-MUSIC-NOTICES.txt"
                    | "BEAVER-MUSIC-RULES.json"
                    | "import.log"
            ),
            "unexpected contract dependency: {}",
            record.path
        );
    }
    let pack = music_runtime::contract_inventory(
        folder,
        path,
        &fs::read(root.join(path))?,
        duet.then_some((
            delivery::OTHER,
            second.as_deref().unwrap_or(delivery::HARBOR),
        )),
    )?;
    fs::write(
        output.join("inventory.json"),
        serde_json::to_vec_pretty(&json!({"files":delivery,"pack":pack,"project":frozen}))?,
    )?;
    let game = probe(
        &folder.join("Game.exe"),
        folder,
        false,
        &output.join("release.log"),
        revision,
        device,
        passage,
    )?;
    if !device {
        fidelity::compare(root, path, duet, &editor, &game, &output)?;
    }
    for host in [&editor, &game] {
        delivery::verify(folder, path, &pack, duet, host)?;
        if passage {
            passage::verify(host, &quality)?;
        } else if variant == Some("mixer") {
            mixer::verify(&quality["report"], host)?;
        } else if !device {
            ensure!(
                host["output"]["mix"] == json!({}) && quality["report"]["mix"].is_null(),
                "legacy score unexpectedly enabled mixer"
            );
        }
    }
    ensure!(
        editor["beats"] == game["beats"]
            && editor["bars"] == game["bars"]
            && editor["states"] == game["states"]
            && editor["sections"] == game["sections"]
            && editor["quantized"] == game["quantized"],
        "different timeline"
    );
    if matches!(
        path,
        "music/rain.bmus" | "music/bowed.bmus" | instruments::PATH
    ) {
        ensure!(
            game["quantized"] == json!([53333, 106666])
                && game["sections"] == json!([["porch", 0], ["courtyard", 213333]]),
            "missing performance events"
        );
    }
    if matches!(
        path,
        "music/bindings.bmus" | tracks::PATH | backing::PATH | sections::PATH | impact::PATH
    ) {
        interaction::verify(path, &quality["report"]["bindings"], &editor, &game)?;
    }
    if path == "music/stress.bmus" || device {
        for result in [&editor, &game] {
            let bursts = result["bursts"].as_array().context("missing burst times")?;
            ensure!(
                bursts.len() >= 6
                    && result["recordedEvents"] == 2 + 8 * bursts.len()
                    && result["output"]["rejected"] == bursts.len(),
                "incomplete full-pool exercise: {result}"
            );
        }
    }
    ensure!(
        editor["renderHash"] == game["renderHash"]
            && editor["renderHash"].as_str().is_some_and(|s| s.len() == 64)
            && editor["precisionHashes"] == game["precisionHashes"]
            && ["15", "19", "23"].iter().all(|bits| {
                editor["precisionHashes"][*bits]
                    .as_str()
                    .is_some_and(|s| s.len() == 64)
            }),
        "different synthesizer output"
    );
    ensure!(
        files.capture(root)? == frozen,
        "source changed during export"
    );
    ensure!(
        editor["replayedBeats"] == (if passage { 21 } else { 9 })
            && game["replayedBeats"] == editor["replayedBeats"]
            && editor["recordedEvents"] == game["recordedEvents"],
        "missing replay proof"
    );
    let proof =
        json!({"editor":editor,"release":game,"bundle":bundle,"godot":godot,"upgraded":upgraded});
    fs::write(
        output.join("proof.json"),
        serde_json::to_vec_pretty(&proof)?,
    )?;
    println!("{proof}");
    Ok(())
}
