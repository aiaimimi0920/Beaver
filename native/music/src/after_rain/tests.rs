use super::*;
use crate::meter::Loudness;
use std::time::Instant;

fn play(coupled: bool, touch: Option<Touch>, chunk: usize) -> (AfterRain, Vec<[f32; 2]>) {
    let mut world = AfterRain::new(coupled);
    let mut frames = vec![[0.0; 2]; RATE * 7];
    let (a, b) = frames.split_at_mut(CONTACT);
    for block in a.chunks_mut(chunk) {
        world.render(block);
    }
    if let Some(t) = touch {
        world.touch(t);
    }
    for block in b.chunks_mut(chunk) {
        world.render(block);
    }
    (world, frames)
}

const CONTACT: usize = RATE + 137;

#[test]
fn same_inputs_reconstruct_across_unaligned_buffers() {
    for coupled in [true, false] {
        let (_, whole) = play(coupled, Some(Touch::Light), RATE * 7);
        let (_, split) = play(coupled, Some(Touch::Light), 511);
        assert!(whole.iter().flatten().any(|v| v.abs() > 0.01));
        assert!(whole == split);
    }
}

fn separation(a: &[[f32; 2]], b: &[[f32; 2]]) -> f64 {
    // Reject a mere overall gain difference by removing the projection on a.
    let (xx, xy, yy) =
        a.iter()
            .flatten()
            .zip(b.iter().flatten())
            .fold((0., 0., 0.), |(xx, xy, yy), (&x, &y)| {
                let (x, y) = (f64::from(x), f64::from(y));
                (xx + x * x, xy + x * y, yy + y * y)
            });
    1.0 - xy * xy / (xx * yy)
}

#[test]
fn touch_and_transfer_change_the_response_beyond_attack_and_gain() {
    let (untouched, base) = play(true, None, 2400);
    let (soft, light) = play(true, Some(Touch::Light), 2400);
    let (hard, firm) = play(true, Some(Touch::Firm), 2400);
    let (_, isolated) = play(false, Some(Touch::Firm), 2400);
    assert!(base[..CONTACT] == light[..CONTACT] && light[..CONTACT] == firm[..CONTACT]);
    for (a, b) in [(&base, &light), (&light, &firm), (&firm, &isolated)] {
        let early = separation(
            &a[CONTACT..CONTACT + RATE / 5],
            &b[CONTACT..CONTACT + RATE / 5],
        );
        let later = separation(&a[CONTACT + RATE * 2..], &b[CONTACT + RATE * 2..]);
        println!("residual ratio early={early:.5} later={later:.5}");
        assert!(early > 0.0001 && later > 0.001);
    }
    // Internal pressure integrates prior activity and changes subsequent
    // self-excitation; neither input just adds an isolated overlay.
    assert!((soft.pressure - untouched.pressure).abs() > 0.0001);
    assert!((hard.pressure - soft.pressure).abs() > 0.0001);
}

#[test]
fn saturated_contact_is_bounded_and_self_excitation_recovers() {
    let mut w = AfterRain::new(true);
    let mut buf = [[0.; 2]; STEP];
    for i in 0..2200 {
        if i < 400 {
            for _ in 0..8 {
                w.touch(Touch::Firm);
            }
        }
        w.render(&mut buf);
        assert!(buf.iter().flatten().all(|v| v.abs() < 0.95));
    }
    assert!(w.drops > 1);
    assert!(w
        .surface
        .iter()
        .all(|s| s.distance < 0.65 && s.charge <= 1.0));
}

#[test]
#[ignore = "release-only 2-minute stereo listening study, no audio written"]
fn listening_study() {
    let mut worlds = [AfterRain::new(false), AfterRain::new(true)];
    let mut block = vec![[0.; 2]; RATE / 20];
    let mut late = 0;
    let mut max_us = 0;
    for (phase, seconds) in [("autonomous", 60), ("dense", 10), ("release", 50)] {
        let mut peak = [0.0_f32; 2];
        let mut meters = [Loudness::default(), Loudness::default()];
        for i in 0..seconds * 20 {
            let mut us = 0;
            for (j, w) in worlds.iter_mut().enumerate() {
                if phase == "dense" {
                    w.touch(if i % 3 == 0 {
                        Touch::Firm
                    } else {
                        Touch::Light
                    });
                }
                let now = Instant::now();
                w.render(&mut block);
                us += now.elapsed().as_micros();
                for &[l, r] in &block {
                    assert!(l.is_finite() && r.is_finite());
                    peak[j] = peak[j].max(l.abs()).max(r.abs());
                    meters[j].push(l.into(), r.into());
                }
            }
            late += usize::from(us > 50_000);
            max_us = max_us.max(us);
        }
        let lufs = meters.map(|m| m.integrated().unwrap());
        println!(
            "{phase} uncoupled/coupled peak={peak:.4?} LUFS={lufs:.2?} drops={:?}",
            worlds.each_ref().map(|w| w.drops)
        );
        assert!(peak.iter().all(|v| *v < 0.95));
        assert!((lufs[0] - lufs[1]).abs() < 1.0);
    }
    println!("2400 pairs of 50ms: max={max_us} us, over budget={late}");
}
