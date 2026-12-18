//! Check real Nightbar saves from the project and exported game, not generated inputs.
use anyhow::{ensure, Context, Result};
use beaver_music::{Action, Beat, Session, Song, State, MAX_BYTES, MAX_TAKE_BYTES};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs::File, io::Read, path::Path};

fn read(path: &Path, limit: usize) -> Result<String> {
    let mut text = String::new();
    File::open(path)?
        .take(limit as u64 + 1)
        .read_to_string(&mut text)?;
    ensure!(text.len() <= limit, "文件过大：{}", path.display());
    Ok(text)
}

fn inspect(source: &str, raw: &str) -> Result<Value> {
    let mut session = Session::replay(raw)?;
    let doc: Value = serde_json::from_str(raw)?;
    ensure!(doc["source"] == source, "游戏使用了其他版本的乐谱");
    let events: Vec<(u64, Action)> = serde_json::from_value(doc["events"].clone())?;
    let mut inputs = Vec::new();
    for (frame, action) in events {
        let Action::Binding(binding) = action else {
            anyhow::bail!("不是调饮操作");
        };
        inputs.push((frame, binding.signal, binding.value));
    }
    let sequence = inputs
        .iter()
        .map(|(_, name, _)| name.as_str())
        .collect::<Vec<_>>();
    // Two empty submissions give two immediate clinks but only one jump.
    // Re-serving or adding after success must produce no extra controls.
    let first = [
        "customer",
        "mistake",
        "clink",
        "clink",
        "pour",
        "pour",
        "pour",
        "satisfied",
        "cheers",
        "customer",
    ];
    let rest = [
        "pour",
        "pour",
        "pour",
        "satisfied",
        "cheers",
        "customer",
        "pour",
        "pour",
        "pour",
        "satisfied",
        "cheers",
        "dawn",
        "last_call",
    ];
    ensure!(
        sequence == first || sequence == [first.as_slice(), rest.as_slice()].concat(),
        "调饮操作不符：{sequence:?}"
    );
    for (index, (_, _, value)) in inputs.iter().enumerate() {
        let expected = match index {
            0 => 0.0,
            7 => 1.0 / 3.0,
            9 => 0.5,
            13 => 2.0 / 3.0,
            _ => 1.0,
        };
        ensure!(*value == expected, "输入 {index} 的调饮进度错误");
    }
    let mut bars = Vec::new();
    let mut out = [[0.0; 2]; 1313];
    while session.render(&mut out, |beat| {
        if beat.beat == 0 {
            bars.push(beat);
        }
    }) > 0
    {}
    let downbeat = |input: usize| -> Result<Beat> {
        bars.iter()
            .find(|beat| beat.frame >= inputs[input].0)
            .copied()
            .context("记录尚未覆盖下一小节")
    };
    let mut jumps = Vec::new();
    for (input, mode, score_bar) in [
        (1, State::Tension, 4),
        (7, State::Explore, 2),
        (13, State::Explore, 2),
        (19, State::Explore, 2),
        (21, State::Explore, 0),
    ] {
        if input >= inputs.len() {
            break;
        }
        let beat = downbeat(input)?;
        ensure!(
            beat.state == mode && beat.score_bar == score_bar,
            "第 {input} 个输入未独立生效：{beat:?}"
        );
        jumps.push(json!({"signal":inputs[input].1,"frame":beat.frame,
            "bar":beat.bar,"scoreBar":beat.score_bar,"mode":beat.state}));
    }
    let report = Session::inspect_take(raw, || false)?;
    let mix = report.mix.context("缺少分组混音")?;
    ensure!(
        report.changes == 2 && report.unplayed.is_empty(),
        "切换或起音未完成"
    );
    ensure!(
        mix.music > 0.0 && mix.ambience > 0.0 && mix.effects > 0.0 && mix.max_duck > 0.0,
        "存在无信号分组或未触发避让"
    );
    Ok(json!({"sha256":format!("{:x}", Sha256::digest(raw)),
        "inputs": inputs,"jumps":jumps,"report":report}))
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    ensure!(
        args.len() == 3,
        "需要 nightbar.bmus、项目和发行包各一份 .btake"
    );
    let source = read(Path::new(&args[0]), MAX_BYTES)?;
    let project = read(Path::new(&args[1]), MAX_TAKE_BYTES)?;
    let exported = read(Path::new(&args[2]), MAX_TAKE_BYTES)?;
    ensure!(project != exported, "不能重复使用同一份演奏记录");
    let score = Song::compile(&source)?.inspect(|| false)?;
    for (signal, cue) in [("pour", "pickup"), ("clink", "step")] {
        let event = score
            .bindings
            .iter()
            .find(|b| b.signal == signal)
            .context("缺少即时绑定")?;
        ensure!(
            event.cue.as_deref() == Some(cue) && event.attack_frame == Some(event.request_frame),
            "{signal} 未映射到即时音效"
        );
        ensure!(
            score
                .cues
                .iter()
                .any(|c| c.event == cue && c.effects_response_frame.is_some()),
            "{cue} 音效组静音"
        );
    }
    let proof = json!({"score":score,"project":inspect(&source, &project)?,
        "export":inspect(&source,&exported)?});
    println!("{}", serde_json::to_string_pretty(&proof)?);
    Ok(())
}
