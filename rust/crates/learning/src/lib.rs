use brightness_core::minutes;
use chrono::{NaiveDateTime, Timelike};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Serialize, Deserialize)]
struct Point {
    screen_brightness: f64,
    preferred_brightness: f64,
    seen_count: u32,
    updated_at: NaiveDateTime,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    lux: Option<f64>,
    #[serde(default)]
    shared: bool,
    #[serde(default)]
    legacy: bool,
}
#[derive(Default, Clone, Serialize, Deserialize)]
struct Bucket {
    samples: BTreeMap<String, Vec<Point>>,
}
#[derive(Clone, Serialize, Deserialize)]
pub struct Profile {
    version: u32,
    buckets: BTreeMap<String, Bucket>,
}
impl Default for Profile {
    fn default() -> Self {
        Self {
            version: 2,
            buckets: BTreeMap::new(),
        }
    }
}

#[derive(Clone, Default)]
pub struct Input {
    pub slot: u16,
    pub time: NaiveDateTime,
    pub level: f64,
    pub lux: Option<f64>,
    pub app: String,
}
fn distance(a: Option<f64>, b: Option<f64>) -> f64 {
    match (a, b) {
        (Some(x), Some(y)) => ((1. + x) / (1. + y)).log10().abs(),
        (None, None) => 0.,
        _ => 1.,
    }
}
fn key(slot: u16, hour: u32) -> String {
    format!("monitor:{slot}|hour:{hour:02}")
}

impl Profile {
    pub fn valid(&self) -> bool {
        self.version == 2
            && self.buckets.values().all(|b| {
                b.samples.values().all(|v| {
                    v.len() <= 5
                        && v.iter().all(|p| {
                            (0.0..=255.).contains(&p.screen_brightness)
                                && (0.0..=100.).contains(&p.preferred_brightness)
                                && p.seen_count > 0
                                && p.lux.is_none_or(|x| x >= 0.)
                        })
                })
            })
    }
    pub fn count(&self) -> u64 {
        self.buckets
            .values()
            .flat_map(|b| b.samples.values().flatten())
            .map(|p| p.seen_count as u64)
            .sum()
    }
    pub fn record(&mut self, c: &Input, value: f64) {
        let kind = if c.app.is_empty() {
            "preference".into()
        } else {
            format!("app:{}", c.app)
        };
        let v = self
            .buckets
            .entry(key(c.slot, c.time.hour()))
            .or_default()
            .samples
            .entry(kind)
            .or_default();
        let mut p = Point {
            screen_brightness: c.level,
            preferred_brightness: value,
            seen_count: 1,
            updated_at: c.time,
            lux: c.lux,
            legacy: false,
            shared: !c.app.is_empty(),
        };
        let diff = |p: &Point| (p.screen_brightness - c.level).abs();
        let nearest = v
            .iter()
            .enumerate()
            .filter(|(_, p)| distance(c.lux, p.lux) < 0.6 && diff(p) <= 16.)
            .min_by(|(_, a), (_, b)| diff(a).total_cmp(&diff(b)))
            .map(|(i, _)| i);
        if let Some(i) = nearest {
            let old = v.remove(i);
            let keep = 0.7
                * 0.5_f64.powf((c.time - old.updated_at).num_days().max(0) as f64 / 30.)
                * if old.legacy { 0.25 } else { 1. };
            p.screen_brightness += keep * (old.screen_brightness - c.level);
            p.preferred_brightness += keep * (old.preferred_brightness - value);
            p.seen_count = old.seen_count.saturating_add(1);
        } else if v.len() >= 5 {
            let i = v
                .iter()
                .enumerate()
                .min_by_key(|(_, p)| (p.seen_count.min(10), p.updated_at))
                .unwrap()
                .0;
            v.remove(i);
        }
        v.push(p);
    }
    fn offset(&self, c: &Input, base: f64, specific: bool) -> f64 {
        let app = format!("app:{}", c.app);
        let (mut total, mut sum, mut square) = (0., 0., 0.);
        for delta in 22..=26 {
            let Some(bucket) = self.buckets.get(&key(c.slot, (c.time.hour() + delta) % 24)) else {
                continue;
            };
            for (kind, points) in &bucket.samples {
                if specific && kind != &app {
                    continue;
                }
                for p in points {
                    if !specific && kind.starts_with("app:") && !p.shared {
                        continue;
                    }
                    let t = (minutes(c.time) - minutes(p.updated_at)).abs();
                    let t = t.min(1440. - t);
                    let d = (p.screen_brightness - c.level).abs();
                    if d >= 64. || t >= 120. {
                        continue;
                    }
                    let days = (c.time - p.updated_at).num_milliseconds().max(0) as f64 / 86400000.;
                    let mut w = (1. - t / 120.) * (1. - (d / 64.).powi(2)).powi(2)
                        / (1. + (d / 5.).powi(2))
                        * 0.5_f64.powf(days / 30.)
                        * p.seen_count.min(3) as f64;
                    if p.lux.is_some() != c.lux.is_some() {
                        w *= 0.4
                    } else {
                        w /= 1. + 4. * distance(c.lux, p.lux).powi(2)
                    }
                    if p.legacy {
                        w *= 0.25
                    }
                    total += w;
                    sum += w * p.preferred_brightness;
                    square += w * p.preferred_brightness.powi(2);
                }
            }
        }
        if total < 1e-6 {
            return 0.;
        }
        let avg = sum / total;
        let spread = (square / total - avg.powi(2)).max(0.).sqrt();
        let confidence = (total / if specific { 1. } else { 3. }).min(1.) / (1. + spread / 35.);
        ((avg - base.clamp(0., 100.)) * confidence).clamp(-35., 35.)
    }
    pub fn predict(&self, c: &Input, base: f64) -> f64 {
        let general = base.clamp(0., 100.) + self.offset(c, base, false);
        if c.app.is_empty() {
            return general;
        }
        (general + 0.30 * self.offset(c, general, true)).clamp(base - 35., base + 35.)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn input() -> Input {
        Input {
            slot: 1,
            time: "2026-01-01T23:59:00".parse().unwrap(),
            level: 100.,
            app: "reader.exe".into(),
            lux: None,
        }
    }
    #[test]
    fn shared_once() {
        let mut p = Profile::default();
        let mut c = input();
        p.record(&c, 50.);
        let p: Profile = serde_json::from_slice(&serde_json::to_vec(&p).unwrap()).unwrap();
        assert!(p.valid());
        assert_eq!(p.count(), 1);
        assert!((p.predict(&c, 20.) - 36.).abs() < 1e-6);
        c.app.clear();
        assert!((p.predict(&c, 20.) - 30.).abs() < 1e-6);
        c.time = "2026-01-02T00:01:00".parse().unwrap();
        assert!(p.predict(&c, 20.) > 29.);
        c.slot = 2;
        assert_eq!(p.predict(&c, 20.), 20.);
    }
    #[test]
    fn bounded() {
        let mut p = Profile::default();
        let mut c = input();
        for i in 0..10 {
            c.level = i as f64 * 20.;
            p.record(&c, 90.);
        }
        assert_eq!(p.count(), 5);
        assert!(p.predict(&c, 10.) <= 45.);
    }
}
