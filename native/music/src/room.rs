// Short, unequal paths. The Householder scattering matrix preserves energy;
// the low-pass feedback paths attenuate it. No sampled impulse response.
struct Path {
    delay: Vec<f64>,
    cursor: usize,
    filtered: f64,
}

pub(super) struct Room([Path; 4]);

impl Room {
    pub fn new() -> Self {
        Self([1559, 2027, 2551, 3191].map(|n| Path {
            delay: vec![0.0; n],
            cursor: 0,
            filtered: 0.0,
        }))
    }

    #[inline]
    pub fn mix(&mut self, dry: [f64; 2]) -> [f64; 2] {
        let [a, b, c, d] = self.0.each_ref().map(|p| p.delay[p.cursor]);
        let half = 0.5 * (a + b + c + d);
        for (i, (p, wave)) in self.0.iter_mut().zip([a, b, c, d]).enumerate() {
            p.filtered += 0.29 * (wave - half - p.filtered);
            p.delay[p.cursor] = 0.79 * p.filtered + dry[i % 2] * [0.42, 0.42, -0.29, 0.29][i];
            p.cursor += 1;
            if p.cursor == p.delay.len() {
                p.cursor = 0;
            }
        }
        [dry[0] + 0.29 * (a + d), dry[1] + 0.29 * (b - c)]
    }
}
