//! Cross-check the editor's authored inspection takes on the production player.
//! Only the metrics leave this process; no PCM is written or returned.
use anyhow::{bail, ensure, Result};
use beaver_music::{Session, Song, MAX_BYTES, MAX_TAKE_BYTES, PICKUP_FRAMES, RATE};
use serde::Deserialize;
use serde_json::{json, Value};
use std::io::{self, Read};

fn input(limit: usize) -> Result<String> {
    let mut data = String::new();
    io::stdin()
        .lock()
        .take(limit as u64 + 1)
        .read_to_string(&mut data)?;
    ensure!(data.len() <= limit, "质检输入过大");
    Ok(data)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Pair {
    reference: String,
    variant: String,
    start: u64,
}

fn compare(pair: Pair) -> Result<Value> {
    let mut a = Session::replay(&pair.reference)?;
    let mut b = Session::replay(&pair.variant)?;
    let end = a.length().unwrap();
    ensure!(
        b.length() == Some(end)
            && end <= (4 * RATE + PICKUP_FRAMES) as u64
            && end
                .checked_sub(pair.start)
                .is_some_and(|len| len >= (RATE / 10) as u64),
        "复听窗口不符"
    );
    let (mut first, mut peak) = (None, 0.0_f64);
    let (mut delta, mut backing) = (0.0, 0.0);
    let mut bars = vec![];
    // Match the desktop session's 100 ms transport, not inspect's 1024-frame blocks.
    let mut left = [[0.0; 2]; RATE / 10];
    let mut right = left;
    while a.frame() < end {
        let start = a.frame();
        let count = a.render(&mut left, |_| {});
        let actual = b.render(&mut right, |beat| {
            if beat.beat == 0 {
                bars.push(json!([beat.frame, beat.score_bar, beat.state]));
            }
        });
        ensure!(count > 0 && count == actual, "复听帧数不符");
        for n in 0..count {
            let frame = start + n as u64;
            for side in 0..2 {
                let base = f64::from(left[n][side]);
                let difference = (f64::from(right[n][side]) - base).abs();
                ensure!(difference.is_finite(), "非有限信号");
                if frame < pair.start {
                    ensure!(difference == 0.0, "预定帧前混音不同：{frame}");
                    continue;
                }
                if difference >= 0.0001 {
                    first.get_or_insert(frame);
                }
                peak = peak.max(difference);
                if frame - pair.start < (RATE / 10) as u64 {
                    delta += difference * difference;
                    backing += base * base;
                }
            }
        }
    }
    let samples = (RATE / 5) as f64;
    Ok(json!({
        "frames":end, "bars":bars, "responseFrame":first, "deltaPeak":peak,
        "deltaRms":(delta/samples).sqrt(), "backingRms":(backing/samples).sqrt()
    }))
}

fn main() -> Result<()> {
    let result = match std::env::args().nth(1).as_deref() {
        Some("score") => {
            serde_json::to_value(Song::compile(&input(MAX_BYTES)?)?.inspect(|| false)?)?
        }
        Some("transition") => {
            let raw = input(MAX_TAKE_BYTES)?;
            ensure!(
                Session::replay(&raw)?.length().unwrap() <= (12 * RATE) as u64,
                "切换复听过长"
            );
            serde_json::to_value(Session::inspect_take(&raw, || false)?)?
        }
        Some("pair") => compare(serde_json::from_str(&input(4 * MAX_TAKE_BYTES + 256)?)?)?,
        _ => bail!("需要 score、transition 或 pair"),
    };
    println!("{result}");
    Ok(())
}
