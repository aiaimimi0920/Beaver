//! Check the actual generator and device, separately from core timing.
use anyhow::{ensure, Context, Result};
use serde_json::Value;

pub fn verify_stalls(proof: &Value, device: bool) -> Result<()> {
    let runs = proof["sceneStalls"].as_array().context("missing stalls")?;
    let phases = [("live", "output"), ("replay", "replayOutput")];
    let expected = &phases[usize::from(device)..];
    ensure!(runs.len() == expected.len(), "wrong stall count");
    for (gap, &(stage, key)) in runs.iter().zip(expected) {
        let out = &proof[key];
        let advanced = gap["advanced"].as_u64().context("frames during stall")?;
        ensure!(
            gap["stage"] == stage
                && gap["elapsedUs"].as_u64().is_some_and(|us| us >= 1200000)
                && gap["lead"] == if device { 2304 } else { 6144 }
                && out["lead"] == gap["lead"]
                && gap["skipsBefore"] == 0
                && gap["skipsAfter"] == 0
                && gap["reserve"] == advanced
                && advanced >= 48000
                && out["reserveFrames"].as_u64().is_some_and(|n| n >= advanced)
                && gap["consumed"].as_u64().is_some_and(|n| n >= 54000)
                && gap["maxPendingBeats"]
                    .as_u64()
                    .is_some_and(|n| (2..=32).contains(&n)),
            "incomplete {stage} scene stall: {gap}"
        );
    }
    Ok(())
}

pub fn verify(proof: &Value) -> Result<()> {
    let sound = &proof["device"];
    ensure!(
        proof["output"]["driver"] == "WASAPI"
            && proof["replayOutput"]["driver"] == "WASAPI"
            && proof["output"]["lead"] == 2304
            && proof["replayOutput"]["lead"] == 2304
            && sound["mixRate"].as_f64().is_some_and(|hz| hz > 0.0)
            && sound["sceneTicks"]
                .as_u64()
                .is_some_and(|ticks| ticks > 100)
            && proof["busPeakDb"].as_f64().is_some_and(|db| db > -80.0)
            && sound["rightPeakDb"].as_f64().is_some_and(|db| db > -80.0)
            && proof["output"]["mix"]["maxDuck"]
                .as_f64()
                .is_some_and(|d| d > 0.0)
            && proof["releasedPairs"] == 2,
        "missing WASAPI stereo, release receipt or dummy fallback: {proof}"
    );
    if proof["score"] == "res://music/strike-device.bmus" {
        let strikes = proof["strikes"]
            .as_array()
            .context("missing recorded strikes")?;
        let bursts = proof["bursts"]
            .as_array()
            .context("missing strike bursts")?;
        ensure!(
            proof["engine"] == "beaver.clock/4"
                && proof["models"] == "beaver.voices/4"
                && proof["replayOutput"]["rejected"] == 1
                && strikes.len() == 8 * bursts.len(),
            "missing strike proof: {proof}"
        );
        let mut simultaneous = 0;
        for (burst, at) in strikes.chunks_exact(8).zip(bursts) {
            // Godot parses all take numbers as doubles. The observed frame
            // from strike() itself is an integer; these short runs are exact.
            let frame = at.as_u64().context("missing burst frame")? as f64;
            ensure!(
                burst[0][0].as_f64() == Some(frame),
                "incorrect first attack"
            );
            if burst.iter().all(|entry| entry[0].as_f64() == Some(frame)) {
                simultaneous += 1;
            }
            for (i, entry) in burst.iter().enumerate() {
                let hit = &entry[1]["strike"];
                let event = if i == 0 {
                    "step".into()
                } else {
                    format!("tone{i}")
                };
                ensure!(
                    hit["event"] == event
                        && hit["force"].as_f64() == Some((i + 1) as f64 / 8.0)
                        && hit["pan"].as_f64().map(|x| x as f32)
                            == Some(((i as f64 - 3.5) / 3.5) as f32),
                    "wrong strike controls: {entry}"
                );
            }
        }
        ensure!(
            simultaneous >= 6,
            "not enough simultaneous bursts: {simultaneous}"
        );
    }
    Ok(())
}
