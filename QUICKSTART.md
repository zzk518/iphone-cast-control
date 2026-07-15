# 快速开始（Windows）

## 1. 安装

双击 `iPhoneCastControl-Setup.exe` 完成安装。安装结束页可勾选“安装 Bonjour、UxPlay
并配置防火墙”；此步骤需要管理员权限、网络连接和 Windows `winget`。

安装包不会直接附带 UxPlay 或 Bonjour，依赖脚本会从各自的 winget 软件源安装。
脚本只为 UxPlay 添加 Private/Public 防火墙规则，不会改变当前网络类别。

## 2. 烧录 ESP32-C3

1. 用 USB **数据线**连接 ESP32-C3。
2. 从开始菜单运行“ESP32 固件烧录助手”。
3. 工具会优先自动选择 CH343/ESP32 串口；有多个候选设备时按提示选择。
4. 按 Enter 开始。若无法自动进入下载模式，按住板上的 **BOOT** 键，重新插 USB
   后再试。

## 3. 配对 iPhone

在 iPhone 打开：

`设置 → 辅助功能 → 触控 → AssistiveTouch → 设备 → 蓝牙设备`

选择 ESP32 设备并完成配对，确认屏幕出现圆形 AssistiveTouch 光标。

## 4. 投屏和控制

1. 确保 iPhone 与电脑在同一局域网。
2. 运行“iPhone 投屏控制”。程序会启动已安装的 UxPlay。
3. 在 iPhone 控制中心选择“屏幕镜像”，连接 UxPlay。
4. 点击投屏画面开始控制；按 **Esc** 释放鼠标，按 **F12** 退出。

## 故障排查

- 依赖安装失败：从开始菜单运行“安装或修复投屏依赖”，或以管理员 PowerShell
  执行 `SetupDependencies.ps1 -Repair`。
- 找不到串口：更换 USB 数据线/接口，并在设备管理器确认 CH343 驱动正常。
- iPhone 找不到投屏：确认 Bonjour 服务正在运行，设备位于同一网络，并检查
  Windows 防火墙是否启用了 Private/Public 配置文件中的 UxPlay 规则。
- 程序找不到 UxPlay：重新执行依赖修复脚本。
