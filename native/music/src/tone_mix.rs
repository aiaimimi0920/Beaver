//! Share work inside the current output block without changing summation order.
//! Times can be bar-local (layers) or absolute (cues), never mixed in one batch.
use crate::{studio::impact::Hit, synth::Note, MAX_CUES};

const TONES: usize = MAX_CUES * 3;
const _: () = assert!(TONES >= 6 * 3);
const SLICE: usize = 128;

#[derive(Clone, Copy)]
struct Tone<'a> {
    note: &'a Note,
    start: u64,
    length: usize,
    strike: Option<[f32; 2]>,
}

impl Tone<'_> {
    fn same(&self, other: &Self, end: u64) -> bool {
        if self.start != other.start
            || self.strike != other.strike
            || !self.note.same_sound(other.note)
        {
            return false;
        }
        if self.length == other.length {
            return true;
        }
        // The last included sample is end-1. From there, the shorter
        // envelope must still have a gain of exactly one on this whole block.
        let short_end = self.start + self.length.min(other.length) as u64;
        end <= short_end && self.note.before_release(short_end - end)
    }

    fn add(&self, out: &mut [[f32; 2]], first: u64) {
        let skip = self.start.saturating_sub(first) as usize;
        if skip < out.len() {
            self.note.mix_with(
                &mut out[skip..],
                first.saturating_sub(self.start) as usize,
                0,
                self.length,
                self.strike,
            );
        }
    }
}

#[derive(Default)]
pub(crate) struct Batch<'a> {
    tones: [Option<Tone<'a>>; TONES],
    used: usize,
}

impl<'a> Batch<'a> {
    pub fn push(&mut self, note: &'a Note, start: u64, length: usize) {
        self.push_with(note, start, length, None)
    }

    pub fn push_with(
        &mut self,
        note: &'a Note,
        start: u64,
        length: usize,
        strike: Option<[f32; 2]>,
    ) {
        self.tones[self.used] = Some(Tone {
            note,
            start,
            length,
            strike,
        });
        self.used += 1;
    }

    pub fn mix(&self, out: &mut [[f32; 2]], first: u64) {
        let end = first + out.len() as u64;
        let active = &self.tones[..self.used];
        let mut indices = [0; TONES];
        let mut unique = 0;
        for (i, tone) in active.iter().flatten().enumerate() {
            if let Some(j) = active[..i]
                .iter()
                .flatten()
                .position(|old| tone.same(old, end))
            {
                indices[i] = indices[j];
            } else {
                indices[i] = unique;
                unique += 1;
            }
        }
        if unique == self.used {
            distinct(active, out, first);
        } else {
            shared(active, &indices, out, first);
        }
    }
}

fn distinct(active: &[Option<Tone>], out: &mut [[f32; 2]], first: u64) {
    let mut tones = active.iter().flatten().peekable();
    while let Some(tone) = tones.next() {
        let Some(hit) = tone.note.hit(tone.strike) else {
            tone.add(out, first);
            continue;
        };
        // Share only adjacent attacks: reordering around a different cue
        // would change the floating-point sum. One impact occupies one slot.
        let mut hits = [hit; MAX_CUES];
        let mut count = 1;
        while let Some(next) = tones.peek() {
            if next.start != tone.start || next.length != tone.length {
                break;
            }
            let Some(other) = next
                .note
                .hit(next.strike)
                .filter(|other| hit.compatible(*other))
            else {
                break;
            };
            hits[count] = other;
            count += 1;
            tones.next();
        }
        if count == 1 {
            tone.add(out, first);
        } else {
            let skip = tone.start.saturating_sub(first) as usize;
            let offset = first.saturating_sub(tone.start) as usize;
            let end = (skip + tone.length - offset).min(out.len());
            Hit::mix(&hits[..count], &mut out[skip..end], offset, tone.length);
        }
    }
}

// Keep the fixed scratch off the common non-overlap stack. A slot never
// survives the current slice; no waveform is stored for later playback.
#[inline(never)]
fn shared(active: &[Option<Tone>], indices: &[usize], out: &mut [[f32; 2]], first: u64) {
    let mut scratch = [[[0.0; 2]; SLICE]; TONES];
    for (n, part) in out.chunks_mut(SLICE).enumerate() {
        let mut ready = 0;
        for (tone, &key) in active.iter().flatten().zip(indices) {
            let source = &mut scratch[key][..part.len()];
            if key == ready {
                source.fill([0.0; 2]);
                tone.add(source, first + (n * SLICE) as u64);
                ready += 1;
            }
            for (dst, src) in part.iter_mut().zip(source) {
                dst[0] += src[0];
                dst[1] += src[1];
            }
        }
    }
}
