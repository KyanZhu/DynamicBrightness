use brightness_windows::displays;
use windows::Win32::UI::HiDpi::*;
fn main() {
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    }
    let list = displays();
    println!("Displays: {}", list.len());
    for (i, d) in list.iter().enumerate() {
        let v = d.open().and_then(|mut m| m.read());
        println!(
            "{}: identity={}, brightness read={:?}",
            i + 1,
            !d.hardware.is_empty(),
            v
        );
    }
}
