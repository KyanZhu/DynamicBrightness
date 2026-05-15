# Changelog

All notable changes to this project will be documented in this file.

The format is inspired by Keep a Changelog and follows semantic-style versioning.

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
