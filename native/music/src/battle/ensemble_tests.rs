use super::{Battle, Orchestration::*, Section, Signal, RATE, TAIL};
use crate::meter::Loudness;

#[derive(Default)]
struct Window {
    loudness: Loudness,
    mid: f64,
    side: f64,
    peak: f32,
}

impl Window {
    fn push(&mut self, [l, r]: [f32; 2]) {
        assert!(l.is_finite() && r.is_finite());
        self.peak = self.peak.max(l.abs()).max(r.abs());
        self.loudness.push(l as f64, r as f64);
        self.mid += f64::from(l + r).powi(2);
        self.side += f64::from(l - r).powi(2);
    }

    fn lufs(&self) -> f64 {
        self.loudness.integrated().unwrap()
    }

    fn width(&self) -> f64 {
        10. * (self.side / self.mid).log10()
    }
}

#[test]
fn the_same_exposition_opens_into_a_wider_theme_without_a_master_gain_jump() {
    let mut players = [
        Battle::new(false),
        Battle::with_orchestration(false, Ensemble),
    ];
    let mut all = [Window::default(), Window::default()];
    let mut recap = [Window::default(), Window::default()];
    let mut before = [Window::default(), Window::default()];
    let mut prefix = [Window::default(), Window::default()];
    let mut mono = [0.; 3];
    let mut blocks = [[[0.; 2]; 1200]; 2];
    let mut rejoined = false;
    for i in 0..35 * 40 {
        for (k, p) in players.iter_mut().enumerate() {
            if i == 32 * 40 {
                p.signal(Signal::Resolve);
            }
            p.render(&mut blocks[k]);
            assert!(!p.exhausted());
            for frame in blocks[k] {
                all[k].push(frame);
                if i < 32 * 40 {
                    prefix[k].push(frame);
                }
                match p.section() {
                    Section::Space => before[k].push(frame),
                    Section::Return => recap[k].push(frame),
                    _ => {}
                }
            }
        }
        let section = players[0].section();
        assert_eq!(section, players[1].section());
        if matches!(section, Section::Call | Section::Theme) {
            assert!(blocks[0] == blocks[1]);
        }
        if section == Section::Return {
            for (a, b) in blocks[0].iter().zip(&blocks[1]) {
                let x = f64::from(a[0] + a[1]);
                let y = f64::from(b[0] + b[1]);
                mono[0] += x * x;
                mono[1] += x * y;
                mono[2] += y * y;
            }
        }
        rejoined |= mono[0] > 0. && section == Section::Answer;
    }
    for k in 0..2 {
        println!(
            "{} 32s={:.3} 35s={:.3} LUFS peak={:.4} space={:.3} return={:.3} M/S side dB={:.3}",
            [Original, Ensemble][k].revision(),
            prefix[k].lufs(),
            all[k].lufs(),
            all[k].peak,
            before[k].lufs(),
            recap[k].lufs(),
            recap[k].width()
        );
        assert!(all[k].peak < 0.86);
    }
    assert!(rejoined && mono[1].powi(2) < 0.95 * mono[0] * mono[2]);
    assert!((prefix[1].lufs() - prefix[0].lufs()).abs() < 0.75);
    assert!((all[1].lufs() - all[0].lufs()).abs() < 0.75);
    assert!(recap[1].width() > recap[0].width() + 0.5);
    assert!(recap[1].lufs() - before[1].lufs() > recap[0].lufs() - before[0].lufs() + 1.);
}

#[test]
fn early_resolution_during_the_ensemble_is_bounded_and_frame_deterministic() {
    let mut a = Battle::with_orchestration(true, Ensemble);
    let mut b = Battle::with_orchestration(true, Ensemble);
    let mut x = [[0.; 2]; 1200];
    let mut y = x;
    let mut reached = false;
    for i in 0..(27 * RATE + TAIL) / x.len() + 3 {
        for p in [&mut a, &mut b] {
            if i == 27 * 40 {
                reached = p.section() == Section::Return;
                p.signal(Signal::Resolve);
            } else if i % 3 == 0 {
                p.signal(Signal::Press);
            }
        }
        a.render(&mut x);
        for part in y.chunks_mut(511) {
            b.render(part);
        }
        assert!(x == y && !a.exhausted() && !b.exhausted());
    }
    assert!(reached && x.iter().flatten().all(|v| *v == 0.));
}

#[test]
#[ignore = "three-minute same-input mix comparison in memory"]
fn siege_study() {
    for version in [Original, Ensemble] {
        let mut p = Battle::with_orchestration(true, version);
        let mut all = Window::default();
        let mut buf = [[0.; 2]; 1200];
        let mut costs = Vec::new();
        for i in 0..180 * 40 {
            if i % 40 == 0 {
                match i / 40 {
                    5 | 63 => p.signal(Signal::Advance),
                    17 | 79 | 150 => p.signal(Signal::Press),
                    48 | 134 => p.signal(Signal::Ease),
                    177 => p.signal(Signal::Resolve),
                    _ => {}
                }
            }
            let start = std::time::Instant::now();
            p.render(&mut buf);
            costs.push(start.elapsed().as_micros());
            for frame in buf {
                all.push(frame);
            }
        }
        costs.sort_unstable();
        println!(
            "{} siege LUFS={:.3} peak={:.4} p99_us={} max_us={} blocks_over_25ms={}",
            version.revision(),
            all.lufs(),
            all.peak,
            costs[costs.len() * 99 / 100],
            costs.last().unwrap(),
            costs.iter().filter(|&&c| c > 25000).count()
        );
        assert!(all.peak < 0.86 && !p.exhausted());
        assert_eq!(buf.last(), Some(&[0., 0.]));
    }
}
