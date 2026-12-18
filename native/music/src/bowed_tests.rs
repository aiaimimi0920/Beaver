use super::{Model, Patch, RATE, TAU};
use crate::{Action, Session, Song};
use serde_json::{json, Value};

const RAIN: &str = include_str!("../../../resources/music/rain.bmus");

fn dry() -> Patch {
    Patch {
        model: Model::Bowed,
        vibrato: 0,
        attack: 0.065,
        release: 0.11,
        decay: 4.0,
        position: 0.09,
        material: 0.0,
        brightness: 0.9,
        gain: 1.0,
        pan: 0.0,
        delay: 0.0,
        reflection: 0.0,
        damping: 0.0,
    }
}

fn render(p: Patch, hz: f32, seconds: usize) -> Vec<f32> {
    let response = p.tune(hz * TAU);
    let end = RATE * seconds;
    (0..end)
        .map(|i| {
            let mut frame = [0.0; 2];
            response.mix(
                &mut frame,
                [1.0, 0.0],
                i as f32 / RATE as f32,
                (end - 1 - i) as f32 / RATE as f32,
            );
            frame[0]
        })
        .collect()
}

// Measure an actual output bin, never the coefficient used to generate it.
fn amplitude(samples: &[f32], hz: f64) -> f64 {
    let mut x = 0.0;
    let mut y = 0.0;
    for (i, &v) in samples.iter().enumerate() {
        let (sin, cos) = (std::f64::consts::TAU * hz * i as f64 / RATE as f64).sin_cos();
        x += f64::from(v) * sin;
        y += f64::from(v) * cos;
    }
    x.hypot(y) * 2.0 / samples.len() as f64
}

#[test]
fn bow_sustains_after_the_initial_pressure_settles_and_vibrato_enters_late() {
    let plain = render(dry(), 440.0, 4);
    let singing = render(
        Patch {
            vibrato: 18,
            ..dry()
        },
        440.0,
        4,
    );
    let early = RATE / 10;
    assert_eq!(singing[..early], plain[..early]);
    assert_eq!(singing.first(), Some(&0.0));
    assert_eq!(singing.last(), Some(&0.0));
    assert!(singing.iter().all(|v| v.is_finite() && v.abs() < 3.0));
    let steady = &plain[2 * RATE..3 * RATE];
    let centre = amplitude(steady, 440.0);
    let side = amplitude(&singing[2 * RATE..3 * RATE], 445.0);
    let next = amplitude(&singing[RATE..2 * RATE], 445.0);
    eprintln!(
        "A4 settled: centre={centre:.6}, vibrato upper sideband={side:.6}, preceding={next:.6}"
    );
    assert!(centre > 0.45);
    assert!(amplitude(steady, 445.0) < centre * 0.01);
    assert!(side > centre * 0.2 && (side - next).abs() < 0.02);
}

#[test]
fn bow_contact_body_and_high_frequency_cutoff_are_audible_in_the_spectrum() {
    let bin = |patch, hz, frequency| {
        let samples = render(patch, hz, 2);
        amplitude(&samples[RATE..RATE + RATE / 2], frequency)
    };
    let near = bin(dry(), 440.0, 1760.0);
    let far = bin(
        Patch {
            position: 0.9,
            ..dry()
        },
        440.0,
        1760.0,
    );
    let low = bin(dry(), 340.0, 340.0);
    let raised = bin(
        Patch {
            material: 1.0,
            ..dry()
        },
        340.0,
        340.0,
    );
    let folded = bin(dry(), 3000.0, 21000.0);
    eprintln!("fourth harmonic bridge={near:.6}, board={far:.6}; 340Hz soft={low:.6}, stiff={raised:.6}; 21kHz={folded:.6}");
    assert!(near > 0.03 && near > 5.0 * far);
    assert!(low > 1.2 * raised);
    assert!(folded < 0.001);
}

#[test]
fn vibrato_is_optional_but_only_on_bowed_strings() {
    let mut score: Value = serde_json::from_str(RAIN).unwrap();
    score["studio"]["instruments"][0]["vibrato"] = json!(0);
    assert!(Song::compile(&score.to_string()).is_err());
    score["studio"]["instruments"][0]["model"] = json!("bowed");
    for bad in [Value::Null, json!(-1), json!(41), json!(1.5), json!("8")] {
        score["studio"]["instruments"][0]["vibrato"] = bad;
        assert!(Song::compile(&score.to_string()).is_err());
    }
    for value in [0, 18, 40] {
        score["studio"]["instruments"][0]["vibrato"] = json!(value);
        Song::compile(&score.to_string()).unwrap();
    }
}

#[test]
fn changing_models_rebinds_only_the_candidate_and_replays_both_directions() -> anyhow::Result<()> {
    let bow = RAIN.replace("\"string\"", "\"bowed\"");
    let explicit = bow.replace("\"bowed\"", "\"bowed\", \"vibrato\": 18");
    let play = |source| -> anyhow::Result<_> {
        let mut live = Session::live(source)?;
        assert_eq!(live.input(Action::Trigger("step".into())), Some(0));
        let mut out = vec![[0.0; 2]; 58_301];
        live.render(&mut out, |_| {});
        Ok((live.snapshot()?, out))
    };
    let (old, original) = play(RAIN)?;
    let (new, expected) = play(&bow)?;
    assert_ne!(original, expected);
    assert_eq!(expected, play(&explicit)?.1);
    let candidate = Session::rescore(&old, &bow)?;
    let reverted = Session::rescore(&candidate, RAIN)?;
    for (raw, version, audio) in [
        (&old, 1, &original),
        (&new, 2, &expected),
        (&candidate, 2, &expected),
        (&reverted, 1, &original),
    ] {
        let mut take: Value = serde_json::from_str(raw)?;
        assert_eq!(take["models"], format!("beaver.voices/{version}"));
        assert_eq!(take["events"], json!([[0,{"trigger":"step"}]]));
        take["models"] = json!(format!("beaver.voices/{}", 3 - version));
        assert!(Session::replay(&take.to_string()).is_err());
        let mut replay = Session::replay(raw)?;
        let mut output = vec![[0.0; 2]; audio.len()];
        for batch in output.chunks_mut(733) {
            replay.render(batch, |_| {});
        }
        assert_eq!(&output, audio);
    }
    Session::inspect_take(&candidate, || false)?;
    Ok(())
}
