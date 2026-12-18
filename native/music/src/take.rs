//! A self-contained performance is source text and control inputs, never audio.
use crate::{score::Object, Beat, Player, Song, State, MAX_CUES, PICKUP_FRAMES, RATE};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

#[path = "take_quality.rs"]
mod inspection;
pub use inspection::TakeReport;

const FORMAT: &str = "beaver.take/1";
// Bump these compatibility IDs on any change to event semantics or sound models.
const STRIKE_CLOCK: &str = "beaver.clock/4";

fn has_strike(events: &[(u64, Action)]) -> bool {
    events
        .iter()
        .any(|(_, input)| matches!(input, Action::Strike(_)))
}

fn clock(song: &Song, events: &[(u64, Action)]) -> &'static str {
    if has_strike(events) {
        STRIKE_CLOCK
    } else if song.mix_spec().is_some() {
        "beaver.clock/3"
    } else if song.bindings().is_empty() {
        "beaver.clock/1"
    } else {
        "beaver.clock/2"
    }
}

// The contract covers the whole declared palette, including instruments
// reachable only through a cue or an alternative arrangement.
fn models(song: &Song) -> &'static str {
    if song
        .performance
        .as_ref()
        .is_some_and(|p| p.cues.iter().any(|c| c.is_impact()))
    {
        "beaver.voices/4"
    } else if song.custom_backing {
        "beaver.voices/3"
    } else if song.bowed {
        "beaver.voices/2"
    } else {
        "beaver.voices/1"
    }
}
const MAX_EVENTS: usize = 2048;
const MAX_FRAMES: u64 = 600 * RATE as u64;
pub const MAX_TAKE_BYTES: usize = 256 * 1024;

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Action {
    State(State),
    Intensity(f32),
    Trigger(String),
    Strike(#[serde(deserialize_with = "crate::bindings::input")] crate::Strike),
    Binding(#[serde(deserialize_with = "crate::bindings::input")] crate::Dispatch),
    Mix(#[serde(deserialize_with = "crate::bindings::input")] crate::MixChange),
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Take {
    format: String,
    engine: String,
    models: String,
    rate: usize,
    seed: u32,
    revision: String,
    source: String,
    frames: u64,
    events: Vec<(u64, Action)>,
}

impl Take {
    fn checked(raw: &str) -> Result<(Self, Song)> {
        ensure!(raw.len() <= MAX_TAKE_BYTES, "演奏记录超过 256 KiB");
        let Object(take): Object<Take> =
            serde_json::from_str(raw).map_err(|e| anyhow::anyhow!("演奏记录结构错误：{e}"))?;
        let song = take.validate()?;
        Ok((take, song))
    }

    fn validate(&self) -> Result<Song> {
        ensure!(
            self.format == FORMAT && self.rate == RATE,
            "演奏记录的格式或帧率不匹配"
        );
        ensure!(
            (1..=MAX_FRAMES).contains(&self.frames) && self.events.len() <= MAX_EVENTS,
            "演奏记录应为 1 帧至 10 分钟，最多 2048 个事件"
        );
        let song = Song::compile(&self.source)?;
        ensure!(self.models == models(&song), "演奏音色版本与乐谱不匹配");
        ensure!(
            self.engine == clock(&song, &self.events),
            "演奏时钟与乐谱或输入版本不匹配"
        );
        ensure!(
            song.seed == self.seed && revision(&self.source) == self.revision,
            "演奏乐谱摘要或种子不匹配"
        );
        // Validate pool occupancy without rendering up to ten minutes of audio.
        let mut until = [0; MAX_CUES];
        let (mut previous, mut bar, mut start) = (0, 0, 0);
        for (i, (frame, action)) in self.events.iter().enumerate() {
            let n = i + 1;
            ensure!(
                *frame >= previous && *frame < self.frames,
                "第 {n} 个事件时间无效"
            );
            previous = *frame;
            let effect = match action {
                Action::State(_) => None,
                Action::Mix(_) => {
                    ensure!(
                        song.mix_spec().is_some(),
                        "第 {n} 个操作需要 performance.mixer"
                    );
                    None
                }
                Action::Intensity(v) => {
                    ensure!(
                        song.performance.is_some() && (0.0..=1.0).contains(v),
                        "第 {n} 个事件强度无效或乐谱没有附加轨编曲"
                    );
                    None
                }
                Action::Binding(input) => {
                    song.resolve(input)
                        .with_context(|| format!("第 {n} 个游戏绑定不存在或输入值无效"))?
                        .effect
                }
                Action::Trigger(name) => Some(
                    song.effect(name)
                        .with_context(|| format!("第 {n} 个音效不存在"))?,
                ),
                Action::Strike(hit) => {
                    let (bank, grid, _) = song
                        .strike(hit)
                        .with_context(|| format!("第 {n} 个事件不是已声明的单次敲击"))?;
                    Some((Some(bank), grid))
                }
            };
            if let Some((_, grid)) = effect {
                while *frame >= start + song.bar_frames(bar) as u64 {
                    start += song.bar_frames(bar) as u64;
                    bar += 1;
                }
                let (at, _) = song.onset(grid, bar, (*frame - start) as usize);
                let slot = until
                    .iter_mut()
                    .find(|t| **t <= *frame)
                    .with_context(|| format!("第 {n} 个事件超出复音预算"))?;
                *slot = at + PICKUP_FRAMES as u64;
            }
        }
        Ok(song)
    }
}

fn revision(source: &str) -> String {
    format!("{:x}", Sha256::digest(source.as_bytes()))
}

pub struct Session {
    player: Player,
    take: Take,
    replay: Option<usize>,
    overflow: bool,
}

fn apply(player: &mut Player, action: &Action) -> Option<u64> {
    match action {
        Action::Binding(input) => return player.dispatch(input),
        Action::Mix(change) => return player.set_mix(change).then(|| player.frame_position()),
        Action::Trigger(name) => return player.trigger(name),
        Action::Strike(hit) => return player.strike(hit),
        Action::State(state) => player.request(*state),
        Action::Intensity(value) => {
            if !player.set_intensity(*value) {
                return None;
            }
        }
    }
    Some(player.frame_position())
}

impl Session {
    pub fn live(source: &str) -> Result<Self> {
        let song = Song::compile(source)?;
        Ok(Self {
            player: song.player(0, State::Explore),
            take: Take {
                format: FORMAT.into(),
                engine: clock(&song, &[]).into(),
                models: models(&song).into(),
                rate: RATE,
                seed: song.seed,
                revision: revision(source),
                source: source.into(),
                frames: 0,
                events: Vec::with_capacity(MAX_EVENTS),
            },
            replay: None,
            overflow: false,
        })
    }

    pub fn replay(raw: &str) -> Result<Self> {
        let (take, song) = Take::checked(raw)?;
        Ok(Self {
            player: song.player(0, State::Explore),
            take,
            replay: Some(0),
            overflow: false,
        })
    }

    /// Author a separate take. Preserve the exact input array (including decimal
    /// spellings and same-frame ordering), not the old score's resolved effects.
    /// Recompute quantization and voice occupancy on the new score's clock.
    pub fn rescore(raw: &str, source: &str) -> Result<String> {
        use serde_json::value::{to_raw_value, RawValue};
        use std::collections::BTreeMap;

        let (original, _) = Take::checked(raw).map_err(|e| anyhow::anyhow!("原演奏无效：{e:#}"))?;
        let song = Song::compile(source).map_err(|e| anyhow::anyhow!("新乐谱无效：{e:#}"))?;
        // Only borrow fields after rejecting unknown, missing and duplicate keys.
        let mut fields: BTreeMap<String, &RawValue> = serde_json::from_str(raw)?;
        let score = to_raw_value(source)?;
        let hash = to_raw_value(&revision(source))?;
        let seed = to_raw_value(&song.seed)?;
        let engine = to_raw_value(clock(&song, &original.events))?;
        let voices = to_raw_value(models(&song))?;
        fields.insert("source".into(), &score);
        fields.insert("revision".into(), &hash);
        fields.insert("seed".into(), &seed);
        fields.insert("engine".into(), &engine);
        fields.insert("models".into(), &voices);
        let result = serde_json::to_string(&fields)?;
        Take::checked(&result).map_err(|e| anyhow::anyhow!("新乐谱无法重放这组输入：{e:#}"))?;
        Ok(result)
    }

    pub fn section(&self, bar: u32) -> Option<&str> {
        self.player.section(bar)
    }

    pub fn frame(&self) -> u64 {
        self.player.frame_position()
    }

    pub fn mix_levels(&self) -> Option<crate::MixLevels> {
        self.player.mix_levels()
    }

    /// End-of-block fader gains and active ducking, not the cumulative peaks.
    pub fn mix_position(&self) -> Option<[f32; 4]> {
        use crate::Bus;
        let duck = self.mix_levels()?.current_duck;
        let gain = |bus| self.player.current_level(Some(bus));
        Some([
            gain(Bus::Music),
            gain(Bus::Ambience),
            gain(Bus::Effects),
            duck,
        ])
    }

    pub fn length(&self) -> Option<u64> {
        self.replay.map(|_| self.take.frames)
    }

    /// Control-thread operation. Rejections are never included in the take.
    pub fn input(&mut self, action: Action) -> Option<u64> {
        if self.replay.is_some() {
            return None;
        }
        let at = apply(&mut self.player, &action)?;
        let frame = self.frame();
        if self.take.events.len() < MAX_EVENTS {
            self.take.events.push((frame, action));
        } else {
            // Exhausting the recorder never interrupts the game.
            self.overflow = true;
        }
        Some(at)
    }

    /// Snapshot the generated prefix, excluding inputs not yet rendered.
    pub fn snapshot(&mut self) -> Result<String> {
        ensure!(self.replay.is_none(), "重放期间不能记录");
        let end = self.frame();
        ensure!(
            !self.overflow && (1..=MAX_FRAMES).contains(&end),
            "没有可保存的演奏，或记录超过 10 分钟、2048 个事件"
        );
        self.take.frames = end;
        let cut = self.take.events.partition_point(|(t, _)| *t < end);
        let mut pending = self.take.events.split_off(cut);
        // Rendered prefixes only grow. A first strike still pending at end
        // must not change the version of a legacy-compatible prefix.
        if self.take.engine != STRIKE_CLOCK && has_strike(&self.take.events) {
            self.take.engine = STRIKE_CLOCK.into();
        }
        let raw = serde_json::to_string(&self.take);
        self.take.events.append(&mut pending);
        let raw = raw?;
        ensure!(raw.len() <= MAX_TAKE_BYTES, "演奏记录超过 256 KiB");
        Ok(raw)
    }

    /// Split the host block at input boundaries. The event array and action
    /// strings remain in place throughout playback. No allocation or decoding.
    pub fn render(&mut self, out: &mut [[f32; 2]], mut event: impl FnMut(Beat)) -> usize {
        let Some(index) = self.replay.as_mut() else {
            self.player.render_events(out, event);
            return out.len();
        };
        let count = out
            .len()
            .min((self.take.frames - self.player.frame_position()) as usize);
        let mut done = 0;
        while done < count {
            let frame = self.player.frame_position();
            let mut end = count;
            if let Some((at, action)) = self.take.events.get(*index) {
                if *at == frame {
                    apply(&mut self.player, action).expect("prevalidated replay input");
                    *index += 1;
                    continue;
                }
                end = end.min(done + (*at - frame) as usize);
            }
            self.player.render_events(&mut out[done..end], &mut event);
            done = end;
        }
        out[count..].fill([0.0; 2]);
        count
    }
}
