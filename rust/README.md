# Dynamic Brightness 2.0.0

Windows x64。升级前，请先从托盘退出正在运行的程序。

## 首次运行

配置和偏好保存在 `%LOCALAPPDATA%\com.dynamicbrightness.desktop`。如果该目录中既没有
`config.json` 也没有 `brightness_profile_v2.json`，程序会尝试从 EXE 所在目录导入
同名文件，不修改原文件。
首次运行自动调光关闭，请先核对屏幕与范围，再开启。关闭窗口只销毁 WebView，
托盘左键重开，右键退出。开机自启使用 `--background`。

校准按[目标顺序](../shared/calibration.json)先测暗、亮两端，再按邻近选择插值。
目标百分比指画面内容亮度，不是显示器背光。最终按实测画面亮度排序保存。

## 构建

本地验证环境：Rust 1.101 MSVC、Visual Studio C++ Build Tools、Node 22.14、Edge WebView2。
在本目录运行，每行一条命令：

```powershell
Push-Location frontend
npm ci
npm run build
npm run smoke
Pop-Location
cargo build --release --locked
cargo test --release --workspace --locked
cargo clippy --release --workspace --all-targets --locked -- -D warnings
cargo run --release --locked --example probe
.\target\release\dynamic-brightness.exe --smoke-test
```

前端 smoke 需要已安装 Edge，使用模拟 IPC。EXE smoke 使用临时配置，验证两轮 WebView
创建、IPC 和关闭。probe 只读显示器亮度，不调用写入接口。
在本目录开发时，先在 frontend 下执行 `npm run dev`，另开终端在本目录运行
`cargo run -p dynamic-brightness --no-default-features`。改 Svelte 时只热更新前端。

## 维护边界

- core：时段曲线、3/5/10 点校准（第一页选择，默认 5 点）、中心加权直方图、滤波和渐变。测试使用
  [基准样例](../shared/test_cases/brightness.json)。
- learning：每屏、每小时、每来源最多五个锚点，应用修正固定 30%，总修正上限 35 个百分点。
- windows：DXGI 采样和 GDI 回退、WMI、DDC/CI、EDID、前台应用、系统闲置和环境光。
- engine：按屏工作线程、手动保持、读回确认、档案原子替换。src-tauri 管理托盘、窗口、启动项与 IPC。
- frontend：Svelte 5、TypeScript、Vite、按需加载的 ECharts。

## 后续验证

- 在已知可恢复的显示器上验证真实亮度写入、读回量化、校准取消和接近零的场景。
- 多实体屏热插拔、休眠恢复、混合 DPI、WMI 内屏、环境光传感器与 72 小时驻留资源测试。
- 当前支持手动检查 GitHub 版本、打开下载页面。暂不提供签名自动更新。
- 摄像头不在本版中。共享样例目前覆盖基础目标曲线，更多长序列测试待补充。
