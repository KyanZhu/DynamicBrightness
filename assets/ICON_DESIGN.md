# 柔光屏 · Soft Screen

深青色底板上是一台薄荷绿色的显示器。屏幕里的曲线从左下向右上平滑过渡，表现画面明暗变化时的自动调光。

| 用途 | 矢量源文件 | 输出 |
| --- | --- | --- |
| 桌面图标和项目预览 | [app_icon.svg](app_icon.svg) | 1024 × 1024 的 `app_icon.png` |
| Windows 托盘 | [tray_icon.svg](tray_icon.svg) | 256 × 256 的 `tray_icon.png` |
| 窗口标题栏和 EXE | 两个源文件按尺寸分别导出 | `app_icon.ico` |

桌面版使用渐变区分屏幕与边框。小尺寸版用两种纯色，放大显示器轮廓，加粗底座，保留明暗曲线。两个版本都使用透明圆角。

## 重新生成

安装 Node.js 和 Inkscape，确认可以在命令行运行 `inkscape`。在项目根目录执行 `node scripts/build-icons.mjs`，然后重新构建 Windows 应用。

ICO 内的 16、20、24、32 像素图层由托盘版生成，40、48、64、96、128、256 像素图层由桌面版生成。所有尺寸均从矢量源文件直接渲染。
