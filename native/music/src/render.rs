use crate::{mixer::Mixer, performance::Intensity, Bus, Grid, MixChange, MixLevels, Song};

#[path = "cue_mix.rs"]
mod cue_mix;

pub const RATE: usize = 48_000;
pub const PICKUP_FRAMES: usize = RATE * 3 / 5;
pub const MAX_CUES: usize = 8;

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Explore,
    Tension,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Beat {
    pub frame: u64,
    pub bar: u32,
    /// Zero-based position in the score; unlike bar, this can loop or jump.
    pub score_bar: u32,
    pub beat: u8,
    pub state: State,
}

#[derive(Clone, Copy)]
struct Cue {
    bar: u32,
    start: u64,
    bank: Option<usize>,
    strike: Option<[f32; 2]>,
}

#[derive(Clone)]
pub struct Player {
    song: Song,
    bar: u32,
    score_bar: u32,
    destination: Option<u32>,
    offset: usize,
    state: State,
    requested: State,
    cues: [Option<Cue>; MAX_CUES],
    intensity: Intensity,
    mixer: Option<Mixer>,
}

impl Song {
    pub fn player(&self, bar: u32, state: State) -> Player {
        Player {
            song: self.clone(),
            bar,
            score_bar: bar % self.bars.len() as u32,
            destination: None,
            offset: 0,
            state,
            requested: state,
            cues: [None; MAX_CUES],
            mixer: self.mix_spec().map(Mixer::new),
            intensity: Intensity::new(self.performance.as_ref().map_or(0.0, |p| p.intensity)),
        }
    }

    // Absolute grid positions avoid accumulating rounding drift at fractional BPM divisions.
    fn frame(&self, bar: u32, step: u8) -> u64 {
        (u64::from(bar) * 16 + u64::from(step)) * (RATE as u64 * 15) / u64::from(self.bpm)
    }

    pub fn bar_frames(&self, bar: u32) -> usize {
        (self.frame(bar, 16) - self.frame(bar, 0)) as usize
    }

    /// Render a separate immediate cue. The caller mixes it without delaying the score.
    pub fn render_pickup(&self, bar: u32, offset: usize, out: &mut [[f32; 2]]) {
        out.fill([0.0; 2]);
        self.mix_cue(None, bar, offset, out);
        finish(out);
    }

    fn tones(&self, bank: Option<usize>, bar: u32) -> (&[crate::synth::Note], usize) {
        let index = bar as usize % self.bars.len();
        match bank {
            Some(id) => {
                let effect = &self.performance.as_ref().expect("compiled effect").cues[id];
                effect.tones(index)
            }
            None => (&self.bars[index].pickup, self.spacing),
        }
    }

    pub(crate) fn mix_cue(
        &self,
        bank: Option<usize>,
        bar: u32,
        offset: usize,
        out: &mut [[f32; 2]],
    ) {
        let (notes, spacing) = self.tones(bank, bar);
        for (i, note) in notes.iter().enumerate() {
            let at = i * spacing;
            note.mix(out, offset, at, at + PICKUP_FRAMES - 2 * spacing);
        }
        if let Some(spec) = self.mix_spec() {
            let gain = spec.effects_gain();
            for sample in out.as_flattened_mut() {
                *sample *= gain;
            }
        }
    }

    pub fn section(&self, bar: u32) -> Option<&str> {
        self.performance.as_ref().map(|p| p.section(bar))
    }

    pub(crate) fn effect(&self, name: &str) -> Option<(Option<usize>, Grid)> {
        if name == "pickup" {
            return Some((None, Grid::Now));
        }
        let (index, bank) = self
            .performance
            .as_ref()?
            .cues
            .iter()
            .enumerate()
            .find(|(_, b)| b.name == name)?;
        Some((Some(index), bank.grid))
    }

    /// Return the attack frame and chord bar at or after the first available frame.
    pub(crate) fn onset(&self, grid: Grid, bar: u32, offset: usize) -> (u64, u32) {
        let now = self.frame(bar, 0) + offset as u64;
        if grid == Grid::Now {
            return (now, bar);
        }
        let step = if grid == Grid::Bar { 16 } else { 4 };
        for at in (0..16).step_by(step) {
            let frame = self.frame(bar, at);
            if frame >= now {
                return (frame, bar);
            }
        }
        (self.frame(bar, 16), bar.wrapping_add(1))
    }

    pub fn render_effect(
        &self,
        name: &str,
        bar: u32,
        offset: usize,
        out: &mut [[f32; 2]],
    ) -> Option<usize> {
        if offset >= self.bar_frames(bar) {
            return None;
        }
        let (bank, grid) = self.effect(name)?;
        let (start, chord) = self.onset(grid, bar, offset);
        out.fill([0.0; 2]);
        self.mix_cue(bank, chord, 0, out);
        finish(out);
        Some((start - self.frame(bar, 0)) as usize - offset)
    }
}

fn finish(block: &mut [[f32; 2]]) {
    for frame in block {
        for v in frame {
            *v = 0.68 * *v / (1.0 + v.abs() * 0.8);
        }
    }
}

impl Player {
    pub(crate) fn unplayed_cues(&self) -> Vec<String> {
        let frame = self.frame_position();
        self.cues
            .iter()
            .flatten()
            .filter(|cue| cue.start >= frame)
            .map(|cue| match cue.bank {
                None => "pickup".into(),
                Some(i) => self
                    .song
                    .performance
                    .as_ref()
                    .expect("compiled effect")
                    .cues[i]
                    .name
                    .clone(),
            })
            .collect()
    }

