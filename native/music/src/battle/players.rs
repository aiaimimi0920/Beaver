//! Shared pulse, different jobs. The call groups accents 3+3+2;
//! the answering skin fills only the gaps left by the main stroke.
use super::{Battle, Orchestration, Part::*, Section::*, ROOT, STEP};
use crate::RATE;

pub(super) fn pitch(semitones: i32) -> f64 {
    ROOT * 2.0_f64.powf(semitones as f64 / 12.)
}

pub(super) fn string(degree: i32) -> f64 {
    let n = [0, 3, 5, 7, 10][degree.rem_euclid(5) as usize];
    pitch(24 + n + 12 * degree.div_euclid(5))
}

impl Battle {
    pub(super) fn perform(&mut self) {
        let t = self.step % 32;
        let reply = self.step >= 32;
        let power = self.energy;
        let runs = self.section == Rush;
        let space = self.section == Space;
        let root = match (self.section, reply) {
            (Answer, false) | (Space, false) => -2,               // C
            (Rush, false) | (Theme, true) | (Return, true) => -4, // B flat
            (Rush, true) => {
                if t < 16 {
                    -2
                } else {
                    -5
                }
            }
            _ => 0,
        };
        let open = self.section == Call;
        if self.orchestration == Orchestration::Ensemble {
            self.expand(t, reply, root);
        }
        if t == 0 || (runs && reply && t == 16) {
            if !open || reply {
                self.strings(
                    root,
                    if runs && reply { 16 } else { 32 },
                    self.backing_level(),
                );
            }
            if t == 0 && !reply && (runs || self.section == Return) {
                self.band.play(Wash, 0., 0.055, 0.42, RATE, 0);
            }
        }
        self.drums(t, reply);
        if !open && (!space || reply) {
            // Broken low-string pulse. Drop the moving fifth under a long
            // melodic note when easing; it returns as pressure gathers.
            let step = if runs && power > 0.62 { 4 } else { 8 };
            if t % step == 0 && (power > 0.34 || t % 16 == 0) {
                let fifth = (t / step) % 4 == 3;
                self.band.play(
                    Bass,
                    pitch(root + if fifth { 7 } else { 0 }),
                    if fifth { 0.071 } else { 0.108 },
                    -0.07,
                    STEP * (step - 1),
                    0,
                );
            }
            self.lead(t, reply);
        }
    }

    fn strings(&mut self, n: i32, span: usize, swell: f64) {
        let third = if n == 0 || n == -5 { 3 } else { 4 };
        for (interval, gain, pan) in [
            (0, 0.054, -0.23),
            (12, 0.069, 0.28),
            (19, 0.048, -0.62),
            (12 + third, 0.044, 0.63),
        ] {
            self.band
                .play(Bow, pitch(n + interval), gain * swell, pan, STEP * span, 0);
        }
    }

    fn drums(&mut self, t: usize, reply: bool) {
        let power = self.energy;
        let breath = self.section == Space;
        let front = self.section == Call || self.section == Rush;
        let turn = reply && t >= 24;
        let opening = t == 0 || t == 16;
        let accent = opening || t == 12 || (t == 24 && !turn);
        let lean = if self.orchestration == Orchestration::Ensemble && breath {
            0.37
        } else if front {
            1.0
        } else {
            0.76
        };
        let weight = lean * (0.66 + power * 0.52);
        let side = if reply { -0.53 } else { 0.53 };
        if breath && t > 0 && (!reply || t < 24) {
            return;
        }
        if turn && !breath && self.section != Theme {
            // A roll contracts towards its last stroke, then leaves a gap.
            if t == 31 || (t < 28 && t % 2 != 0) {
                return;
            }
            let gain = 0.064 + (t - 24) as f64 * 0.017;
            self.band.play(
                Side,
                if t % 2 == 0 { 131. } else { 158. },
                gain * weight,
                if t % 2 == 0 { side } else { -side },
                STEP * 4,
                t % 3 * 47,
            );
            return;
        }
        if accent && (opening || power > 0.28) {
            let strength = if t == 0 {
                0.34
            } else if t == 12 {
                0.224
            } else {
                0.271
            };
            self.band.play(
                Great,
                if opening { 63.0 } else { 76.0 },
                strength * weight,
                -0.08,
                RATE * 3 / 4,
                0,
            );
            if t == 0 || (front && power > 0.57) {
                self.band
                    .play(Side, 104.0, 0.139 * weight, -side, RATE / 3, 597);
            }
        } else if (t == 6 || t == 22 || (t == 28 && !reply)) && (front || power > 0.49) {
            self.band
                .play(Side, 134., 0.146 * weight, side, RATE / 3, 186);
        } else if (front || power > 0.7) && (t == 8 || t == 18 || (t == 26 && self.turn % 2 == 0)) {
            self.band
                .play(Rim, 226., 0.075 * weight, -side, STEP * 3, 98);
        }
    }

