<img src="assets/app_icon.png" width="80" alt="柔光屏图标">

# Dynamic Brightness

[English](README.md)

Dynamic Brightness 是一个根据当前屏幕内容自动调节显示器亮度的小工具。

屏幕偏亮时降低亮度，屏幕偏暗时提高亮度。目标很简单：减少手动调节，让日常使用更舒服。

## 截图

<img src="screenshot.png" alt="Dynamic Brightness screenshot" width="400" />

## 功能特性

- 基于屏幕内容的动态亮度调节
- 支持最小/最大亮度、灵敏度、阈值、更新频率
- 支持多显示器
- 支持平滑过渡
- 支持最小化到托盘
- 支持 `config.json` 保存配置
- 提供单文件 Windows 版本

## 使用说明

- 点右上角 × 收到托盘，已启用的调光继续运行。单击托盘图标或选择 Show 恢复窗口，右键选择 Quit 退出。
- 最低亮度设为 0% 允许亮画面降到系统零点。两个滑块都设为 0% 会固定零目标。Actual 显示设备最近的回读值，设备不支持时可能达不到 0%。
- 启用自动调光和 Learn My Brightness Preference 后，按原来的习惯调整 Min / Max。应用记录松手后的选择，临近时间和相似内容会共享偏好。连续微调会合并，手调后 20 秒内优先使用当前设置。
- 配置和偏好保存在程序旁。新版首次保存使用 `brightness_profile_v2.json`，旧版 `brightness_profile.json` 保持原样。Reset 清空新版学习数据。诊断日志位于 `%LOCALAPPDATA%\DynamicBrightness\app.log`。

[重构记录与验收计划](docs/refactor-plan.zh-CN.md)

## 平台支持

- Windows：已完成主要功能验证，推荐使用
- macOS：当前版本暂不支持

## Support

如果这个项目对你有帮助，也欢迎支持：

- ☕ [Buy Me a Coffee](https://buymeacoffee.com/kyanzhu)

<img src="assets/support/donation-qrcodes.jpg" alt="Donation QR codes" width="560" />

## 许可证

本项目采用 `MIT License` 开源发布。

详见 [LICENSE](LICENSE)。
