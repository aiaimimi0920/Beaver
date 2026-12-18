//! Development measurement only. The counting allocator is not linked into any host.
use anyhow::{ensure, Result};
use beaver_music::{Action, Session, State, MAX_CUES, PICKUP_FRAMES, RATE};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    alloc::{GlobalAlloc, Layout, System},
    sync::atomic::{AtomicUsize, Ordering::Relaxed},
    time::Instant,
};

struct Counted;
static ALLOCS: AtomicUsize = AtomicUsize::new(0);
static FREES: AtomicUsize = AtomicUsize::new(0);

// SAFETY: all layouts and pointers are forwarded unchanged to System.
// The counters have no locks, logging, allocation, or panicking code.
unsafe impl GlobalAlloc for Counted {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        ALLOCS.fetch_add(1, Relaxed);
        unsafe { System.alloc(layout) }
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        FREES.fetch_add(1, Relaxed);
        unsafe { System.dealloc(ptr, layout) }
    }
}

#[global_allocator]
static ALLOCATOR: Counted = Counted;

#[path = "../../../tests/music-godot/stress.rs"]
mod stress;

fn run(source: &str, block: usize, distinct: bool, timbres: bool, strikes: bool) -> Result<Value> {
    let mut session = Session::live(source)?;
    let mut out = vec![[0.0; 2]; block];
    let mut costs = Vec::with_capacity(RATE * 10 / block);
    let mut beats = 0;
    let mut peak = 0.0_f32;
    let mut next = 0;
    let mut allocation = 0;
    let mut free = 0;
    let mut rounds = 0;
    let mut hash = Sha256::new();
    let budget = block as f64 * 1e6 / RATE as f64;
    session.input(Action::State(State::Tension)).unwrap();
    while session.frame() < RATE as u64 * 8 {
        if session.frame() >= next {
            for i in 0..MAX_CUES {
                let name = if distinct && i > 0 {
                    format!("tone{i}")
                } else {
                    "step".to_string()
                };
                let event = if strikes {
                    let pan = (i as f64 - 3.5) / 3.5;
                    let force = (i + 1) as f64 / MAX_CUES as f64;
                    Action::Strike(beaver_music::Strike::new(name, force, pan).unwrap())
                } else {
                    Action::Trigger(name)
                };
                ensure!(session.input(event).is_some(), "cue pool failed");
            }
            ensure!(
                session.input(Action::Trigger("step".into())).is_none(),
                "overcommit"
            );
            next = session.frame() + PICKUP_FRAMES as u64;
            rounds += 1;
        }
        let a = ALLOCS.load(Relaxed);
        let f = FREES.load(Relaxed);
        let start = Instant::now();
        session.render(&mut out, |_| beats += 1);
        let elapsed = start.elapsed();
        allocation += ALLOCS.load(Relaxed) - a;
        free += FREES.load(Relaxed) - f;
        costs.push(elapsed.as_secs_f64() * 1e6);
        for &sample in out.iter().flatten() {
            ensure!(sample.is_finite() && sample.abs() < 1.0, "invalid sample");
            peak = peak.max(sample.abs());
            hash.update(sample.to_le_bytes());
        }
    }
    costs.sort_unstable_by(f64::total_cmp);
    if strikes {
        // The replay actually dispatches controls inside render(). Check
        // allocation counters there too, and hash without storing any PCM.
        let mut replay = Session::replay(&session.snapshot()?)?;
        let mut digest = Sha256::new();
        while replay.frame() < session.frame() {
            let a = ALLOCS.load(Relaxed);
            let f = FREES.load(Relaxed);
            let n = replay.render(&mut out, |_| {});
            allocation += ALLOCS.load(Relaxed) - a;
            free += FREES.load(Relaxed) - f;
            ensure!(n > 0, "replay ended early");
            for sample in out[..n].as_flattened() {
                digest.update(sample.to_le_bytes());
            }
        }
        ensure!(
            digest.finalize() == hash.clone().finalize(),
            "strike replay drift"
        );
    }
    ensure!(
        allocation == 0 && free == 0,
        "heap activity in render: {allocation}/{free}"
    );
    ensure!(beats > 1 && peak > 0.01 && rounds >= 13, "missing output");
    let misses = costs.iter().filter(|cost| **cost > budget).count();
    Ok(json!({
        "distinct":distinct,"timbres":timbres,"block":block,"blocks":costs.len(),"budgetUs":budget,
        "stereoSha256":format!("{:x}",hash.finalize()),
        "medianUs":costs[costs.len()/2],"p99Us":costs[costs.len()*99/100],
        "maxUs":costs.last(),"overBudget":misses,"allocations":allocation,"frees":free,
        "beats":beats,"peak":peak,"bursts":rounds,"frames":session.frame()
    }))
}

fn main() -> Result<()> {
    ensure!(!cfg!(debug_assertions), "use --release for timing");
    let variant = std::env::args().nth(1);
    let strikes = variant.as_deref() == Some("strike");
    let impacts = strikes || variant.as_deref() == Some("impact");
    let mixer = impacts || variant.as_deref() == Some("mixer");
    let mut results = Vec::new();
    for (distinct, timbres) in [(false, false), (true, false), (true, true)] {
        if impacts && !timbres {
            continue;
        }
        let mut score = stress::score(timbres)?;
        if impacts {
            stress::use_impacts(&mut score);
        }
        if mixer {
            score["performance"]["mixer"] =
                json!({"music":80,"ambience":65,"effects":90,"duck":50,"recover":300});
        }
        let source = score.to_string();
        for block in [128, 512, 2048] {
            results.push(run(&source, block, distinct, timbres, strikes)?)
        }
    }
    println!(
        "{}",
        serde_json::to_string_pretty(&json!({
            "scope":"core-only, in-memory", "mixer":mixer, "impacts":impacts, "strikes": strikes, "rate": RATE, "extraTracks":6, "cues":MAX_CUES, "runs":results
        }))?
    );
    Ok(())
}
