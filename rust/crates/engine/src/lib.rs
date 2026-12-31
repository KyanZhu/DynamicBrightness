mod storage;
mod worker;
use brightness_core::{base, Curve};
use brightness_learning::{Input, Profile};
use brightness_windows::{self as win, Display};
use chrono::Local;
use serde::Serialize;
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
    thread,
    time::Duration,
};
pub use storage::Settings;
use storage::{read, save, CONFIG, HISTORY};

#[derive(Default, Serialize, Clone)]
pub struct Status {
    sample: u64,
    actual: Option<u8>,
    level: Option<f64>,
    target: Option<f64>,
    app: String,
    mode: String,
    error: String,
    #[serde(skip)]
    pending: Option<u8>,
    #[serde(skip)]
    revision: u64,
    #[serde(skip)]
    calibration: Option<u8>,
    #[serde(skip)]
    restoring: bool,
}
#[derive(Serialize)]
pub struct Snapshot {
    settings: Settings,
    displays: BTreeMap<u16, Display>,
    status: BTreeMap<u16, Status>,
    limits: [f64; 2],
    anchors: Option<[f64; 2]>,
    count: u64,
    lux: Option<f64>,
    curve: Vec<[f64; 3]>,
    error: String,
}
struct Data {
    dir: PathBuf,
    settings: Settings,
    profile: Profile,
    displays: BTreeMap<u16, Display>,
    status: BTreeMap<u16, Status>,
    lux: Option<f64>,
    generation: u64,
    error: String,
}
#[derive(Clone)]
pub struct Engine(Arc<Mutex<Data>>);
fn predict(c: &Settings, p: &Profile, i: &Input) -> (f64, f64) {
    let [lo, hi] = c.limits(i.slot);
    let value = match c.calibrations.get(&i.slot) {
        Some(curve) => curve.target(i.level, i.time),
        None => base(i.level, [c.min_brightness, c.max_brightness], i.time),
    };
    if value == 0. || lo == 0. && value < 0.5 {
        return (lo, lo);
    }
    let shift = i.lux.map_or(0., |lux| {
        (lux.max(1.) / 150.).log10().clamp(-1., 1.) * ((hi - lo) * 0.2).min(10.)
    });
    let reference = value + shift;
    let v = if c.preference_learning {
        p.predict(i, reference)
    } else {
        reference
    };
    (reference.clamp(lo, hi), v.clamp(lo, hi))
}
impl Engine {
    pub fn start(dir: PathBuf, legacy: Option<&Path>) -> Result<Self, String> {
        if !dir.join(CONFIG).exists() && !dir.join(HISTORY).exists() {
            if let Some(old) =
                legacy.filter(|p| p.join(CONFIG).exists() || p.join(HISTORY).exists())
            {
                let (mut c, p) = read(old)?;
                c.enabled = false;
                save(&dir, HISTORY, &p)?;
                save(&dir, CONFIG, &c)?;
            }
        }
        let (settings, profile) = read(&dir)?;
        let engine = Self(Arc::new(Mutex::new(Data {
            settings,
            profile,
            dir,
            status: Default::default(),
            displays: Default::default(),
            lux: None,
            generation: 0,
            error: String::new(),
        })));
        let e = engine.clone();
        thread::spawn(move || {
            let mut last = vec![];
            let mut prev: Option<f64> = None;
            loop {
                let ds = win::displays();
                if last != ds {
                    last = ds.clone();
                    let mut d = e.0.lock().unwrap();
                    d.generation += 1;
                    let generation = d.generation;
                    d.displays = d.settings.bind(ds);
                    d.status = d
                        .displays
                        .keys()
                        .map(|&id| (id, Status::default()))
                        .collect();
                    if let Err(err) = save(&d.dir, CONFIG, &d.settings) {
                        d.error = err
                    }
                    for (&id, screen) in &d.displays {
                        let engine = e.clone();
                        let screen = screen.clone();
                        thread::spawn(move || worker::run(engine, id, screen, generation));
                    }
                }
                let mode = e.0.lock().unwrap().settings.light_mode.clone();
                let value = match mode.as_str() {
                    "Dim" => Some(15.),
                    "Normal" => Some(150.),
                    "Bright" => Some(1500.),
                    "Sensor" => win::light(),
                    _ => None,
                };
                prev = match (prev, value) {
                    (Some(a), Some(b)) if mode == "Sensor" => {
                        Some(if (a - b).abs() > 2_f64.max(a * 0.1) {
                            a * 0.7 + b * 0.3
                        } else {
                            a
                        })
                    }
                    _ => value,
                };
                e.0.lock().unwrap().lux = prev;
                thread::sleep(Duration::from_secs(3));
            }
        });
        Ok(engine)
    }
    pub fn snapshot(&self, graph: bool) -> Snapshot {
        let d = self.0.lock().unwrap();
        let c = &d.settings;
        let id = c.monitor_index;
        let curve = if graph {
            let mut i = Input {
                slot: id,
                time: Local::now().naive_local(),
                level: 0.,
                app: d.status.get(&id).map(|s| s.app.clone()).unwrap_or_default(),
                lux: d.lux,
            };
            (0..=50)
                .map(|x| {
                    i.level = x as f64 * 5.1;
                    let (a, b) = predict(c, &d.profile, &i);
                    [x as f64 * 2., a, b]
                })
                .collect()
        } else {
            vec![]
        };
        Snapshot {
            settings: c.clone(),
            displays: d.displays.clone(),
            status: d.status.clone(),
            count: d.profile.count(),
            limits: c.limits(id),
            anchors: c.calibrations.get(&id).map(Curve::limits),
            lux: d.lux,
            curve,
            error: d.error.clone(),
        }
    }
    pub fn configure(
        &self,
        mut c: Settings,
        limits: Option<[f64; 2]>,
        restore: bool,
    ) -> Result<(), String> {
        let mut d = self.0.lock().unwrap();
        if d.status.values().any(|s| s.calibration.is_some()) {
            return Err("Calibration active".into());
        }
        if !d.displays.is_empty() && !d.displays.contains_key(&c.monitor_index) {
            return Err("Display disconnected".into());
        }
        c.devices = d.settings.devices.clone();
        c.calibrations = d.settings.calibrations.clone();
        c.display_limits = d.settings.display_limits.clone();
        if let Some(pair) = limits {
            c.display_limits.insert(c.monitor_index, pair);
        }
        if restore {
            c.display_limits.remove(&c.monitor_index);
        }
        if !c.valid() {
            return Err("Invalid settings".into());
        }
        save(&d.dir, CONFIG, &c)?;
        d.settings = c;
        for s in d.status.values_mut() {
            s.revision += 1;
            s.pending = None;
        }
        Ok(())
    }
    pub fn reset(&self) -> Result<(), String> {
        let mut d = self.0.lock().unwrap();
        let p = Profile::default();
        save(&d.dir, HISTORY, &p)?;
        d.profile = p;
        for s in d.status.values_mut() {
            s.revision += 1;
        }
        Ok(())
    }
    pub fn manual(&self, id: u16, value: u8) -> Result<(), String> {
        let mut d = self.0.lock().unwrap();
        let [lo, hi] = d.settings.limits(id);
        let s = d.status.get_mut(&id).ok_or("Display disconnected")?;
        if s.actual.is_none()
            || value > 100
            || s.calibration.is_none() && !(lo..=hi).contains(&(value as f64))
        {
            return Err("Brightness unavailable".into());
        }
        s.pending = Some(value);
        s.restoring = false;
        s.revision += 1;
        Ok(())
    }
    pub fn begin(&self, id: u16) -> Result<[i32; 4], String> {
        let mut d = self.0.lock().unwrap();
        if d.status.values().any(|s| s.calibration.is_some()) {
            return Err("Calibration active".into());
        }
        let s = d.status.get_mut(&id).ok_or("Display disconnected")?;
        s.calibration = Some(s.actual.ok_or("Brightness unavailable")?);
        s.level = None;
        s.pending = None;
        s.revision += 1;
        Ok(d.displays[&id].bounds)
    }
    pub fn finish(&self, points: Option<Vec<[f64; 2]>>) -> Result<(), String> {
        let mut d = self.0.lock().unwrap();
        let Some((id, old)) = d
            .status
            .iter()
            .find_map(|(&k, s)| s.calibration.map(|v| (k, v)))
        else {
            return Err("Display disconnected".into());
        };
        let mut pending = Some(old);
        if let Some(mut points) = points {
            points.sort_by(|a, b| a[0].total_cmp(&b[0]));
            let curve = Curve {
                recorded_at: Local::now().naive_local(),
                points,
            };
            if !curve.valid() {
                return Err("Scenes are not distinct".into());
            }
            let mut c = d.settings.clone();
            c.calibrations.insert(id, curve);
            c.display_limits.remove(&id);
            save(&d.dir, CONFIG, &c)?;
            d.settings = c;
            pending = None;
        }
        let s = d.status.get_mut(&id).unwrap();
        s.calibration = None;
        s.pending = pending;
        s.restoring = pending.is_some();
        s.revision += 1;
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn endpoint_first_calibration_sorts_measured_levels_and_reloads() {
        let dir = tempfile::tempdir().unwrap();
        let status = Status {
            calibration: Some(20),
            ..Default::default()
        };
        let engine = Engine(Arc::new(Mutex::new(Data {
            dir: dir.path().to_owned(),
            settings: Settings::default(),
            profile: Profile::default(),
            displays: BTreeMap::new(),
            status: BTreeMap::from([(1, status)]),
            lux: None,
            generation: 0,
            error: String::new(),
        })));
        assert!(engine
            .finish(Some(vec![[13., 20.], [242., 6.], [235., 11.]]))
            .is_err());
        engine
            .finish(Some(vec![[13., 20.], [242., 6.], [126., 13.]]))
            .unwrap();
        let (settings, profile) = read(dir.path()).unwrap();
        assert_eq!(
            settings.calibrations[&1].points,
            vec![[13., 20.], [126., 13.], [242., 6.]]
        );
        assert_eq!(settings.limits(1), [6., 20.]);
        assert_eq!(profile.count(), 0);
    }
    #[test]
    #[ignore = "read-only check of legacy data and attached devices"]
    fn compatibility() {
        let (mut c, p) = read(Path::new("../../../dist")).unwrap();
        let slots = c.devices.values().copied().collect::<Vec<_>>();
        let screens = c.bind(win::displays());
        println!(
            "Live slots: {:?}, matched legacy slots: {}, profile valid: {}",
            screens.keys(),
            screens.keys().filter(|s| slots.contains(s)).count(),
            p.valid()
        );
        assert!(screens.keys().all(|slot| slots.contains(slot)));
    }
    #[test]
    fn zero_and_limits() {
        let mut c = Settings {
            min_brightness: 0.,
            limit_min: 0.,
            limit_max: 20.,
            ..Default::default()
        };
        let mut i = Input {
            slot: 1,
            level: 255.,
            lux: Some(1500.),
            ..Default::default()
        };
        let mut p = Profile::default();
        p.record(&i, 90.);
        assert_eq!(predict(&c, &p, &i).1, 0.);
        i.level = 0.;
        assert_eq!(predict(&c, &p, &i).1, 20.);
        c.limit_min = 21.;
        assert!(!c.valid());
    }
}