    pub fn request(&mut self, state: State) {
        self.requested = state;
    }

    pub fn position(&self) -> (u32, usize, State) {
        (self.bar, self.offset, self.state)
    }

    pub fn frame_position(&self) -> u64 {
        self.song.frame(self.bar, 0) + self.offset as u64
    }

    /// Begin on the first unrendered frame. Keep the attack chord even when
    /// the tail crosses a bar. A full pool rejects the newest request.
    pub fn pickup(&mut self) -> bool {
        self.trigger("pickup").is_some()
    }

    pub fn trigger(&mut self, name: &str) -> Option<u64> {
        let (bank, grid) = self.song.effect(name)?;
        self.schedule(bank, grid, None)
    }

    pub fn strike(&mut self, hit: &crate::Strike) -> Option<u64> {
        let (bank, grid, gain) = self.song.strike(hit)?;
        self.schedule(Some(bank), grid, Some(gain))
    }

    fn schedule(
        &mut self,
        bank: Option<usize>,
        grid: Grid,
        strike: Option<[f32; 2]>,
    ) -> Option<u64> {
        let (start, absolute) = self.song.onset(grid, self.bar, self.offset);
        let bar = self.score_bar + absolute.wrapping_sub(self.bar);
        let slot = self.cues.iter_mut().find(|slot| slot.is_none())?;
        *slot = Some(Cue {
            bar,
            start,
            bank,
            strike,
        });
        Some(start)
    }

    pub fn dispatch(&mut self, input: &crate::Dispatch) -> Option<u64> {
        let ops = self.song.resolve(input)?;
        // Reserve the only fallible resource before changing any other control.
        let at = match ops.effect {
            Some((bank, grid)) => self.schedule(bank, grid, None)?,
            None => self.frame_position(),
        };
        if let Some(state) = ops.state {
            self.request(state);
        }
        if let Some(destination) = ops.destination {
            self.destination = Some(destination);
        }
        match ops.level {
            Some((None, value)) => self.intensity.set(value),
            Some((Some(bus), value)) => {
                self.mixer.as_mut().expect("compiled mixer").set(bus, value)
            }
            None => (),
        }
        Some(at)
    }

    pub(crate) fn current_level(&self, bus: Option<Bus>) -> f32 {
        match bus {
            None => self.intensity.current(),
            Some(bus) => self.mixer.as_ref().expect("compiled mixer").gain(bus),
        }
    }

    pub fn set_mix(&mut self, change: &MixChange) -> bool {
        let Some(mixer) = &mut self.mixer else {
            return false;
        };
        if !(0.0..=1.0).contains(&change.value) {
            return false;
        }
        mixer.set(change.bus, change.value);
        true
    }

    pub fn mix_levels(&self) -> Option<MixLevels> {
        self.mixer.as_ref().map(|m| m.levels)
    }

    pub fn set_intensity(&mut self, value: f32) -> bool {
        if self.song.performance.is_none() || !(0.0..=1.0).contains(&value) {
            return false;
        }
        self.intensity.set(value);
        true
    }

    pub fn section(&self, score_bar: u32) -> Option<&str> {
        self.song.section(score_bar)
    }

    fn start_bar(&mut self) {
        self.state = self.requested;
        if let Some(destination) = self.destination.take() {
            self.score_bar = destination;
            // A cue can only wait as far as the next downbeat. Retarget
            // those attacks, never a tail that started in the previous bar.
            let frame = self.frame_position();
            for cue in self.cues.iter_mut().flatten() {
                if cue.start == frame {
                    cue.bar = destination;
                }
            }
        }
    }

    /// Caller-owned buffer; no allocations, locks or host calls while rendering.
    pub fn render(&mut self, out: &mut [[f32; 2]]) {
        self.render_events(out, |_| {});
    }

    /// Reports each beat in [start, end) once, independent of host block size.
    /// A real-time caller must also keep the event sink nonblocking.
    pub fn render_events(&mut self, mut out: &mut [[f32; 2]], mut event: impl FnMut(Beat)) {
        while !out.is_empty() {
            if self.offset == 0 {
                self.start_bar();
            }
            let bar = &self.song.bars[self.score_bar as usize];
            let layer = match self.state {
                State::Explore => &bar.explore,
                State::Tension => &bar.tension,
            };
            let length = self.song.bar_frames(self.bar);
            let count = (length - self.offset).min(out.len());
            let (block, remaining) = out.split_at_mut(count);
            block.fill([0.0; 2]);
            let base = self.song.frame(self.bar, 0);
            let at = |s| (self.song.frame(self.bar, s) - base) as usize;
            for beat in 0..4 {
                let start = at(beat * 4);
                if (self.offset..self.offset + count).contains(&start) {
                    event(Beat {
                        frame: base + start as u64,
                        bar: self.bar,
                        score_bar: self.score_bar,
                        beat,
                        state: self.state,
                    });
                }
            }
            for note in bar.common.iter().chain(layer) {
                note.mix(block, self.offset, at(note.step), at(note.end));
            }
            if let Some(performance) = &self.song.performance {
                performance.mix(
                    block,
                    (self.bar, self.score_bar),
                    self.state,
                    self.offset,
                    at,
                    &mut self.intensity,
                );
            }
            self.mix_scene(block, base + self.offset as u64);
            finish(block);
            self.offset += count;
            if self.offset == length {
                self.offset = 0;
                self.bar = self.bar.wrapping_add(1);
                self.score_bar = (self.score_bar + 1) % self.song.bars.len() as u32;
            }
            out = remaining;
        }
    }
}
