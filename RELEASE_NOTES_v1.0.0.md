# Dynamic Brightness v1.0.0

首个可发布版本。

## Highlights

- 基于屏幕内容亮度进行动态调光
- 支持多显示器亮度分析选择
- 支持托盘常驻运行
- 支持参数持久化
- 提供单文件 Windows 可执行版本
- 引入正式应用图标与更完整的发布文档

## Included

- `dist/DynamicBrightness.exe`
- `dist/config.json`

## Notes

- 当前版本主要面向 Windows
- `config.json` 与 `exe` 放在同一目录下
- 关闭主窗口后程序会最小化到托盘，不会立即退出
- 若要彻底退出，请使用托盘菜单中的 `Quit`

## Packaging

- Build environment: project `.venv`
- Packaging tool: `PyInstaller`
- Output type: one-file executable
- Unused `numpy` dependency excluded from packaged artifact

## Known Limitations

- macOS is not yet supported in the current build
- External monitor brightness behavior depends on hardware / DDC support
- Current logic selects one monitor for content analysis rather than independently modeling every display
