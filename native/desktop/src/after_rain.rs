//! Private main-window audition. Never attach PCM to a project or business log.
use crate::music_preview::{encode, preview};
use anyhow::{ensure, Context, Result};
use beaver_music::{
    after_rain::{AfterRain, Touch},
    RATE,
};
use serde::Deserialize;
use std::{
    collections::BTreeMap,
    sync::Mutex,
    time::{Duration, Instant},
};

const BLOCK: usize = RATE / 20;
const LIMIT: u32 = 600 * RATE as u32;

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub(crate) enum Request {
    Open,
    Pump {
        id: u32,
        frame: u32,
        coupled: bool,
        touches: Vec<Touch>,
    },
    Close {
        id: u32,
    },
}

#[tauri::command]
pub(crate) async fn beaver_after_rain(
    window: tauri::WebviewWindow,
    request: Request,
) -> Result<tauri::ipc::Response, String> {
    if window.label() != "main" {
        return Err("请在主窗口试听".to_owned());
    }
    static STREAMS: Mutex<Streams> = Mutex::new(Streams {
        next: 0,
        pairs: BTreeMap::new(),
    });
    preview(move || {
        STREAMS
            .lock()
            .map_err(|_| anyhow::anyhow!("无谱试听不可用"))?
            .dispatch(request)
    })
    .await
}

#[derive(Default)]
struct Streams {
    next: u32,
    pairs: BTreeMap<u32, Pair>,
}

struct Pair {
    last: Instant,
    frame: u32,
    isolated: AfterRain,
    coupled: AfterRain,
    listening: bool,
}

impl Streams {
    fn dispatch(&mut self, request: Request) -> Result<Vec<u8>> {
        self.pairs
            .retain(|_, p| p.last.elapsed() < Duration::from_secs(30));
        match request {
            Request::Open => {
                ensure!(self.pairs.len() < 2, "请先停止其他无谱试听");
                self.next = self.next.checked_add(1).context("试听编号耗尽")?;
                self.pairs.insert(
                    self.next,
                    Pair {
                        last: Instant::now(),
                        frame: 0,
                        isolated: AfterRain::new(false),
                        coupled: AfterRain::new(true),
                        listening: false,
                    },
                );
                Ok(self.next.to_le_bytes().to_vec())
            }
            Request::Close { id } => {
                self.pairs.remove(&id);
                Ok(vec![])
            }
            Request::Pump {
                id,
                frame,
                coupled,
                touches,
            } => {
                let pair = self.pairs.get_mut(&id).context("无谱试听已结束")?;
                ensure!(
                    frame == pair.frame && frame < LIMIT,
                    "无谱试听帧乱序或已结束"
                );
                ensure!(touches.len() <= 8, "单块触碰过多");
                for touch in touches {
                    pair.isolated.touch(touch);
                    pair.coupled.touch(touch);
                }
                let out = pair.render(coupled);
                pair.frame += BLOCK as u32;
                pair.last = Instant::now();
                Ok(encode(
                    out,
                    [id, frame].map(u32::to_le_bytes).as_flattened(),
                ))
            }
        }
    }
}

impl Pair {
    fn render(&mut self, coupled: bool) -> Vec<[f32; 2]> {
        // Both worlds always advance. Switching monitors only changes what
        // leaves the bridge, never the simulation state or replay inputs.
        let mut dry = vec![[0.; 2]; BLOCK];
        let mut wet = vec![[0.; 2]; BLOCK];
        self.isolated.render(&mut dry);
        self.coupled.render(&mut wet);
        let (mut output, other) = if coupled { (wet, dry) } else { (dry, wet) };
        if self.frame > 0 && coupled != self.listening {
            const FADE: usize = RATE / 50;
            for i in 0..FADE {
                let mix = i as f32 / FADE as f32;
                for c in 0..2 {
                    output[i][c] = other[i][c] * (1.0 - mix) + output[i][c] * mix;
                }
            }
        }
        self.listening = coupled;
        output
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn switching_monitors_preserves_both_timelines() -> Result<()> {
        let mut streams = Streams::default();
        let mut reference = [AfterRain::new(false), AfterRain::new(true)];
        assert_eq!(streams.dispatch(Request::Open)?, 1u32.to_le_bytes());
        for i in 0..8 {
            let frame = (i * BLOCK) as u32;
            let coupled = (i / 2) % 2 == 1;
            let touches = if i == 1 {
                vec![Touch::Firm, Touch::Light]
            } else {
                vec![]
            };
            let expected = reference.each_mut().map(|world| {
                for &t in &touches {
                    world.touch(t);
                }
                let mut block = vec![[0.; 2]; BLOCK];
                world.render(&mut block);
                encode(block, &[])
            });
            let actual = streams.dispatch(Request::Pump {
                id: 1,
                frame,
                coupled,
                touches,
            })?;
            assert_eq!(&actual[..4], &1u32.to_le_bytes());
            assert_eq!(&actual[4..8], &frame.to_le_bytes());
            let skip = if i > 0 && i % 2 == 0 {
                RATE / 50 * 4
            } else {
                0
            };
            assert!(actual[8 + skip..] == expected[usize::from(coupled)][skip..]);
        }
        Ok(())
    }

    #[test]
    fn invalid_input_does_not_advance_and_close_is_idempotent() -> Result<()> {
        let mut streams = Streams::default();
        streams.dispatch(Request::Open)?;
        let pump = |frame, n| Request::Pump {
            id: 1,
            frame,
            coupled: true,
            touches: vec![Touch::Firm; n],
        };
        assert!(streams.dispatch(pump(1, 1)).is_err());
        assert!(streams.dispatch(pump(0, 9)).is_err());
        assert_eq!(streams.dispatch(pump(0, 0))?.len(), 8 + BLOCK * 4);
        for _ in 0..2 {
            streams.dispatch(Request::Close { id: 1 })?;
        }
        assert!(streams.dispatch(pump(BLOCK as u32, 0)).is_err());
        Ok(())
    }
}
