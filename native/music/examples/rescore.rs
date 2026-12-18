//! Compare two rule sets on the same captured game inputs without exporting audio.
use anyhow::{ensure, Result};
use beaver_music::{Session, MAX_BYTES, MAX_TAKE_BYTES};
use serde_json::{json, value::RawValue, Value};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs::File, io::Read, path::Path};

fn read(path: &Path, limit: usize) -> Result<String> {
    let mut raw = String::new();
    File::open(path)?
        .take(limit as u64 + 1)
        .read_to_string(&mut raw)?;
    ensure!(raw.len() <= limit, "文件过大：{}", path.display());
    Ok(raw)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    ensure!(args.len() == 2, "需要原始 .btake 和候选 .bmus");
    let raw = read(Path::new(&args[0]), MAX_TAKE_BYTES)?;
    let source = read(Path::new(&args[1]), MAX_BYTES)?;
    let new = Session::rescore(&raw, &source)?;
    let fields = |text| serde_json::from_str::<BTreeMap<String, &RawValue>>(text);
    let a = fields(&raw)?;
    let b = fields(&new)?;
    for key in ["events", "frames", "rate", "format", "models"] {
        ensure!(a[key].get() == b[key].get(), "演奏记录的 {key} 被改写");
    }
    let text: String = serde_json::from_str(b["source"].get())?;
    ensure!(text == source, "候选乐谱不匹配");
    let mut first = Session::replay(&raw)?;
    let mut second = Session::replay(&new)?;
    let mut left = [[0.0; 2]; 1313];
    let mut right = left;
    let mut changed = 0;
    let mut first_delta = None;
    let mut peak_delta = 0.0_f32;
    loop {
        let frame = first.frame();
        let count = first.render(&mut left, |_| {});
        ensure!(second.render(&mut right, |_| {}) == count, "重放长度不符");
        if count == 0 {
            break;
        }
        for i in 0..count {
            if left[i] == right[i] {
                continue;
            }
            first_delta.get_or_insert(frame + i as u64);
            changed += 1;
            for ch in 0..2 {
                peak_delta = peak_delta.max((left[i][ch] - right[i][ch]).abs());
            }
        }
    }
    let sha = |text: &str| format!("{:x}", Sha256::digest(text));
    let summary = |text: &str| -> Result<Value> {
        let report = Session::inspect_take(text, || false)?;
        Ok(
            json!({"take":sha(text),"score":report.revision,"lufs":report.replay.lufs,
            "mix":report.mix,"changes":report.changes,"beats":report.beats,"events":report.events,
            "unplayed":report.unplayed,"warnings":report.warnings}),
        )
    };
    let proof = json!({"original":summary(&raw)?,"derived":summary(&new)?,
        "inputsSha256":sha(a["events"].get()),"frames":first.frame(),
        "differentFrames":changed,"firstDelta":first_delta,"peakDelta":peak_delta});
    println!("{}", serde_json::to_string_pretty(&proof)?);
    Ok(())
}
