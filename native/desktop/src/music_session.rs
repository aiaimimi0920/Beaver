//! Short-lived, bounded rehearsal streams, never exposed to the business call log.
use crate::music_preview::{encode, preview};
use anyhow::{ensure, Context, Result};
use beaver_music::{Action, Session, RATE};
use serde::Deserialize;
use std::{
    collections::BTreeMap,
    sync::Mutex,
    time::{Duration, Instant},
};

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub(crate) enum Request {
    Open {
        source: String,
        replay: bool,
    },
    Pump {
        id: u32,
        frame: u32,
        actions: Vec<Action>,
    },
    Close {
        id: u32,
        save: bool,
    },
}

#[tauri::command]
pub(crate) async fn beaver_music_session(request: Request) -> Result<tauri::ipc::Response, String> {
    static STREAMS: Mutex<Streams> = Mutex::new(Streams {
        next: 0,
        players: BTreeMap::new(),
    });
    preview(move || {
        let mut streams = STREAMS
            .lock()
            .map_err(|_| anyhow::anyhow!("演奏会话不可用"))?;
        streams.dispatch(request)
    })
    .await
}

struct Streams {
    next: u32,
    players: BTreeMap<u32, (Instant, Session)>,
}

const CHUNK: usize = RATE / 10;

impl Streams {
    fn dispatch(&mut self, request: Request) -> Result<Vec<u8>> {
        self.players
            .retain(|_, (used, _)| used.elapsed() < Duration::from_secs(30));
        match request {
            Request::Open { source, replay } => {
                ensure!(self.players.len() < 4, "实演会话过多，请先停止其他演奏");
                let player = if replay {
                    Session::replay(&source)?
                } else {
                    Session::live(&source)?
                };
                self.next = self.next.checked_add(1).context("演奏会话编号已耗尽")?;
                self.players.insert(self.next, (Instant::now(), player));
                Ok(self.next.to_le_bytes().to_vec())
            }
            Request::Close { id, save } => {
                let Some((_, mut player)) = self.players.remove(&id) else {
                    ensure!(!save, "演奏会话已过期");
                    return Ok(vec![]);
                };
                if save {
                    Ok(player.snapshot()?.into_bytes())
                } else {
                    Ok(vec![])
                }
            }
            Request::Pump { id, frame, actions } => {
                let (used, player) = self.players.get_mut(&id).context("演奏会话已过期")?;
                ensure!(player.frame() == frame as u64, "演奏请求乱序");
                ensure!(actions.len() <= 32, "一块最多接收 32 个操作");
                let end = player.length().unwrap_or(600 * RATE as u64);
                ensure!(player.frame() < end, "演奏已经结束");
                let rejected = actions
                    .into_iter()
                    .map(|action| u32::from(player.input(action).is_none()))
                    .sum::<u32>();
                let mut out = vec![[0.0; 2]; CHUNK];
                // At most one downbeat fits in a 100 ms block. Report the actual
                // rendered score position, not the last requested transition.
                let mut header = [frame, end as u32, rejected, 0, 0, 0];
                let count = player.render(&mut out, |beat| {
                    if beat.beat == 0 {
                        header[3] = beat.bar + 1;
                        header[4] = beat.score_bar + 1;
                        header[5] = u32::from(beat.state == beaver_music::State::Tension);
                    }
                });
                out.truncate(count);
                *used = Instant::now();
                if let Some(position) = player.mix_position() {
                    // The music bridge is private to the bundled UI. Append
                    // four f32 values to the prefix only for mixer scores.
                    header[5] |= 2;
                    let mut prefix = [0; 40];
                    prefix[..24].copy_from_slice(header.map(u32::to_le_bytes).as_flattened());
                    prefix[24..].copy_from_slice(position.map(f32::to_le_bytes).as_flattened());
                    return Ok(encode(out, &prefix));
                }
                Ok(encode(out, header.map(u32::to_le_bytes).as_flattened()))
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const SOURCE: &str = include_str!("../../../resources/music/rain.bmus");

    #[test]
    fn bowed_take_from_the_editor_replays_the_same_blocks_after_vibrato_starts() -> Result<()> {
        let mut streams = Streams {
            next: 0,
            players: BTreeMap::new(),
        };
        let mut play = |id, source, replay| -> Result<_> {
            streams.dispatch(Request::Open { source, replay })?;
            let mut blocks = vec![];
            for frame in 0..4 {
                let block = streams.dispatch(Request::Pump {
                    id,
                    frame: frame * CHUNK as u32,
                    actions: vec![],
                })?;
                blocks.push(block[24..].to_vec());
            }
            let raw = streams.dispatch(Request::Close { id, save: !replay })?;
            Ok((blocks, String::from_utf8(raw)?))
        };
        let (old, original) = play(1, SOURCE.into(), false)?;
        let bowed = SOURCE.replace("\"string\"", "\"bowed\"");
        let (live, saved) = play(2, bowed.clone(), false)?;
        assert_ne!(old[3], live[3]);
        assert!(saved.contains("beaver.voices/2"));
        assert_eq!(play(3, saved, true)?.0, live);
        assert_eq!(play(4, Session::rescore(&original, &bowed)?, true)?.0, live);
        Ok(())
    }

    #[test]
    fn mixer_bridge_returns_applied_gains_and_reconstructs_them_during_replay() -> Result<()> {
        let mut streams = Streams {
            next: 0,
            players: BTreeMap::new(),
        };
        let mut score: serde_json::Value = serde_json::from_str(SOURCE)?;
        score["performance"]["mixer"] =
            serde_json::json!({"music":70,"ambience":80,"effects":50,"duck":50,"recover":200});
        score["performance"]["bindings"] = serde_json::json!([
            {"signal":"inside","range":[100,0],"target":"ambience","cue":"step"}
        ]);
        streams.dispatch(Request::Open {
            source: score.to_string(),
            replay: false,
        })?;
        let live = streams.dispatch(serde_json::from_value(serde_json::json!({
            "op":"pump","id":1,"frame":0,"actions":[
                {"mix":{"bus":"music","value":0.5}},
                {"mix":{"bus":"ambience","value":0.9}},
                {"binding":{"signal":"inside","value":0.75}}
            ]
        }))?)?;
        assert_eq!(live.len(), 40 + CHUNK * 4);
        assert_eq!(&live[20..24], &2_u32.to_le_bytes());
        assert_eq!(
            &live[24..40],
            [0.5_f32, 0.25, 0.5, 0.25]
                .map(f32::to_le_bytes)
                .as_flattened()
        );
        let raw = streams.dispatch(Request::Close { id: 1, save: true })?;
        streams.dispatch(Request::Open {
            source: String::from_utf8(raw)?,
            replay: true,
        })?;
        let replay = streams.dispatch(Request::Pump {
            id: 2,
            frame: 0,
            actions: vec![],
        })?;
        assert_eq!(live[8..], replay[8..]);
        Ok(())
    }

    #[test]
    fn live_strikes_from_the_editor_reopen_without_retriggering() -> Result<()> {
        use serde_json::json;
        let mut streams = Streams {
            next: 0,
            players: BTreeMap::new(),
        };
        let source = beaver_core::edit_music_source(
            SOURCE,
            json!([{"replaceCue":{
                "event":"step","grid":"now","impact":"wood","hz":420,"level":64,
                "hardness":60,"position":23,"pan":0,"decay":115
            }}]),
        )?;
        let left = json!({"strike":{"event":"step","force":0.25,"pan":-0.75}});
        let right = json!({"strike":{"event":"step","force":1.0,"pan":0.9}});
        let pump = |id| {
            serde_json::from_value::<Request>(json!({
                "op":"pump","id":id,"frame":0,"actions":[left,
                    {"strike":{"event":"combo","force":0.6,"pan":0}},right]
            }))
        };
        streams.dispatch(Request::Open {
            source,
            replay: false,
        })?;
        let live = streams.dispatch(pump(1)?)?;
        assert_eq!(live[8..12], 1_u32.to_le_bytes());
        let bytes = streams.dispatch(Request::Close { id: 1, save: true })?;
        let take: serde_json::Value = serde_json::from_slice(&bytes)?;
        assert_eq!(take["events"], json!([[0, left], [0, right]]));
        assert_eq!(take["engine"], "beaver.clock/4");
        streams.dispatch(Request::Open {
            source: String::from_utf8(bytes)?,
            replay: true,
        })?;
        let replay = streams.dispatch(pump(2)?)?;
        assert_eq!(replay[8..12], 3_u32.to_le_bytes());
        assert_eq!(live[12..], replay[12..]);
        Ok(())
    }

    #[test]
    fn new_binding_and_direct_cue_sound_identical_in_live_and_replay() -> Result<()> {
        use serde_json::json;
        let mut streams = Streams {
            next: 0,
            players: BTreeMap::new(),
        };
        let source = beaver_core::edit_music_source(
            SOURCE,
            json!([
                {"addCue":{"event":"spark","voice":"jade","degrees":[0,2,1],
                    "grid":"now","gap":35,"register":1,"level":68}},
                {"addBinding":{"signal":"reward","cue":"spark"}}
            ]),
        )?;
        let mut play = |id: u32, source: String, replay: bool, actions| -> Result<_> {
            streams.dispatch(Request::Open { source, replay })?;
            let block = streams.dispatch(serde_json::from_value(json!({
                "op":"pump","id":id,"frame":0,"actions":actions
            }))?)?;
            assert_eq!(block[8..12], 0_u32.to_le_bytes());
            let raw = streams.dispatch(Request::Close { id, save: !replay })?;
            Ok((block[24..].to_vec(), String::from_utf8(raw)?))
        };
        let (live, take) = play(
            1,
            source.clone(),
            false,
            json!([{"binding":{"signal":"reward","value":1}}]),
        )?;
        assert_eq!(
            live,
            play(2, source.clone(), false, json!([{"trigger":"spark"}]))?.0
        );
        assert_ne!(live, play(3, source, false, json!([]))?.0);
        assert_eq!(live, play(4, take, true, json!([]))?.0);
        Ok(())
    }

    #[test]
    fn incoming_game_signal_is_one_atomic_recording_and_replays_its_mix() -> Result<()> {
        let mut streams = Streams {
            next: 0,
            players: BTreeMap::new(),
        };
        let mut score: serde_json::Value = serde_json::from_str(SOURCE)?;
        score["performance"]["bindings"] = serde_json::json!([
            {"signal":"alert","range":[10,90],"state":"tension","section":"clouds","cue":"step"}
        ]);
        streams.dispatch(Request::Open {
            source: score.to_string(),
            replay: false,
        })?;
        let pump = |id| {
            serde_json::from_value::<Request>(serde_json::json!({
                "op":"pump","id":id,"frame":0,
                "actions":[{"binding":{"signal":"alert","value":0.5}},{"binding":{"signal":"oops","value":1}}]
            }))
        };
        let live = streams.dispatch(pump(1)?)?;
        assert_eq!(live[8..12], 1_u32.to_le_bytes());
        assert_eq!(
            &live[12..24],
            [1_u32, 5, 1].map(u32::to_le_bytes).as_flattened()
        );
        let raw = streams.dispatch(Request::Close { id: 1, save: true })?;
        let saved: serde_json::Value = serde_json::from_slice(&raw)?;
        assert_eq!(
            saved["events"],
            serde_json::json!([[0,{"binding":{"signal":"alert","value":0.5}}]])
        );
        let original = String::from_utf8(raw)?;
        streams.dispatch(Request::Open {
            source: original.clone(),
            replay: true,
        })?;
        let replay = streams.dispatch(pump(2)?)?;
        assert_eq!(replay[8..12], 2_u32.to_le_bytes());
        assert_eq!(live[12..], replay[12..]);
        // Same frame-zero binding; only the replacement score chooses a
        // different section. The original replay remains independently usable.
        score["performance"]["bindings"][0]["section"] = serde_json::json!("courtyard");
        let candidate = Session::rescore(&original, &score.to_string())?;
        for (id, source, bar) in [(3, candidate, 3_u32), (4, original, 5)] {
            streams.dispatch(Request::Open {
                source,
                replay: true,
            })?;
            let block = streams.dispatch(Request::Pump {
                id,
                frame: 0,
                actions: vec![],
            })?;
            assert_eq!(block[16..20], bar.to_le_bytes());
            assert_eq!(block[20..24], 1_u32.to_le_bytes());
            assert_eq!(block[24..] == live[24..], id == 4);
        }
        Ok(())
    }

    #[test]
    fn real_bridge_replays_mixed_block_and_rejects_stale_requests() -> Result<()> {
        let mut streams = Streams {
            next: 0,
            players: BTreeMap::new(),
        };
        let opened = streams.dispatch(Request::Open {
            source: SOURCE.into(),
            replay: false,
        })?;
        assert_eq!(opened, 1_u32.to_le_bytes());
        let request = |id| Request::Pump {
            id,
            frame: 0,
            actions: vec![],
        };
        let live = streams.dispatch(Request::Pump {
            id: 1,
            frame: 0,
            actions: vec![
                Action::Trigger("step".into()),
                Action::Trigger("unknown".into()),
            ],
        })?;
        assert_eq!(live.len(), CHUNK * 4 + 24);
        assert_eq!(live[8..12], 1_u32.to_le_bytes());
        assert!(streams.dispatch(request(1)).is_err());
        let raw = streams.dispatch(Request::Close { id: 1, save: true })?;
        assert!(streams.dispatch(request(1)).is_err());
        streams.dispatch(Request::Open {
            source: String::from_utf8(raw)?,
            replay: true,
        })?;
        let playback = streams.dispatch(request(2))?;
        assert_eq!(playback[4..8], (CHUNK as u32).to_le_bytes());
        assert_eq!(playback[12..], live[12..]);
        assert!(streams
            .dispatch(Request::Pump {
                id: 2,
                frame: CHUNK as u32,
                actions: vec![]
            })
            .is_err());
        Ok(())
    }
}
