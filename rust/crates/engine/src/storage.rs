use brightness_core::Curve;
use brightness_learning::Profile;
use brightness_windows::Display;
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use std::{collections::BTreeMap, fs, io::Write, path::Path};

#[derive(Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub enabled: bool,
    pub language: String,
    pub speed: String,
    pub preference_learning: bool,
    pub multi_monitor: bool,
    pub low_power_mode: bool,
    pub monitor_index: u16,
    pub light_mode: String,
    pub idle_enabled: bool,
    pub idle_percent: u8,
    pub idle_minutes: u16,
    pub paused_apps: Vec<String>,
    pub min_brightness: f64,
    pub max_brightness: f64,
    pub limit_min: f64,
    pub limit_max: f64,
    pub display_limits: BTreeMap<u16, [f64; 2]>,
    pub calibrations: BTreeMap<u16, Curve>,
    pub devices: BTreeMap<String, u16>,
    pub legacy_slots: Vec<u16>,
}
impl Default for Settings {
    fn default() -> Self {
        Self {
            enabled: false,
            language: "system".into(),
            speed: "Balanced".into(),
            preference_learning: true,
            multi_monitor: false,
            low_power_mode: false,
            monitor_index: 1,
            light_mode: "Off".into(),
            idle_enabled: false,
            idle_percent: 40,
            idle_minutes: 5,
            paused_apps: vec![],
            min_brightness: 10.,
            max_brightness: 100.,
            limit_min: 10.,
            limit_max: 100.,
            display_limits: Default::default(),
            calibrations: Default::default(),
            devices: Default::default(),
            legacy_slots: vec![],
        }
    }
}
fn bounds([a, b]: [f64; 2]) -> bool {
    a >= 0. && b <= 100. && a <= b
}
impl Settings {
    pub fn valid(&self) -> bool {
        matches!(self.speed.as_str(), "Smooth" | "Balanced" | "Fast")
            && matches!(self.language.as_str(), "system" | "en" | "zh-CN")
            && matches!(
                self.light_mode.as_str(),
                "Off" | "Dim" | "Normal" | "Bright" | "Sensor"
            )
            && (1..=256).contains(&self.monitor_index)
            && self.devices.values().all(|i| (1..=256).contains(i))
            && (1..=1440).contains(&self.idle_minutes)
            && self.idle_percent <= 100
            && bounds([self.limit_min, self.limit_max])
            && [self.min_brightness, self.max_brightness]
                .iter()
                .all(|x| (0.0..=100.).contains(x))
            && self.calibrations.values().all(Curve::valid)
            && self.display_limits.values().all(|v| bounds(*v))
            && self
                .paused_apps
                .iter()
                .all(|a| a.ends_with(".exe") && a.len() > 4 && !a.contains(['/', '\\', ':']))
    }
    pub fn limits(&self, id: u16) -> [f64; 2] {
        self.display_limits
            .get(&id)
            .copied()
            .or_else(|| self.calibrations.get(&id).map(Curve::limits))
            .unwrap_or([self.limit_min, self.limit_max])
    }
    pub fn bind(&mut self, ds: Vec<Display>) -> BTreeMap<u16, Display> {
        let mut out = BTreeMap::new();
        let first = self.devices.is_empty();
        for (i, d) in ds.iter().enumerate() {
            let unique = !d.hardware.is_empty()
                && ds.iter().filter(|x| x.hardware == d.hardware).count() == 1;
            let old = self
                .devices
                .get(&d.path)
                .or_else(|| {
                    if unique {
                        self.devices.get(&d.hardware)
                    } else {
                        None
                    }
                })
                .copied()
                .filter(|s| !out.contains_key(s));
            let id = old.or_else(|| {
                if first {
                    Some(i as u16 + 1)
                } else {
                    (1..=256).find(|j| {
                        !self.devices.values().any(|k| k == j)
                            && !self.legacy_slots.contains(j)
                            && !self.calibrations.contains_key(j)
                            && !out.contains_key(j)
                    })
                }
            });
            if let Some(id) = id {
                self.devices.insert(d.path.clone(), id);
                if unique {
                    self.devices.entry(d.hardware.clone()).or_insert(id);
                }
                out.insert(id, d.clone());
            }
        }
        if !out.contains_key(&self.monitor_index) {
            if let Some(&id) = out.keys().next() {
                self.monitor_index = id;
            }
        }
        out
    }
}

pub const CONFIG: &str = "config.json";
pub const HISTORY: &str = "brightness_profile_v2.json";
pub fn save(dir: &Path, file: &str, data: &impl Serialize) -> Result<(), String> {
    fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let mut tmp = tempfile::NamedTempFile::new_in(dir).map_err(|e| e.to_string())?;
    serde_json::to_writer_pretty(&mut tmp, data).map_err(|e| e.to_string())?;
    tmp.flush()
        .and_then(|_| tmp.as_file().sync_all())
        .map_err(|e| e.to_string())?;
    tmp.persist(dir.join(file)).map_err(|e| e.to_string())?;
    Ok(())
}
fn load<T: Default + DeserializeOwned>(dir: &Path, name: &str) -> Result<T, String> {
    let path = dir.join(name);
    match fs::read(&path) {
        Ok(bytes) => serde_json::from_slice(&bytes).map_err(|e| format!("{}: {e}", path.display())),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(T::default()),
        Err(e) => Err(e.to_string()),
    }
}
pub fn read(dir: &Path) -> Result<(Settings, Profile), String> {
    let c: Settings = load(dir, CONFIG)?;
    let p: Profile = load(dir, HISTORY)?;
    if !c.valid() || !p.valid() {
        return Err(format!("Invalid or unsupported data: {}", dir.display()));
    }
    Ok((c, p))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn safe_io() {
        let dir = tempfile::tempdir().unwrap();
        let dir = dir.path();
        let (c, p) = read(dir).unwrap();
        save(dir, CONFIG, &c).unwrap();
        save(dir, HISTORY, &p).unwrap();
        assert!(read(dir).is_ok());
        fs::write(dir.join(HISTORY), r#"{"version":3,"buckets":{}}"#).unwrap();
        assert!(read(dir).is_err());
    }
}
