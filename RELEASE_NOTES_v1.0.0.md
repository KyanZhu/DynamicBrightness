# Dynamic Brightness v1.0.0

The first public release.

## Highlights

- Dynamic brightness adjustment based on screen content brightness
- Monitor selection for multi-display setups
- Minimize-to-tray background operation
- Persistent settings across restarts
- Single-file Windows executable
- Formal app icon and release-ready documentation

## Included

- `dist/DynamicBrightness.exe`
- `dist/config.json`

## Notes

- This version is primarily intended for Windows
- `config.json` is stored in the same directory as the executable
- Closing the main window minimizes the app to the system tray instead of exiting
- To exit fully, use `Quit` from the tray menu

## Packaging

- Build environment: project `.venv`
- Packaging tool: `PyInstaller`
- Output type: one-file executable
- Unused `numpy` dependency excluded from the packaged artifact

## Known Limitations

- macOS is not yet supported in the current build
- External monitor brightness behavior depends on hardware and DDC support
- The current logic analyzes one selected monitor instead of modeling each display independently
