mod capture;
pub use capture::Capture;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::mem::size_of;
use windows::{
    core::{BOOL, PCWSTR, PWSTR},
    Win32::{
        Devices::Display::*,
        Foundation::*,
        Graphics::Gdi::*,
        System::{SystemInformation::GetTickCount, Threading::*},
        UI::{
            Input::KeyboardAndMouse::*, Shell::SHQueryUserNotificationState, WindowsAndMessaging::*,
        },
    },
};
use wmi::{COMLibrary, WMIConnection};
thread_local! {static COM:Option<COMLibrary>=COMLibrary::new().ok();}

pub const LOCK: &str = "Local\\DynamicBrightness.Controller.v2";
pub struct Instance(HANDLE);
impl Instance {
    pub fn acquire() -> Option<Self> {
        unsafe {
            let name: Vec<u16> = LOCK.encode_utf16().chain([0]).collect();
            let h = CreateMutexW(None, false, PCWSTR(name.as_ptr())).ok()?;
            if GetLastError() == ERROR_ALREADY_EXISTS {
                let _ = CloseHandle(h);
                None
            } else {
                Some(Self(h))
            }
        }
    }
}
impl Drop for Instance {
    fn drop(&mut self) {
        unsafe {
            let _ = CloseHandle(self.0);
        }
    }
}
#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Display {
    pub name: String,
    pub bounds: [i32; 4],
    pub path: String,
    pub hardware: String,
    #[serde(skip)]
    instance: String,
    #[serde(skip)]
    handle: usize,
}
fn wide(t: &[u16]) -> String {
    String::from_utf16_lossy(&t[..t.iter().position(|&x| x == 0).unwrap_or(t.len())])
}
fn hash(s: &str) -> String {
    format!("{:x}", Sha256::digest(s.as_bytes()))
}
fn identity(instance: &str) -> String {
    let key = format!(
        r"SYSTEM\CurrentControlSet\Enum\{}\Device Parameters",
        instance
    );
    let Ok(edid) = winreg::RegKey::predef(winreg::enums::HKEY_LOCAL_MACHINE)
        .open_subkey(key)
        .and_then(|k| k.get_raw_value("EDID"))
    else {
        return String::new();
    };
    let bytes = edid.bytes;
    if bytes.len() < 128 {
        return String::new();
    }
    for d in bytes[54..126].as_chunks::<18>().0 {
        if d[..4] == [0, 0, 0, 255] {
            let serial = String::from_utf8_lossy(&d[5..]).trim().to_lowercase();
            if !serial.trim_matches(['0', ' ']).is_empty()
                && !matches!(serial.as_str(), "unknown" | "none" | "n/a")
            {
                return format!(
                    "{}:{}",
                    instance.split('\\').nth(1).unwrap_or_default(),
                    serial
                );
            }
        }
    }
    // Python's SBC identity uses only the 128-byte EDID base block.
    bytes[..128].iter().map(|b| format!("{b:02x}")).collect()
}
unsafe extern "system" fn collect(h: HMONITOR, _: HDC, _: *mut RECT, arg: LPARAM) -> BOOL {
    let mut info = MONITORINFOEXW::default();
    info.monitorInfo.cbSize = size_of::<MONITORINFOEXW>() as u32;
    if GetMonitorInfoW(h, &mut info.monitorInfo).as_bool() {
        let mut d = DISPLAY_DEVICEW {
            cb: size_of::<DISPLAY_DEVICEW>() as u32,
            ..Default::default()
        };
        let dev = PCWSTR(info.szDevice.as_ptr());
        if EnumDisplayDevicesW(dev, 0, &mut d, 1).as_bool() {
            let raw = wide(&d.DeviceID).to_lowercase();
            let r = info.monitorInfo.rcMonitor;
            let instance = raw
                .trim_start_matches(r"\\?\")
                .split('#')
                .take(3)
                .collect::<Vec<_>>()
                .join("\\");
            let id = identity(&instance);
            let name = wide(&d.DeviceString);
            let mut other = DISPLAY_DEVICEW {
                cb: size_of::<DISPLAY_DEVICEW>() as u32,
                ..Default::default()
            };
            if !raw.is_empty() && !EnumDisplayDevicesW(dev, 1, &mut other, 1).as_bool() {
                let list = &mut *(arg.0 as *mut Vec<Display>);
                list.push(Display {
                    name,
                    bounds: [r.left, r.top, r.right, r.bottom],
                    path: format!("path:{}", hash(&format!("{raw}|{id}"))),
                    hardware: if id.is_empty() {
                        String::new()
                    } else {
                        format!("hw:{}", hash(&id))
                    },
                    instance,
                    handle: h.0 as usize,
                });
            }
        }
    }
    BOOL(1)
}
pub fn displays() -> Vec<Display> {
    unsafe {
        let mut list = Vec::<Display>::new();
        if !EnumDisplayMonitors(
            None,
            None,
            Some(collect),
            LPARAM(&mut list as *mut _ as isize),
        )
        .as_bool()
        {
            list.clear()
        }
        list
    }
}
pub fn foreground() -> Option<(String, usize)> {
    unsafe {
        let hwnd = GetForegroundWindow();
        let mut pid = 0;
        GetWindowThreadProcessId(hwnd, Some(&mut pid));
        if pid == std::process::id() {
            return None;
        }
        let mut buf = [0; 32768];
        let mut len = buf.len() as u32;
        let Ok(h) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) else {
            return Some(Default::default());
        };
        let ok =
            QueryFullProcessImageNameW(h, PROCESS_NAME_WIN32, PWSTR(buf.as_mut_ptr()), &mut len)
                .is_ok();
        let _ = CloseHandle(h);
        if !ok {
            return Some(Default::default());
        }
        let app = wide(&buf).rsplit('\\').next().unwrap_or("").to_lowercase();
        Some((
            app,
            MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST).0 as usize,
        ))
    }
}
pub fn idle() -> u32 {
    unsafe {
        let mut t = LASTINPUTINFO {
            cbSize: size_of::<LASTINPUTINFO>() as u32,
            ..Default::default()
        };
        if !GetLastInputInfo(&mut t).as_bool()
            || SHQueryUserNotificationState().is_ok_and(|s| matches!(s.0, 1..=4))
        {
            return 0;
        }
        GetTickCount().wrapping_sub(t.dwTime) / 1000
    }
}
pub fn light() -> Option<f64> {
    let _apartment = COM.with(|c| *c)?;
    let v = windows::Devices::Sensors::LightSensor::GetDefault()
        .ok()?
        .GetCurrentReading()
        .ok()?
        .IlluminanceInLux()
        .ok()?;
    (v.is_finite() && v >= 0.).then_some(v as f64)
}
#[derive(Deserialize)]
#[serde(rename = "WmiMonitorBrightnessMethods")]
struct Methods {
    #[serde(rename = "__PATH")]
    path: String,
    #[serde(rename = "InstanceName")]
    name: String,
}
#[derive(Deserialize)]
struct Reading {
    #[serde(rename = "CurrentBrightness")]
    value: u8,
    #[serde(rename = "InstanceName")]
    name: String,
}
#[derive(Serialize)]
struct Request {
    #[serde(rename = "Timeout")]
    timeout: u32,
    #[serde(rename = "Brightness")]
    brightness: u8,
}

