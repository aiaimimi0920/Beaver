//! Short rescore contract. Keep the original in the project as a private
//! sibling, and verify that the launch binding selects only the new take.
use super::*;
use beaver_music::Session;
use music_runtime::StartupMode;
use std::{ffi::OsString, io::Read};

const START: &str = "music/opening.btake";
const OTHER: &str = "music/private.btake";

fn input(path: &OsString, limit: usize) -> Result<String> {
    let mut text = String::new();
    fs::File::open(path)?
        .take(limit as u64 + 1)
        .read_to_string(&mut text)?;
    ensure!(text.len() <= limit, "oversized input");
    Ok(text)
}

fn expected(raw: &str) -> Result<Value> {
    let mut session = Session::replay(raw)?;
    let frames = session.length().context("not a replay")?;
    ensure!(
        (48000..=1440000).contains(&frames),
        "use a 1–30 second performance"
    );
    let mut beats = Vec::new();
    let mut bars = Vec::new();
    let mut peak = 0.0_f32;
    let mut out = [[0.0; 2]; 733];
    while session.frame() < frames {
        let mut start = None;
        let count = session.render(&mut out, |b| {
            beats.push(json!([b.frame, b.bar, b.beat, b.state]));
            if b.beat == 0 {
                start = Some(b);
            }
        });
        if let Some(b) = start {
            bars.push(json!([
                b.frame,
                b.bar,
                b.score_bar,
                session.section(b.score_bar).unwrap_or("")
            ]));
        }
        for &[l, r] in &out[..count] {
            peak = peak.max(l.abs()).max(r.abs());
        }
    }
    let mix = session
        .mix_levels()
        .context("use a mixed score with gameplay effects")?;
    ensure!(
        mix.max_duck > 0.0 && mix.effects > 0.0 && peak > 0.01 && peak < 1.0,
        "expected interaction, ducking and audible mix"
    );
    let take: Value = serde_json::from_str(raw)?;
    let inputs = take["events"].as_array().context("inputs")?.len();
    Ok(json!({"frames":frames,"beats":beats,"bars":bars,"peak":peak,"mix":mix,"inputs":inputs}))
}

fn compare(proof: &Value, oracle: &Value, revision: &Value) -> Result<()> {
    let out = &proof["output"];
    let tail = &proof["tailStall"];
    let frames = oracle["frames"].as_u64().context("reference length")?;
    ensure!(
        proof["completions"] == 1
            && proof["generatorReleased"] == true
            && tail["from"].as_u64().is_some_and(|n| n < frames)
            && tail["to"].as_u64().is_some_and(|n| n >= frames)
            && proof["score"] == format!("res://{START}")
            && proof["score"] == out["loadedPath"]
            && &proof["sha256"] == revision
            && &out["loadedSha256"] == revision
            && out["takeFrames"] == oracle["frames"]
            && out["driver"] == "Dummy"
            && out["skips"] == 0
            && out["rejected"] == 4
            && proof["bars"] == oracle["bars"]
            && proof["beats"] == oracle["beats"],
        "incorrect startup replay: {proof}"
    );
    for key in [
        "peak",
        "mix/music",
        "mix/ambience",
        "mix/effects",
        "mix/maxDuck",
        "mix/currentDuck",
    ] {
        let number = |value: &Value| -> Result<f32> {
            Ok(value
                .pointer(&format!("/{key}"))
                .and_then(Value::as_f64)
                .context("missing level")? as f32)
        };
        ensure!(number(out)? == number(oracle)?, "incorrect {key}: {out}");
    }
    Ok(())
}

pub fn verify(
    store: &mut Store,
    files: &Files,
    project: &Value,
    output: &Path,
    godot: &Path,
    args: Vec<OsString>,
) -> Result<()> {
    let [take, score] = args.as_slice() else {
        anyhow::bail!("take requires a gameplay .btake and revised .bmus")
    };
    let original = input(take, beaver_music::MAX_TAKE_BYTES)?;
    let revised = input(score, beaver_music::MAX_BYTES)?;
    let raw = Session::rescore(&original, &revised)?;
    let oracle = expected(&raw)?;
    let id = project["id"].as_str().context("project id")?;
    let root = Path::new(project["path"].as_str().context("project path")?);
    fs::write(root.join("probe.gd"), include_str!("startup.gd"))?;
    let mut revision = Value::Null;
    for (path, text) in [(OTHER, &original), (START, &raw)] {
        documents::save_document(store, files, id, path, text, None)?;
        revision = documents::read_document(root, path)?["revision"].clone();
        let task = music_runtime::attach_startup(
            store,
            files,
            id,
            path,
            revision.as_str().context("revision")?,
            StartupMode::Take,
            false,
        )?;
        ensure!(task["status"] == "completed", "installation failed");
    }
    let cancel = AtomicBool::new(false);
    game_export::import_project(godot, root, &output.join("import.log"), &cancel)?;
    let editor = host(godot, root, true, &output.join("editor.log"), false)?;
    compare(&editor, &oracle, &revision)?;
    let frozen = files.capture(root)?;
    let job = game_export::prepare(
        files,
        &output.join("data"),
        project,
        output,
        "Windows Desktop",
    )?;
    let result = game_export::execute(job, godot, &cancel)?;
    let folder = Path::new(result["path"].as_str().context("export directory")?);
    let bundle = export_bundle::verify(folder)?;
    let rules: Value = serde_json::from_slice(&fs::read(folder.join("BEAVER-MUSIC-RULES.json"))?)?;
    ensure!(
        rules["startup"] == START
            && rules["rules"] == json!([{"path":START,"sha256":revision,"bytes":raw.len()}]),
        "wrong packaged rules: {rules}"
    );
    let pack = music_runtime::contract_inventory(folder, START, raw.as_bytes(), None)?;
    let delivery = export_bundle::capture(folder)?;
    fs::write(
        output.join("inventory.json"),
        serde_json::to_vec_pretty(&json!({"files":delivery,"pack":pack,"project":frozen}))?,
    )?;
    let release = host(
        &folder.join("Game.exe"),
        folder,
        false,
        &output.join("release.log"),
        false,
    )?;
    compare(&release, &oracle, &revision)?;
    ensure!(files.capture(root)? == frozen, "export changed the project");
    let proof = json!({"editor":editor,"release":release,"bundle":bundle,"reference":oracle});
    fs::write(
        output.join("proof.json"),
        serde_json::to_vec_pretty(&proof)?,
    )?;
    println!(
        "startup replay: {} frames, {} inputs, {}",
        oracle["frames"], oracle["inputs"], revision
    );
    Ok(())
}
