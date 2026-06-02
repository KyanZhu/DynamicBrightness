# Dynamic Brightness

[中文说明](README.zh-CN.md)

Dynamic Brightness is a small desktop utility that automatically adjusts monitor brightness based on current screen content.

Bright screens reduce brightness. Dark screens raise it again. The goal is simple: make brightness feel more comfortable without constant manual adjustment.

## Screenshot

<img src="screenshot.png" alt="Dynamic Brightness screenshot" width="400" />

## Features

- Dynamic brightness adjustment based on screen content
- Adjustable min/max brightness, sensitivity, threshold, and update interval
- Multi-monitor support
- Optional brightness preference learning based on 1-hour time buckets
- Per-bucket learning limits: up to two min-brightness and two max-brightness samples
- Low Power Mode with responsive forced refreshes and app-switch refreshes
- Built-in update checks via GitHub Releases, with one-click exe download
- Smooth transitions
- Minimize to tray
- Settings persistence via `config.json` and local preference profile storage
- One-file Windows build

## Platform Support

- Windows: fully tested and recommended
- macOS: not supported in the current version

## Support

If this project helps you, you can support it here:

- ☕ [Buy Me a Coffee](https://buymeacoffee.com/kyanzhu)

<img src="assets/support/donation-qrcodes.jpg" alt="Donation QR codes" width="560" />

## License

This project is released under the `MIT License`.

See [LICENSE](LICENSE).
