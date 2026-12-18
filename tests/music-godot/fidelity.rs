//! Independent, non-Godot host of the same Session used in the desktop app.
//! Keep the pre-linkage Windows references independent of the current DLL.
use anyhow::{ensure, Context, Result};
use beaver_music::{Action, Session, State};
use serde_json::{json, Map, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

const RAIN: &str = "785840b413bf6d8e8d1618c8174cb4a136e477cfc8058e13432a48bb090f4738";
const HARBOR: &str = "d812a9363fb26bd9fa73a6f59091799b6d5ade95f8bdc64a09ecf6c9fb31a7cf";

fn cycles(path: &str, source: &str, passage: bool, strikes: bool) -> Result<(Value, Vec<String>)> {
    let mut player = Session::live(source)?;
    let mut samples = [[0.0; 2]; 1024];
    let mut audio = Sha256::new();
    let mut timeline = Sha256::new();
    let mut ticks = 0;
    let mut bars = Vec::new();
    let mut segment = Sha256::new();
    for i in 0..if passage { 2240 } else { 1720 } {
        if i % 64 == 0 {
            let event = if matches!(path, super::instruments::PATH | super::impact::PATH) {
                "step"
            } else {
                "pickup"
            };
            let input = if strikes {
                let (force, pan) = if i % 128 == 0 {
                    (0.25, -0.75)
                } else {
                    (1.0, 0.75)
                };
                Action::Strike(
                    beaver_music::Strike::new(event.into(), force, pan)
                        .context("invalid strike")?,
                )
            } else {
                Action::Trigger(event.into())
            };
            let frame = player.input(input);
            ensure!(frame == Some(i * 1024), "missed immediate {event}");
        }
        if passage {
            // First cycle: all exploration. Only the edited four bars of
            // cycle two are tense; return to exploration on the next loop.
            if i == 1500 || i == 2050 {
                let mode = if i == 1500 {
                    State::Tension
                } else {
                    State::Explore
                };
                player
                    .input(Action::State(mode))
                    .context("state rejected")?;
            }
        } else if i % 52 == 1 {
            let mode = if (i / 52) % 3 == 0 {
                State::Explore
            } else {
                State::Tension
            };
            player
                .input(Action::State(mode))
                .context("state rejected")?;
        }
        player.render(&mut samples, |beat| {
            for value in [
                beat.frame,
                u64::from(beat.bar),
                u64::from(beat.beat),
                u64::from(beat.state == State::Tension),
                u64::from(beat.score_bar),
            ] {
                timeline.update(value.to_le_bytes());
            }
            ticks += 1;
        });
        if passage {
            for (j, stereo) in samples.iter().enumerate() {
                let frame = i * 1024 + j as u64;
                let boundary = (bars.len() as u64 + 1) * 4 * 60 * 48000 / 84;
                if frame == boundary {
                    bars.push(format!("{:x}", segment.finalize_reset()));
                }
                for sample in stereo {
                    segment.update(sample.to_le_bytes());
                }
            }
        }
        for sample in samples.as_flattened() {
            ensure!(sample.is_finite() && sample.abs() < 1.0, "invalid sample");
            audio.update(sample.to_le_bytes());
        }
    }
    let live = format!("{:x}", audio.finalize());
    if passage {
        bars.push(format!("{:x}", segment.finalize()));
    }
    let baseline = match path {
        _ if passage => None,
        "music/rain.bmus" => Some(RAIN),
        "music/harbor.bmus" | "music/second.bmus" => Some(HARBOR),
        _ => None,
    };
    if let Some(expected) = baseline {
        ensure!(live == expected, "voices/1 drift for {path}: {live}");
    }
    let raw = player.snapshot()?;
    let take: Value = serde_json::from_str(&raw)?;
    let events = take["events"].as_array().context("missing events")?.len();
    let expected = if passage {
        (37, 2_293_760)
    } else {
        (61, 1_761_280)
    };
    ensure!(ticks == 67 && (events, player.frame()) == expected);
    let mut recorded = Session::replay(&raw)?;
    let mut digest = Sha256::new();
    let mut block = [[0.0; 2]; 733];
    while recorded.frame() < player.frame() {
        let n = recorded.render(&mut block, |_| {});
        ensure!(n > 0, "core replay stopped early");
        for value in block[..n].as_flattened() {
            digest.update(value.to_le_bytes());
        }
    }
    let replay = format!("{:x}", digest.finalize());
    ensure!(replay == live, "core replay drift for {path}: {replay}");
    Ok((
        json!({
            "frames": player.frame(), "beats": ticks, "events": events,
            "score": take["revision"], "take": format!("{:x}", Sha256::digest(raw)),
            "timeline": format!("{:x}", timeline.finalize()),
            "live": live, "replay": replay
        }),
        bars,
    ))
}

pub fn compare(
    root: &Path,
    path: &str,
    duet: bool,
    editor: &Value,
    game: &Value,
    output: &Path,
) -> Result<()> {
    let mut expected = Map::new();
    let passage = path == super::passage::START;
    let mut segments = Vec::new();
    for name in std::iter::once(path).chain(duet.then_some(super::delivery::OTHER)) {
        let score = fs::read_to_string(root.join(name))?;
        let strikes = name == super::impact::PATH;
        let (receipt, bars) = cycles(name, &score, passage, strikes)?;
        if strikes {
            // Same source and timestamps as .79. Fixed trigger must retain
            // the original take bytes and PCM, dynamic control must not.
            let (fixed, _) = cycles(name, &score, false, false)?;
            ensure!(
                fixed["take"] == "a9486d7dbee163d2398a34c721f88c9c5f977495feb000fb5a1a97e6a8ca1bdf"
                    && fixed["live"]
                        == "69353d85e6046bffb65d7f1de04fe85ba58c0801aa5f8040f844bfedfebeca4c"
                    && fixed["timeline"] == receipt["timeline"]
                    && fixed["live"] != receipt["live"]
                    && fixed["take"] != receipt["take"],
                "fixed impact drift or ineffective strikes: {fixed}"
            );
            fs::write(
                output.join("fixed-impact.json"),
                serde_json::to_vec_pretty(&fixed)?,
            )?;
        }
        segments.push(bars);
        expected.insert(format!("res://{name}"), receipt);
    }
    let expected = Value::Object(expected);
    for (name, host) in [("Godot", editor), ("Game.exe", game)] {
        let observed = &host["cycles"];
        ensure!(
            observed == &expected,
            "{name} cycle mismatch: expected {expected}, observed {observed}"
        );
    }
    if passage {
        let [a, b] = segments.as_slice() else {
            anyhow::bail!("missing version")
        };
        ensure!(a.len() == 17 && b.len() == 17);
        let changed: Vec<_> = (0..17).filter(|&i| a[i] != b[i]).collect();
        ensure!(
            changed == [12, 13, 14, 15],
            "unexpected changed bars {changed:?}"
        );
        let first = &expected["res://music/passage.bmus"];
        let second = &expected["res://music/second.bmus"];
        ensure!(first["timeline"] == second["timeline"] && first["live"] != second["live"]);
        fs::write(
            output.join("bar-comparison.json"),
            serde_json::to_vec_pretty(
                &json!({"changedZeroBased":changed,"before":a,"after":b,"lastIsPartial":true}),
            )?,
        )?;
    }
    Ok(())
}
