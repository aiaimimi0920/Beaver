//! Godot-specific bindings. DSP, score validation and timing live in beaver-music.
use beaver_music::{Action, Beat, Session, State, MAX_BYTES, MAX_TAKE_BYTES};
use godot::prelude::*;

struct BeaverMusicExtension;

// SAFETY: the default extension entry point only registers godot-rust classes.
#[gdextension]
unsafe impl ExtensionLibrary for BeaverMusicExtension {}

// The scene and its refill thread serialize access to one Session. Neither
// calls Rust from the mixer; AudioServer only consumes the native generator.
const MAX_FRAMES: usize = 2048;

#[derive(GodotClass)]
#[class(init, base=RefCounted)]
struct BeaverMusicSynth {
    player: Option<Session>,
    beat: Option<Beat>,
    peak: f32,
    #[init(val = Box::new([[0.0; 2]; MAX_FRAMES]))]
    block: Box<[[f32; 2]; MAX_FRAMES]>,
}

#[godot_api]
impl BeaverMusicSynth {
    // The matching player checks this before starting a Thread. Older
    // single-threaded godot-rust bindings must never be called from it.
    #[func]
    fn refill_thread_supported(&self) -> bool {
        fn require_send<T: Send>() {}
        require_send::<Session>();
        true
    }

    #[func]
    fn load_score(&mut self, data: PackedByteArray) -> GString {
        self.player = None;
        self.beat = None;
        self.peak = 0.0;
        if data.len() > MAX_BYTES {
            return "乐谱超过 32 KiB".into();
        }
        let Ok(source) = std::str::from_utf8(data.as_slice()) else {
            return "乐谱必须为 UTF-8".into();
        };
        match Session::live(source) {
            Ok(song) => {
                self.player = Some(song);
                GString::new()
            }
            Err(error) => GString::from(&error.to_string()),
        }
    }

    #[func]
    fn load_take(&mut self, data: PackedByteArray) -> GString {
        self.player = None;
        self.beat = None;
        self.peak = 0.0;
        if data.len() > MAX_TAKE_BYTES {
            return "演奏记录超过 256 KiB".into();
        }
        let Ok(raw) = std::str::from_utf8(data.as_slice()) else {
            return "演奏记录必须为 UTF-8".into();
        };
        match Session::replay(raw) {
            Ok(session) => {
                self.player = Some(session);
                GString::new()
            }
            Err(error) => GString::from(&error.to_string()),
        }
    }

    #[func]
    fn take_length(&self) -> i64 {
        self.player
            .as_ref()
            .and_then(Session::length)
            .map_or(-1, |n| n as i64)
    }

    #[func]
    fn snapshot(&mut self) -> GString {
        let Some(player) = &mut self.player else {
            return "没有演奏".into();
        };
        match player.snapshot() {
            Ok(text) => GString::from(&text),
            Err(error) => GString::from(&error.to_string()),
        }
    }

    #[func]
    fn request_tension(&mut self, enabled: bool) -> bool {
        let Some(player) = &mut self.player else {
            return false;
        };
        player
            .input(Action::State(if enabled {
                State::Tension
            } else {
                State::Explore
            }))
            .is_some()
    }

    #[func]
    fn trigger_pickup(&mut self) -> bool {
        self.trigger_event("pickup".into()) >= 0
    }

    #[func]
    fn trigger_event(&mut self, name: GString) -> i64 {
        if name.len() > 24 {
            return -1;
        }
        self.player
            .as_mut()
            .and_then(|p| p.input(Action::Trigger(name.to_string())))
            .map_or(-1, |frame| frame as i64)
    }

    #[func]
    fn strike_event(&mut self, name: GString, force: f64, pan: f64) -> i64 {
        if name.len() > 24 {
            return -1;
        }
        let Some(hit) = beaver_music::Strike::new(name.to_string(), force, pan) else {
            return -1;
        };
        self.player
            .as_mut()
            .and_then(|p| p.input(Action::Strike(hit)))
            .map_or(-1, |frame| frame as i64)
    }

    #[func]
    fn dispatch_signal(&mut self, signal: GString, value: f64) -> i64 {
        if signal.len() > 24 || !(0.0..=1.0).contains(&value) {
            return -1;
        }
        self.player
            .as_mut()
            .and_then(|p| {
                p.input(Action::Binding(beaver_music::Dispatch {
                    signal: signal.to_string(),
                    value: value as f32,
                }))
            })
            .map_or(-1, |frame| frame as i64)
    }

    #[func]
    fn set_mix(&mut self, bus: GString, value: f64) -> bool {
        use beaver_music::{Bus, MixChange};
        if bus.len() > 8 || !(0.0..=1.0).contains(&value) {
            return false;
        }
        let bus = match bus.to_string().as_str() {
            "music" => Bus::Music,
            "ambience" => Bus::Ambience,
            "effects" => Bus::Effects,
            _ => return false,
        };
        self.player.as_mut().is_some_and(|s| {
            s.input(Action::Mix(MixChange {
                bus,
                value: value as f32,
            }))
            .is_some()
        })
    }

    #[func]
    fn mix_levels(&self) -> PackedFloat32Array {
        let Some(m) = self.player.as_ref().and_then(Session::mix_levels) else {
            return PackedFloat32Array::new();
        };
        PackedFloat32Array::from([m.music, m.ambience, m.effects, m.max_duck, m.current_duck])
    }

    #[func]
    fn set_intensity(&mut self, value: f64) -> bool {
        (0.0..=1.0).contains(&value)
            && self
                .player
                .as_mut()
                .is_some_and(|p| p.input(Action::Intensity(value as f32)).is_some())
    }

    #[func]
    fn section_at(&self, bar: i64) -> GString {
        u32::try_from(bar)
            .ok()
            .and_then(|n| self.player.as_ref()?.section(n))
            .map(GString::from)
            .unwrap_or_default()
    }

    #[func]
    fn peak(&self) -> f32 {
        self.peak
    }

    #[func]
    fn render_block(&mut self, count: i64) -> PackedVector2Array {
        let mut output = PackedVector2Array::new();
        let Some(player) = &mut self.player else {
            return output;
        };
        if !(1..=MAX_FRAMES as i64).contains(&count) || self.beat.is_some() {
            return output;
        }
        let samples = &mut self.block[..count as usize];
        // Even at 180 BPM the beat interval is 16000 frames, so one slot
        // suffices. Require the caller to drain it before the next block.
        player.render(samples, |beat| self.beat = Some(beat));
        output.resize(samples.len());
        for (frame, &[l, r]) in output.as_mut_slice().iter_mut().zip(samples.iter()) {
            *frame = Vector2::new(l, r);
            self.peak = self.peak.max(l.abs()).max(r.abs());
        }
        output
    }

    #[func]
    fn take_beat(&mut self) -> PackedInt64Array {
        match self.beat.take() {
            Some(beat) => PackedInt64Array::from([
                beat.frame as i64,
                i64::from(beat.bar),
                i64::from(beat.beat),
                i64::from(beat.state == State::Tension),
                i64::from(beat.score_bar),
            ]),
            None => PackedInt64Array::new(),
        }
    }
}
