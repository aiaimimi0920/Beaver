use crate::asset_task::Annotation;
use image::{Rgba, RgbaImage};

const GOLD: Rgba<u8> = Rgba([255, 195, 50, 255]);
const OUTLINE: Rgba<u8> = Rgba([20, 17, 12, 255]);

pub(super) fn paint(
    image: &mut RgbaImage,
    frame_size: (u32, u32),
    annotations: &[Annotation],
    pick: Option<[f64; 2]>,
) {
    let mut stroke = Stroke::new(image.width(), image.height());
    let point = |p: [f64; 2]| {
        [
            (p[0] * (frame_size.0 - 1) as f64) as i32,
            (p[1] * (frame_size.1 - 1) as f64) as i32,
        ]
    };
    for mark in annotations {
        let a = point(mark.points[0]);
        let b = point(mark.points[1]);
        if mark.kind == "box" {
            for (start, end) in [
                (a, [b[0], a[1]]),
                ([b[0], a[1]], b),
                (b, [a[0], b[1]]),
                ([a[0], b[1]], a),
            ] {
                stroke.line(start, end);
            }
        } else {
            for pair in mark.points.windows(2) {
                stroke.line(point(pair[0]), point(pair[1]));
            }
            if mark.kind == "arrow" {
                let angle = ((a[1] - b[1]) as f64).atan2((a[0] - b[0]) as f64);
                for d in [-0.45, 0.45] {
                    stroke.line(
                        b,
                        [
                            b[0] + ((angle + d).cos() * 16.0) as i32,
                            b[1] + ((angle + d).sin() * 16.0) as i32,
                        ],
                    );
                }
            }
        }
    }
    if let Some(pick) = pick {
        let [x, y] = point(pick);
        stroke.line([x - 9, y], [x + 9, y]);
        stroke.line([x, y - 9], [x, y + 9]);
    }
    stroke.composite(image);
}

// One bit per bounded decoded pixel. Build the entire original stroke union
// before drawing the one-pixel ring, so crossings never lose their gold fill.
struct Stroke {
    width: usize,
    height: usize,
    pixels: Vec<u64>,
}

impl Stroke {
    fn new(width: u32, height: u32) -> Self {
        let (width, height) = (width as usize, height as usize);
        Self {
            width,
            height,
            pixels: vec![0; (width * height).div_ceil(64)],
        }
    }

    fn line(&mut self, a: [i32; 2], b: [i32; 2]) {
        let dx = b[0] - a[0];
        let dy = b[1] - a[1];
        let steps = dx.abs().max(dy.abs()).max(1);
        for step in 0..=steps {
            let x = a[0] + dx * step / steps;
            let y = a[1] + dy * step / steps;
            for row in (y - 1).max(0)..=(y + 1).min(self.height as i32 - 1) {
                for column in (x - 1).max(0)..=(x + 1).min(self.width as i32 - 1) {
                    let offset = row as usize * self.width + column as usize;
                    self.pixels[offset / 64] |= 1 << (offset % 64);
                }
            }
        }
    }

    fn composite(self, image: &mut RgbaImage) {
        for (word, &value) in self.pixels.iter().enumerate() {
            let mut occupied = value;
            while occupied != 0 {
                let offset = word * 64 + occupied.trailing_zeros() as usize;
                occupied &= occupied - 1;
                let (x, y) = (offset % self.width, offset / self.width);
                image.put_pixel(x as u32, y as u32, GOLD);
                for row in y.saturating_sub(1)..=(y + 1).min(self.height - 1) {
                    for column in x.saturating_sub(1)..=(x + 1).min(self.width - 1) {
                        let neighbor = row * self.width + column;
                        if self.pixels[neighbor / 64] & (1 << (neighbor % 64)) == 0 {
                            image.put_pixel(column as u32, row as u32, OUTLINE);
                        }
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn outlined_strokes_do_not_wrap_at_edges_or_cover_crossing_gold() {
        let original = Rgba([1, 2, 3, 0]);
        let mut image = RgbaImage::from_pixel(11, 10, original);
        let mut stroke = Stroke::new(11, 10);
        stroke.line([0, 0], [0, 8]);
        stroke.line([0, 4], [6, 4]);
        stroke.composite(&mut image);
        assert_eq!(*image.get_pixel(0, 0), GOLD);
        assert_eq!(*image.get_pixel(0, 4), GOLD);
        assert_eq!(*image.get_pixel(1, 3), GOLD);
        assert_eq!(*image.get_pixel(2, 1), OUTLINE);
        assert_eq!(*image.get_pixel(8, 4), OUTLINE);
        assert_eq!(*image.get_pixel(10, 3), original);
        assert_eq!(*image.get_pixel(9, 4), original);
        assert_eq!(*image.get_pixel(3, 1), original);
    }

    #[test]
    fn maximum_asset_frame_stroke_mask_is_150_kib() {
        let stroke = Stroke::new(1280, 960);
        assert_eq!(
            stroke.pixels.capacity() * std::mem::size_of::<u64>(),
            150 * 1024
        );
    }
}
