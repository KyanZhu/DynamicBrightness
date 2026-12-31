use chrono::{NaiveDateTime, Timelike};
use serde::{Deserialize, Serialize};

pub fn minutes(t: NaiveDateTime) -> f64 {
    t.num_seconds_from_midnight() as f64 / 60.
}

pub fn base(level: f64, [lo, hi]: [f64; 2], at: NaiveDateTime) -> f64 {
    let x = level.clamp(0., 255.) / 255.;
    let bend = 0.9 - 0.45 * ((minutes(at) / 60. - 14.) * std::f64::consts::PI / 12.).cos();
    lo + (hi - lo) * (1. - x) / (1. + bend * x)
}

#[derive(Clone, Serialize, Deserialize, Debug)]
pub struct Curve {
    pub recorded_at: NaiveDateTime,
    pub points: Vec<[f64; 2]>,
}
impl Curve {
    pub fn valid(&self) -> bool {
        matches!(self.points.len(), 3 | 5 | 10)
            && self
                .points
                .iter()
                .all(|[x, y]| (0.0..=255.).contains(x) && (0.0..=100.).contains(y))
            && self.points.windows(2).all(|p| p[1][0] - p[0][0] >= 10.)
    }
    pub fn limits(&self) -> [f64; 2] {
        let mut lo = 100_f64;
        let mut hi = 0_f64;
        for [_, y] in &self.points {
            lo = lo.min(y.floor());
            hi = hi.max(y.ceil());
        }
        if lo == hi {
            [(lo - 1.).max(0.), (hi + 1.).min(100.)]
        } else {
            [lo, hi]
        }
    }
    pub fn target(&self, level: f64, at: NaiveDateTime) -> f64 {
        let [a, y] = self.points[0];
        let [b, z] = *self.points.last().unwrap();
        let x = level.clamp(a, b);
        let p = self.points.windows(2).find(|p| x <= p[1][0]).unwrap();
        let value = p[0][1] + (p[1][1] - p[0][1]) * (x - p[0][0]) / (p[1][0] - p[0][0]);
        let range = [0., (y - z).abs()];
        let l = 255. * (x - a) / (b - a);
        (value + base(l, range, at) - base(l, range, self.recorded_at)).clamp(0., 100.)
    }
}

#[derive(Default)]
pub struct Scene {
    level: Option<f64>,
    pending: Option<f64>,
    fast: f64,
    slow: f64,
}
impl Scene {
    pub fn pending(&self) -> bool {
        self.pending.is_some()
    }
    pub fn observe(&mut self, mut x: f64) -> f64 {
        if let Some(old) = self.level {
            if (x - old).abs() < 12. {
                self.pending = None;
                self.fast += 0.65 * (x - self.fast);
                self.slow += 0.25 * (x - self.slow);
                let y = (self.fast + self.slow) / 2.;
                self.level = Some(y);
                return y;
            }
            match self.pending.take() {
                Some(p) if (p - old) * (x - old) >= 0. => {
                    if (p - old).abs() < (x - old).abs() {
                        x = p
                    }
                }
                _ => {
                    self.pending = Some(x);
                    return old;
                }
            }
        }
        self.level = Some(x);
        self.fast = x;
        self.slow = x;
        x
    }
}

pub fn ramp(current: u8, target: f64, speed: f64, span: f64, active: bool) -> u8 {
    let d = target.clamp(0., 100.).round() - current as f64;
    if !active && current as f64 + d != 0. && d.abs() <= 2_f64.min((span / 10.).floor()) {
        return current;
    }
    let (ratio, cap, factor): (f64, f64, f64) = if d < 0. {
        (0.4, 12., 0.15)
    } else {
        (0.23, 8., 0.1)
    };
    let step = ((speed / 0.5).sqrt() * (d.abs() * ratio).min(cap).min(span.max(d.abs()) * factor))
        .round_ties_even()
        .max(1.);
    (current as f64 + d.clamp(-step, step)) as u8
}

// BGRA buffers from DXGI may contain row padding.
pub fn brightness(data: &[u8], w: usize, h: usize, pitch: usize, step: usize) -> f64 {
    let mut hist = [0.; 256];
    let mut total = 0.;
    let (cx, cy) = ((w as f64 - 1.) / 2., (h as f64 - 1.) / 2.);
    let radius = cx.hypot(cy).max(0.001);
    for y in (0..h).step_by(step) {
        for x in (0..w).step_by(step) {
            let i = y * pitch + x * 4;
            let l = (114 * data[i] as usize
                + 587 * data[i + 1] as usize
                + 299 * data[i + 2] as usize
                + 500)
                / 1000;
            let weight = 2.5 - 1.5 * (x as f64 - cx).hypot(y as f64 - cy) / radius;
            hist[l] += weight;
            total += weight;
        }
    }
    let (mut mean, mut white, mut top, mut left) = (0., 0., 0., total * 0.2);
    for (i, &n) in hist.iter().enumerate().rev() {
        let l = i as f64;
        mean += l * n;
        white += n * ((l - 200.) / 40.).clamp(0., 1.);
        let take = left.min(n);
        top += l * take;
        left -= take;
    }
    mean /= total;
    (mean + (top / (total * 0.2) - mean) * (0.10 + 0.12 * white / total)).clamp(0., 255.)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn flash() {
        let mut f = Scene::default();
        for (x, y) in [(0., 0.), (220., 0.), (0., 0.), (100., 0.), (120., 100.)] {
            assert_eq!(f.observe(x), y)
        }
    }
    #[test]
    fn zero() {
        let mut n = 12;
        for _ in 0..15 {
            n = ramp(n, 0., 0.5, 20., false)
        }
        assert_eq!(n, 0);
    }
    #[test]
    fn narrow_range() {
        assert_eq!(ramp(12, 14., 0.5, 14., false), 13);
        assert_eq!(ramp(13, 14., 0.5, 14., true), 14);
    }
    #[test]
    fn center() {
        let pixel = |i: usize| {
            let mut buf = [0; 48];
            buf[i..i + 3].fill(255);
            brightness(&buf, 3, 3, 16, 1)
        };
        assert!(pixel(20) > pixel(0));
    }
    #[test]
    fn curve() {
        let c = Curve {
            recorded_at: "2026-01-01T12:00:00".parse().unwrap(),
            points: vec![[0., 20.], [120., 12.], [255., 6.]],
        };
        assert!(c.valid());
        assert_eq!(c.limits(), [6., 20.]);
        assert!((c.target(60., c.recorded_at) - 16.).abs() < 1e-8);
    }
}
