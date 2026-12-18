//! A second reading of the same theme. Listen to the conductor's phrase,
//! not elapsed time: a short victory can end before the full ensemble enters.
use super::{
    players::{pitch, string},
    Battle, Orchestration,
    Part::Strings,
    Section::*,
    STEP,
};

impl Battle {
    pub(super) fn backing_level(&self) -> f64 {
        match (self.orchestration, self.section) {
            (Orchestration::Ensemble, Space) => 0.48,
            (Orchestration::Ensemble, Return) => 0.54,
            (Orchestration::Ensemble, Rush | Answer) => 0.83,
            (_, Space) => 0.72,
            _ => 1.,
        }
    }

    fn desk(&mut self, hz: f64, level: f64, pan: f64, span: usize, delay: usize) {
        self.band.play(Strings, hz, level, pan, span * STEP, delay);
    }

    // The two wings of the ensemble enter slightly apart. Each takes its
    // own breath; the built-in phase drift is independent on each wing.
    fn wings(&mut self, hz: f64, level: f64, span: usize, right_first: bool) {
        let pan = if right_first { 0.82 } else { -0.82 };
        self.desk(hz * 0.9988, level, pan, span, 289);
        self.desk(hz * 1.0016, level * 0.91, -pan, span, 1379);
    }

    pub(super) fn expand(&mut self, t: usize, reply: bool, root: i32) {
        let body = pitch(root);
        let force = 0.78 + 0.32 * self.energy;
        match self.section {
            // Keep the entire solo exposition untouched. In the answer,
            // a single distant desk borrows the top of the plucked line.
            Answer => {
                if t == 8 && !reply {
                    if let Some((degree, span)) = self.phrase(t, reply) {
                        self.desk(string(degree) / 2., 0.073 * force, -0.68, span + 4, 921);
                    }
                } else if reply && t == 0 {
                    self.desk(body * 3., 0.063 * force, 0.63, 16, 705);
                }
            }
            // Long strokes pull against the running plucks. The counterline
            // rises by fifths, then gives the cadence back to the drums.
            Rush if t == 0 || t == 16 => {
                let side = if reply { 0.66 } else { -0.66 };
                let ratio = if (t == 0) == reply { 3. } else { 2. };
                self.desk(body * ratio, 0.083 * force, side, 14, 311);
                if self.rushes > 0 {
                    self.desk(body * ratio * 2., 0.051 * force, -side, 12, 1181);
                }
            }
            // Narrow down to one low voice before opening both sides.
            Space if reply && t == 16 => {
                self.desk(body, 0.108, -0.12, 16, 151);
            }
            Return => {
                // A sustained foundation rather than a second drum pattern.
                if t == 0 {
                    self.desk(body, 0.126 * force, 0.09, 32, 113);
                    self.desk(body * 3., 0.082 * force, -0.43, 30, 1047);
                }

                // Reuse the actual contour and its variable answer, never a
                // parallel note list. Open out on the leap; reunite at home.
                let Some((degree, span)) = self.phrase(t, reply) else {
                    return;
                };
                let hz = string(degree);
                let high = (!reply && t == 8) || (reply && t == 0);
                if high {
                    self.wings(hz, 0.097 * force, span + 2, reply);
                    self.desk(hz / 2., 0.082 * force, 0.46, span + 3, 587);
                } else if !reply && t == 0 {
                    self.wings(hz / 2., 0.103 * force, 8, false);
                } else if reply && degree == 0 {
                    self.wings(hz, 0.106 * force, span, true);
                    self.desk(hz / 2., 0.086 * force, 0., span + 2, 353);
                } else if span >= 4 {
                    let side = if reply { -0.71 } else { 0.71 };
                    self.desk(hz, 0.079 * force, side, span + 1, 751);
                }
            }
            _ => {}
        }
    }
}