struct Physical(HANDLE);
impl Drop for Physical {
    fn drop(&mut self) {
        unsafe {
            let _ = DestroyPhysicalMonitor(self.0);
        }
    }
}
enum Control {
    Ddc(Physical, u32, u32),
    Panel(WMIConnection, Methods),
}
pub struct Monitor {
    display: Display,
    driver: Control,
}
impl Display {
    pub fn active(&self, app: &(String, usize)) -> String {
        if self.handle == app.1 {
            app.0.clone()
        } else {
            String::new()
        }
    }
    pub fn open(&self) -> Option<Monitor> {
        unsafe {
            if let Some(com) = COM.with(|c| *c) {
                if let Ok(db) = WMIConnection::with_namespace_path(r"ROOT\WMI", com) {
                    if let Ok(mut rows) = db.raw_query::<Methods>(
                        "SELECT * FROM WmiMonitorBrightnessMethods WHERE Active=TRUE",
                    ) {
                        rows.retain(|m| {
                            m.name
                                .to_lowercase()
                                .rsplit_once('_')
                                .is_some_and(|(id, _)| id == self.instance)
                        });
                        if rows.len() == 1 {
                            return Some(Monitor {
                                display: self.clone(),
                                driver: Control::Panel(db, rows.remove(0)),
                            });
                        }
                    }
                }
            }
            let h = HMONITOR(self.handle as _);
            let mut n = 0;
            GetNumberOfPhysicalMonitorsFromHMONITOR(h, &mut n).ok()?;
            if n != 1 {
                return None;
            }
            let mut list = [PHYSICAL_MONITOR::default()];
            GetPhysicalMonitorsFromHMONITOR(h, &mut list).ok()?;
            Some(Monitor {
                display: self.clone(),
                driver: Control::Ddc(Physical(list[0].hPhysicalMonitor), 0, 0),
            })
        }
    }
}
impl Monitor {
    pub fn read(&mut self) -> Option<u8> {
        match &mut self.driver {
            Control::Panel(db, m) => {
                let rows = db
                    .raw_query::<Reading>("SELECT * FROM WmiMonitorBrightness WHERE Active=TRUE")
                    .ok()?;
                rows.into_iter()
                    .find(|r| r.name.eq_ignore_ascii_case(&m.name) && r.value <= 100)
                    .map(|r| r.value)
            }
            Control::Ddc(h, lo, hi) => unsafe {
                let mut v = 0;
                if GetMonitorBrightness(h.0, lo, &mut v, hi) == 0
                    || *hi <= *lo
                    || v < *lo
                    || v > *hi
                {
                    return None;
                }
                Some(((v - *lo) as f64 * 100. / (*hi - *lo) as f64).round() as u8)
            },
        }
    }
    pub fn set(&self, value: u8) -> bool {
        if value > 100 || !displays().contains(&self.display) {
            return false;
        }
        match &self.driver {
            Control::Panel(db, m) => db
                .exec_instance_method::<Methods, ()>(
                    &m.path,
                    "WmiSetBrightness",
                    Request {
                        timeout: 0,
                        brightness: value,
                    },
                )
                .is_ok(),
            Control::Ddc(h, lo, hi) => unsafe {
                hi > lo
                    && SetMonitorBrightness(
                        h.0,
                        *lo + ((*hi - *lo) as f64 * value as f64 / 100.).round() as u32,
                    ) != 0
            },
        }
    }
}
