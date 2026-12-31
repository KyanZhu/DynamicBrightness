#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use brightness_engine::{Engine, Settings, Snapshot};
use brightness_windows::Instance;
use std::path::PathBuf;
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Manager, RunEvent, State, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
    WindowEvent,
};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_dialog::DialogExt;

const RELEASES: &str = "https://github.com/KyanZhu/DynamicBrightness/releases";
#[tauri::command]
fn snapshot(engine: State<Engine>, graph: bool, app: AppHandle) -> Snapshot {
    if let Some(probe) = app.try_state::<Probe>() {
        probe.0.store(true, std::sync::atomic::Ordering::Release);
    }
    engine.snapshot(graph)
}
#[tauri::command]
fn configure(
    engine: State<Engine>,
    settings: Settings,
    limits: Option<[f64; 2]>,
    restore: bool,
) -> Result<(), String> {
    engine.configure(settings, limits, restore)
}
#[tauri::command]
fn manual(engine: State<Engine>, id: u16, value: u8) -> Result<(), String> {
    engine.manual(id, value)
}
#[tauri::command]
fn reset(engine: State<Engine>) -> Result<(), String> {
    engine.reset()
}
#[tauri::command]
async fn choose_app(app: AppHandle) -> Option<String> {
    tauri::async_runtime::spawn_blocking(move || {
        let file = app
            .dialog()
            .file()
            .add_filter("Windows", &["exe"])
            .blocking_pick_file()?
            .into_path()
            .ok()?;
        Some(file.file_name()?.to_str()?.to_lowercase())
    })
    .await
    .ok()
    .flatten()
}
#[tauri::command]
fn startup(app: AppHandle, enabled: Option<bool>) -> Result<bool, String> {
    let auto = app.autolaunch();
    if let Some(v) = enabled {
        if v { auto.enable() } else { auto.disable() }.map_err(|e| e.to_string())?
    }
    auto.is_enabled().map_err(|e| e.to_string())
}
#[tauri::command]
fn releases() -> Result<(), String> {
    open::that(RELEASES).map_err(|e| e.to_string())
}
#[tauri::command]
async fn update() -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(|| {
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .timeout_global(Some(std::time::Duration::from_secs(10)))
            .build()
            .into();
        let text = agent
            .get("https://api.github.com/repos/KyanZhu/DynamicBrightness/releases/latest")
            .header("User-Agent", "DynamicBrightness")
            .call()
            .map_err(|e| e.to_string())?
            .body_mut()
            .read_to_string()
            .map_err(|e| e.to_string())?;
        let json: serde_json::Value = serde_json::from_str(&text).map_err(|e| e.to_string())?;
        let tag = json["tag_name"]
            .as_str()
            .ok_or("Missing version")?
            .trim_start_matches('v');
        let v = semver::Version::parse(tag).map_err(|e| e.to_string())?;
        Ok((v > semver::Version::parse(env!("CARGO_PKG_VERSION")).unwrap()).then(|| v.to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}
#[tauri::command]
fn begin(window: WebviewWindow, engine: State<Engine>, id: u16) -> Result<(), String> {
    let [x, y, _, _] = engine.begin(id)?;
    let result = window
        .set_position(tauri::PhysicalPosition::new(x, y))
        .and_then(|_| window.set_fullscreen(true));
    if let Err(e) = result {
        let _ = engine.finish(None);
        return Err(e.to_string());
    }
    Ok(())
}
#[tauri::command]
fn finish(
    window: WebviewWindow,
    engine: State<Engine>,
    points: Option<Vec<[f64; 2]>>,
) -> Result<(), String> {
    let result = engine.finish(points);
    if result.is_ok() || result.as_ref().is_err_and(|e| e == "Display disconnected") {
        window.set_fullscreen(false).map_err(|e| e.to_string())?;
        let _ = window.center();
    }
    result
}
fn show(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    if let Err(e) = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
        .title("Dynamic Brightness")
        .inner_size(780., 570.)
        .min_inner_size(570., 450.)
        .center()
        .build()
    {
        app.dialog().message(e.to_string()).show(|_| {});
    }
}
struct Probe(std::sync::atomic::AtomicBool);
fn smoke(app: AppHandle) {
    use std::{
        sync::atomic::Ordering,
        thread,
        time::{Duration, Instant},
    };
    let wait = |ready: &dyn Fn() -> bool| {
        let start = Instant::now();
        while !ready() {
            if start.elapsed() > Duration::from_secs(12) {
                std::process::exit(2)
            }
            thread::sleep(Duration::from_millis(100));
        }
    };
    for _ in 0..2 {
        app.state::<Probe>().0.store(false, Ordering::Release);
        show(&app);
        wait(&|| app.state::<Probe>().0.load(Ordering::Acquire));
        let Some(window) = app.get_webview_window("main") else {
            std::process::exit(3)
        };
        if window.close().is_err() {
            std::process::exit(4)
        }
        wait(&|| app.get_webview_window("main").is_none());
        thread::sleep(Duration::from_millis(400));
    }
    app.exit(0);
}
fn main() {
    let background = std::env::args().any(|a| a == "--background");
    let probe = std::env::args().any(|a| a == "--smoke-test");
    let temp = probe.then(|| tempfile::tempdir().expect("smoke directory"));
    let testing = temp.as_ref().map(|t| t.path().to_path_buf());

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            if !args.iter().any(|a| a == "--background" || a == "--smoke-test") {
                show(app)
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_autostart::Builder::new().arg("--background").build())
        .invoke_handler(tauri::generate_handler![snapshot,configure,manual,reset,choose_app,startup,begin,finish,update,releases])
        .setup(move |app| {
            let Some(guard) = Instance::acquire() else {
                if probe { std::process::exit(5); }
                app.dialog()
                    .message("Dynamic Brightness is already running. Please quit the other edition first.")
                    .blocking_show();
                std::process::exit(0);
            };
            // Windows releases this shared controller lock on process exit.
            std::mem::forget(guard);
            let dir = testing.unwrap_or(app.path().app_local_data_dir()?);
            let legacy = if probe {None} else {std::env::current_exe()?.parent().map(PathBuf::from)};
            let engine = match Engine::start(dir, legacy.as_deref()) {
                Ok(e) => e,
                Err(e) => {
                    app.dialog().message(e).blocking_show();
                    std::process::exit(1);
                }
            };
            app.manage(engine);
            let open = MenuItem::with_id(app, "open", "Dynamic Brightness", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit / 退出", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &quit])?;
            TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("Dynamic Brightness")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app,event| match event.id.as_ref() {
                    "open" => show(app),
                    "quit" => app.exit(0),
                    _ => {}
                })
                .on_tray_icon_event(|tray,event| {
                    if matches!(event,TrayIconEvent::Click{button:MouseButton::Left,button_state:MouseButtonState::Up,..}){
                        show(tray.app_handle())
                    }
                })
                .build(app)?;
            if probe {
                app.manage(Probe(std::sync::atomic::AtomicBool::new(false)));
                let handle = app.handle().clone();
                std::thread::spawn(move || smoke(handle));
            } else if !background {
                show(app.handle())
            }
            Ok(())
        })
        .on_window_event(|w,event| {
            if matches!(event,WindowEvent::Destroyed){
                let _ = w.state::<Engine>().finish(None);
            }
        })
        .build(tauri::generate_context!())
        .expect("desktop initialization");
    app.run(|_, event| {
        if let RunEvent::ExitRequested {
            code: None, api, ..
        } = event
        {
            api.prevent_exit()
        }
    });
}
