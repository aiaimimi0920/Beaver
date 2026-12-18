use super::*;
use crate::meter::Loudness;
use std::time::Instant;

// Compare the previous and current build on the same host, not across libm
// implementations. Only the digest of the transient device samples survives.
#[test]
#[ignore = "same-toolchain north-wind/1 comparison"]
fn original_fingerprint() {
    use sha2::{Digest, Sha256};
    let mut digest = Sha256::new();
    for cues in [false, true] {
        let mut world = Battle::new(cues);
        let mut buf = [[0.; 2]; 1200];
        for i in 0..35 * 40 {
            match i {
                81 if cues => world.signal(Signal::Press),
                707 if cues => world.signal(Signal::Ease),
                1280 => world.signal(Signal::Resolve),
                _ => {}
            }
            world.render(&mut buf);
            for v in buf.iter().flatten() {
                digest.update(((v * 32767.).round() as i16).to_le_bytes());
            }
        }
    }
    println!("{REVISION} WinMM-format SHA256={:x}", digest.finalize());
}

fn run(world: &mut Battle, n: usize, chunk: usize) -> Vec<[f32; 2]> {
    let mut frames = vec![[0.; 2]; n];
    for slice in frames.chunks_mut(chunk) {
        world.render(slice);
    }
    assert!(!world.exhausted());
    frames
}

#[test]
fn commands_are_deterministic_between_subdivisions_and_resolve_to_silence() {
    let mut a = Battle::new(true);
    let mut b = Battle::new(true);
    for (n, next) in [
        (RATE + 83, Signal::Press),
        (RATE * 2 + 9, Signal::Ease),
        (RATE + 127, Signal::Resolve),
    ] {
        assert!(run(&mut a, n, n) == run(&mut b, n, 511));
        a.signal(next);
        b.signal(next);
    }
    let tail = run(&mut a, TAIL + STEP, 1200);
    assert!(tail == run(&mut b, TAIL + STEP, 1));
    assert!(tail[..RATE].iter().flatten().any(|v| v.abs() > 0.03));
    assert!(tail[TAIL..].iter().flatten().all(|v| *v == 0.));
    assert!(tail[TAIL - 480..TAIL]
        .iter()
        .flatten()
        .all(|v| v.abs() < 0.001));
}

#[test]
fn pressure_changes_the_ensemble_without_restarting_or_just_scaling_it() {
    let mut a = Battle::new(false);
    let mut b = Battle::new(false);
    let before = STEP * 51 + 431;
    assert!(run(&mut a, before, 1200) == run(&mut b, before, 1200));
    a.signal(Signal::Press);
    b.signal(Signal::Ease);
    assert!(run(&mut a, STEP - 431, 311) == run(&mut b, STEP - 431, 300));
    let hard = run(&mut a, STEP * PHRASE * 3, 1200);
    let soft = run(&mut b, STEP * PHRASE * 3, 1200);
    assert_eq!(a.section(), Section::Rush);
    assert_eq!(b.section(), Section::Space);
    let mut sums = [0.; 3];
    for (&x, &y) in hard.iter().flatten().zip(soft.iter().flatten()) {
        sums[0] += f64::from(x * x);
        sums[1] += f64::from(x * y);
        sums[2] += f64::from(y * y);
    }
    assert!(sums[1].powi(2) < 0.9 * sums[0] * sums[2]);
}

#[test]
fn the_opening_leap_returns_but_the_response_and_orchestration_change() {
    let mut w = Battle::new(false);
    let contour = |w: &Battle| {
        (0..32)
            .filter_map(|t| w.phrase(t, false).map(|v| v.0))
            .collect::<Vec<_>>()
    };
    w.next_section();
    assert_eq!(w.section(), Section::Theme);
    let first = contour(&w);
    let response = w.phrase(0, true);
    w.energy = 0.8;
    for _ in 0..6 {
        w.next_section();
        if w.section() == Section::Return {
            break;
        }
    }
    assert_eq!(w.section(), Section::Return);
    assert_eq!(first[..4], contour(&w)[..4]);
    assert_ne!(response, w.phrase(0, true));
}

#[test]
#[ignore = "90 s in-memory release pass, no audio written"]
fn autonomous_study() {
    let mut w = Battle::new(false);
    let mut buf = [[0.; 2]; 1200];
    let mut loud = Loudness::default();
    let mut peak = 0.0_f32;
    let mut last = None;
    let mut count = 0;
    let mut costs = Vec::new();
    for i in 0..3600 {
        let start = Instant::now();
        w.render(&mut buf);
        costs.push(start.elapsed().as_micros());
        if last != Some(w.section()) {
            print!("{:.2}:{:?} ", i as f64 / 40., w.section());
            last = Some(w.section());
            count += 1;
        }
        let mut block_peak = 0.0_f32;
        for [l, r] in buf {
            assert!(l.is_finite() && r.is_finite());
            block_peak = block_peak.max(l.abs()).max(r.abs());
            loud.push(l.into(), r.into());
        }
        assert!(block_peak > 0.00001);
        peak = peak.max(block_peak);
    }
    costs.sort_unstable();
    println!(
        "\n90 s LUFS={:.2?} peak={peak:.4} p99_us={} max_us={} blocks_over_25ms={}",
        loud.integrated(),
        costs[3564],
        costs[3599],
        costs.iter().filter(|&&c| c > 25000).count()
    );
    assert!(count >= 15 && peak < 0.92 && !w.exhausted());
    assert!((-30.0..-13.0).contains(&loud.integrated().unwrap()));
}
