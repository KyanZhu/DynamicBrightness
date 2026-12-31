<p align="center">
  <img src="assets/app_icon.png" width="96" height="96" alt="Dynamic Brightness">
</p>

<h1 align="center">Dynamic Brightness</h1>

<p align="center">Automatic brightness for Windows that adapts to what’s on each screen.</p>

<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

Switch from a dark code editor to a white document and Dynamic Brightness lowers the backlight. Switch back and it gradually brightens the display. With code on one monitor and a document on another, each screen can adjust independently.

[Quick start](#quick-start) · [Calibration](#how-calibration-works) · [Learning](#how-learning-works) · [Settings](#settings) · [Local data](#local-data)

## Quick start

Run the EXE on Windows x64. Dynamic Brightness adjusts the display's hardware brightness directly. Built-in displays need Windows brightness control. External monitors need DDC/CI. If the app can't read an external monitor's brightness, check that DDC/CI is enabled in the monitor's own menu.

1. Open **Brightness** and select a display. **Automatic brightness** is off on first launch.
2. Select **Calibrate** and choose **3, 5 (default) or 10 points**. Set a comfortable backlight for the darkest page, then the brightest. Fine-tune the suggestions for the remaining pages.
3. Save, check **Brightness limits**, then turn on **Automatic brightness**. For multiple monitors, calibrate each one and enable **Advanced > Multiple displays**. Otherwise, only the selected display adjusts.

Closing the window keeps the app running. Click the tray icon to reopen settings or right-click and choose **Quit** to exit.

## How calibration works

Say you prefer **20%** backlight for a dark editor and **6%** for a white document. In the default five-point calibration, the middle page starts at **13%**. Each new suggestion uses the nearest confirmed choices on either side. Going back and changing one updates subsequent suggestions.

The [five-point sequence](shared/calibration.json) is **5% → 95% → 50% → 27.5% → 72.5%**. These numbers describe the content, not the backlight. During calibration you can use the full 0% to 100% slider, subject to hardware limits. When the backlight needs to drop, the app confirms the change before showing the bright page.

Each display has its own calibration curve. You can adjust the minimum and maximum at any time. Choose **Restore calibration** to return to the calibrated limits.

## How learning works

**Preferences > Learn my preferences** is on by default. With automatic brightness enabled, a manual adjustment holds for **20 seconds**. The app records your choice only after the display confirms the new level. It combines quick adjustments into one sample. Calibration and changes to brightness limits do not train the model.

Predictions use your choices on the same display at similar times of day and content levels. When the foreground app has matching history, its preferences contribute 30%. Otherwise, the general prediction applies. You don't need to create app presets.

In **Preferences**, compare the **Base** and **Prediction** curves for the current time. The horizontal axis runs from dark to bright content. The vertical axis shows the backlight level. The gap between the curves shows how much learning changes the target.

## Settings

| Goal | Setting |
| --- | --- |
| Keep brightness steady during playback | Add your player under **Preferences > Pause dimming in**. While it's in the foreground, adjustment and learning pause only on its display. |
| Account for room lighting | **Advanced > Ambient light** is off by default. Use a Windows light sensor or choose **Dim**, **Normal** or **Bright**. No camera is used. |
| Dim the screen when you step away | Enable **Advanced > Dim when idle**. The default is a 40% reduction after 5 minutes. Activity resumes normal adjustment. |
| Change transition speed | Choose **Smooth**, **Balanced** or **Fast** under **Brightness > Response**. |
| Sample less often | Enable **Advanced > Low power mode**. This reduces screen sampling without slowing the steps in a brightness transition. |
| Launch in the tray at sign-in | Enable **Advanced > Start with Windows**. |

Choose System, Simplified Chinese or English under **Advanced > Language**. In **About**, select **Check for updates** to check the latest version or **Downloads** to open GitHub Releases.

## Local data

Settings and learned preferences live in `%LOCALAPPDATA%\com.dynamicbrightness.desktop`:

- `config.json` stores settings, display identifiers and calibration curves.
- `brightness_profile_v2.json` stores brightness preferences. Apps are identified by EXE name, not by path, window title or URL.

**Preferences > Reset** clears learned history across all displays and keeps calibration curves. When upgrading, if neither file exists in the data directory, the app looks for files with the same names beside the EXE and imports them without modifying the originals.

## Development

[2.0.0 · Rust build notes](rust/README.md)

## License

[MIT License](LICENSE)

---

<p align="center">
  <a id="support" href="https://buymeacoffee.com/kyanzhu">Buy Me a Coffee</a>
</p>
