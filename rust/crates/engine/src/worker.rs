use super::*;
use brightness_core::{ramp, Scene};
use std::time::Instant;

fn mode(c: &Settings, id: u16, app: &str, cal: bool, seconds: u32) -> &'static str {
    if cal {
        return "calibration";
    }
    if !c.enabled || (!c.multi_monitor && id != c.monitor_index) {
        return "off";
    }
    if c.paused_apps.iter().any(|a| a == app) {
        return "paused";
    }
    if c.idle_enabled && seconds >= c.idle_minutes as u32 * 60 {
        return "idle";
    }
    "auto"
}

pub(super) fn run(engine: Engine, id: u16, screen: Display, generation: u64) {
    let mut monitor = None;
    let mut capture = None;
    let mut scene = Scene::default();
    let mut foreground = Default::default();
    let mut next_sample = Instant::now();
    let mut idle_start = None;
    let mut previous = String::new();
    let mut hold = Instant::now();
    let mut choice: Option<(Instant, Input, u8)> = None;
    let mut active = false;
    let mut target = None;
    let mut level = None;
    let mut stalled = 0;
    let mut last_write = None;
    let mut retry = Instant::now();
    let mut revision = 0;
    let mut previous_app = String::new();
    loop {
        thread::sleep(Duration::from_millis(100));
        let (c, lux, cal, manual, rev, restore) = {
            let mut d = engine.0.lock().unwrap();
            if d.generation != generation {
                return;
            }
            let s = d.status.get_mut(&id).unwrap();
            let (cal, manual, rev, restore) = (
                s.calibration.is_some(),
                s.pending.take(),
                s.revision,
                std::mem::take(&mut s.restoring),
            );
            (d.settings.clone(), d.lux, cal, manual, rev, restore)
        };
        let now = Instant::now();
        if let Some(app) = win::foreground() {
            foreground = app
        }
        let app = screen.active(&foreground);
        if previous_app != app && (c.enabled || c.monitor_index == id) {
            next_sample = now;
            previous_app = app.clone();
        }
        let state = mode(
            &c,
            id,
            &app,
            cal,
            if c.idle_enabled { win::idle() } else { 0 },
        );
        let changed = previous != state || rev != revision;
        if changed {
            active = false;
            target = None;
            next_sample = now;
            choice = None;
            retry = now;
            last_write = None;
            stalled = 0;
            if previous != state {
                scene = Scene::default();
                level = None;
                hold = now;
            }
            previous = state.into();
            revision = rev;
        }
        if now < next_sample
            && !active
            && manual.is_none()
            && choice.as_ref().is_none_or(|(t, _, _)| now < *t)
        {
            continue;
        }
        if state != "idle" {
            idle_start = None
        }
        let (speed, ms) = match c.speed.as_str() {
            "Fast" => (2., 400),
            "Smooth" => (0.2, 900),
            _ => (0.5, 700),
        };
        let sample = now >= next_sample;
        if sample {
            next_sample = now
                + Duration::from_millis(match state {
                    "calibration" => 250,
                    "auto" => {
                        if c.low_power_mode && !scene.pending() {
                            ms * 3
                        } else {
                            ms
                        }
                    }
                    _ => 2000,
                });
            if matches!(state, "auto" | "calibration") {
                let frame = capture
                    .get_or_insert_with(|| win::Capture::new(&screen))
                    .sample(c.low_power_mode && !cal);
                level = frame.map(|x| if cal { x } else { scene.observe(x) });
                if scene.pending() && !cal {
                    next_sample = now + Duration::from_millis(ms);
                }
            } else {
                capture = None;
                level = None
            }
        }
        if monitor.is_none() {
            monitor = screen.open()
        }
        let actual = monitor.as_mut().and_then(|m| m.read());
        let mut err = String::new();
        let [lo, hi] = c.limits(id);
        let mut write = None;
        active = false;
        if let Some(v) = actual {
            if last_write == Some(v) {
                stalled += 1
            } else {
                stalled = 0
            }
            if stalled >= 2 {
                retry = now + Duration::from_secs(8);
                last_write = None
            }
            if let Some((at, input, wanted)) = &choice {
                if now >= *at {
                    if v == *wanted && state == "auto" && c.preference_learning {
                        let mut d = engine.0.lock().unwrap();
                        if d.generation != generation {
                            return;
                        }
                        if d.status[&id].revision == rev {
                            let mut p = d.profile.clone();
                            p.record(input, v as f64);
                            match save(&d.dir, HISTORY, &p) {
                                Ok(()) => d.profile = p,
                                Err(e) => d.error = e,
                            }
                        }
                    }
                    choice = None;
                }
            }
            if let Some(wanted) = manual {
                write = Some(wanted);
                target = Some(wanted as f64);
                hold = now + Duration::from_secs(20);
                if !restore && state == "auto" && c.preference_learning && !scene.pending() {
                    if let Some(x) = level {
                        choice = Some((
                            now + Duration::from_millis(1200),
                            Input {
                                time: Local::now().naive_local(),
                                slot: id,
                                app: app.clone(),
                                level: x,
                                lux,
                            },
                            wanted,
                        ))
                    }
                }
            } else if state == "idle" || state == "auto" && now >= hold {
                if state == "idle" {
                    let start = *idle_start.get_or_insert(v as f64);
                    target = Some(
                        start.min((start * (1. - c.idle_percent as f64 / 100.)).clamp(lo, hi)),
                    );
                } else if sample || target.is_none() {
                    target = level.filter(|_| !scene.pending()).map(|x| {
                        let i = Input {
                            slot: id,
                            level: x,
                            time: Local::now().naive_local(),
                            lux,
                            app: app.clone(),
                        };
                        predict(&c, &engine.0.lock().unwrap().profile, &i).1
                    });
                }
                if let Some(t) = target {
                    let span = c
                        .calibrations
                        .get(&id)
                        .map_or((c.max_brightness - c.min_brightness).abs(), |curve| {
                            let [a, b] = curve.limits();
                            b - a
                        })
                        .min(hi - lo);
                    let next = ramp(
                        v,
                        t,
                        speed,
                        span,
                        last_write.is_some() || state == "idle" || !(lo..=hi).contains(&(v as f64)),
                    );
                    if next != v && now >= retry {
                        write = Some(next)
                    }
                } else if level.is_none() {
                    err = "capture".into()
                }
            }
            last_write = None;
            if let Some(value) = write {
                {
                    let d = engine.0.lock().unwrap();
                    if d.generation != generation {
                        return;
                    }
                    if d.status[&id].revision != rev {
                        continue;
                    }
                }
                if monitor.as_ref().unwrap().set(value) {
                    active = manual.is_none();
                    if active {
                        last_write = Some(v)
                    }
                } else {
                    choice = None;
                    err = "write".into();
                    retry = now + Duration::from_secs(5);
                }
            }
        } else {
            monitor = None;
            choice = None;
            target = None;
            err = "read".into();
            next_sample = now + Duration::from_secs(8);
            capture = None;
        }
        {
            let mut d = engine.0.lock().unwrap();
            if d.generation != generation {
                return;
            }
            let s = d.status.get_mut(&id).unwrap();
            if s.revision != rev {
                continue;
            }
            s.mode = state.into();
            if cal && sample && manual.is_none() {
                s.sample += 1;
            }
            s.actual = actual;
            s.level = level;
            s.target = target;
            s.error = err;
            s.app = app;
        }
        if active {
            thread::sleep(Duration::from_millis(100));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn priority() {
        let c = Settings {
            enabled: true,
            idle_enabled: true,
            paused_apps: vec!["game.exe".into()],
            ..Default::default()
        };
        assert_eq!(mode(&c, 1, "game.exe", false, 600), "paused");
        assert_eq!(mode(&c, 1, "", false, 300), "idle");
        assert_eq!(mode(&c, 1, "", false, 0), "auto");
        assert_eq!(mode(&c, 2, "", false, 0), "off");
        assert_eq!(mode(&c, 2, "game.exe", true, 600), "calibration");
    }
}
