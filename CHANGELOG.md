# Changelog

All notable changes to this project will be documented in this file.

The format is inspired by Keep a Changelog and follows semantic-style versioning.

## [2.0.0] - 2026-12-31

- Rebuilt the Windows x64 app in Rust with a Tauri and Svelte settings window. Closing the window keeps the brightness engine running in the tray.
- Added independent per-display control, hardware-based display matching and 3-, 5- or 10-point calibration. Set the dark and light endpoints first, then fine-tune the interpolated suggestions.
- Added center-weighted screen sampling, time-aware brightness curves, low power mode and optional ambient light adjustment.
- Integrated per-app learning into the preference curve. A matching app contributes 30% of the correction. Manual changes hold for 20 seconds; calibration and limit edits do not train the model.
- Added per-app pause rules, optional idle dimming, startup in the tray, and English and Simplified Chinese settings.
- Moved settings and learned preferences to `%LOCALAPPDATA%\com.dynamicbrightness.desktop`. On first use, compatible `config.json` and `brightness_profile_v2.json` files beside the EXE can be imported without modifying the originals.

Version 2 is the only maintained release line. Earlier releases remain available for existing users.

## [1.1.0] - 2026-06-02

### Added

- Added optional brightness preference learning that remembers user adjustments by monitor, hour, and screen-content brightness bucket
- Added per-bucket learning limits: up to two `min_brightness` samples and two `max_brightness` samples are kept and averaged
- Added a `Learn My Brightness Preference` switch, sample status, and reset action in the main UI
- Added update checks through GitHub Releases with an `Updates` button, startup reminder, release notes dialog, and one-click exe download

### Changed

- Increased learned preference adjustment range to `+/-35%` so hour-based brightness habits can have a stronger effect
- Low Power Mode now forces a screen-content refresh every 3 checks by default instead of every 10 checks
- Moved the learning controls above Low Power Mode and the support link
- Increased the default window height so the learning controls are visible by default

### Fixed

- Fixed slider dragging creating many learning samples by recording only when the Min/Max brightness slider is released
- Fixed unbounded learning profile growth within a single bucket

## [1.0.0] - 2026-05-15

### Added

- Dynamic brightness control based on sampled screen content brightness
- `customtkinter` desktop UI with live status indicators
- Adjustable minimum brightness, maximum brightness, sensitivity, threshold, and update interval
- Multi-monitor selection for brightness analysis
- Configuration persistence via `config.json`
- System tray support with minimize-to-tray behavior
- One-file Windows packaging workflow via `PyInstaller`
- Formal application icon set for window, tray, and packaged executable

### Changed

- Replaced the original `numpy`-based brightness sampling path with a pure Python sparse sampling implementation
- Reduced packaged executable size by excluding unnecessary `numpy` dependencies
- Standardized the build flow to always use `.venv`
- Upgraded project documentation to GitHub release quality

### Fixed

- Fixed slow shutdown behavior when stopping the background brightness thread
- Fixed packaging issues caused by building with the wrong Python environment
- Fixed tray icon fallback behavior when window close triggers background mode
- Fixed one-file resource loading for icon assets