    pub(super) fn phrase(&self, t: usize, reply: bool) -> Option<(i32, usize)> {
        let alternate = self.turn % 2 != 0;
        let crest = match self.section {
            Answer => 5,
            Rush => 6,
            _ => 3,
        };
        // A clean leap, a held crest, two falling answers. Preserve the
        // opening contour across returns; extend or turn only its ending.
        if self.section == Space {
            return match t {
                10 => Some((-2, 6)),
                22 => Some((-1, 4)),
                28 => Some((0, 3)),
                _ => None,
            };
        }
        if self.section == Rush {
            // Sequence fragments up a pentatonic ladder; on the second
            // exchange the direction inverts and the answering skin takes over.
            if t % 4 != 0 || (reply && t >= 24) {
                return None;
            }
            let k = (t / 4) as i32;
            let lift = if self.rushes == 0 { k / 2 } else { 3 - k / 2 };
            let direction = if reply { -1 } else { 1 };
            return Some((3 + direction * (lift - 1) - 2 * (k % 2), 3));
        }
        if self.section == Answer && reply {
            let stop = if alternate { 18 } else { 22 };
            if t >= stop {
                return (t == stop).then_some((0, 8));
            }
            return match t {
                0 => Some((3, 7)),
                10 => Some((2, 4)),
                14 => Some((1, 4)),
                _ => None,
            };
        }
        if !reply {
            return match t {
                0 => Some((crest - 3, 5)),
                6 => Some((crest - 2, 2)),
                8 => Some((crest, 9)),
                18 => Some((crest - 1, 4)),
                22 => Some((crest - 2, 5)),
                28 if self.section != Theme => {
                    Some((if alternate { crest - 1 } else { crest - 3 }, 3))
                }
                _ => None,
            };
        }
        let top = if self.section == Return { 5 } else { crest + 1 };
        match t {
            0 => Some((top, 6)),
            6 => Some((top - 1, 5)),
            12 => Some((top - 2, 3)),
            16 => Some((0, if alternate { 8 } else { 12 })),
            26 if alternate => Some((1, 2)),
            28 if alternate => Some((2, 3)),
            _ => None,
        }
    }

    fn lead(&mut self, t: usize, reply: bool) {
        if let Some((degree, span)) = self.phrase(t, reply) {
            let hz = string(degree);
            let strong = t == 0 || t == 8 || t == 16;
            let weight = if strong { 0.169 } else { 0.128 };
            let pan = if reply { 0.13 } else { -0.14 };
            self.band.play(Lute, hz, weight, pan, span * STEP, 73);
            if strong && (self.section == Return || self.section == Rush) {
                self.band
                    .play(Lute, hz * 0.5, 0.093, -pan * 3., span * STEP, 446);
            }
            // Finger roll sustains the summit; the right hand breathes
            // between phrases instead of picking every subdivision.
            if span >= 8 && self.section != Theme && self.energy > 0.38 {
                for finger in 1..=4 {
                    let delay = finger * (STEP + 990) + (finger % 2) * 230;
                    let g = if finger % 2 == 0 { 0.067 } else { 0.046 };
                    self.band.play(
                        Lute,
                        hz * (1.0 + finger as f64 * 0.00052),
                        g,
                        pan,
                        STEP * 3,
                        delay,
                    );
                }
            }
        }
    }

    pub(super) fn land(&mut self) {
        self.band.play(Great, 61.0, 0.32, 0., RATE, 0);
        self.band.play(Side, 112., 0.125, -0.48, RATE / 2, 812);
        self.strings(0, 18, 1.1);
        for (i, d) in [-5, -2, 0, 3, 5].into_iter().enumerate() {
            self.band.play(
                Lute,
                string(d),
                0.105,
                i as f64 * 0.17 - 0.34,
                RATE,
                i * 1020,
            );
        }
    }
}
