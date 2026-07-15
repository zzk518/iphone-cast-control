# 第三方软件声明

本项目不拥有 UxPlay、Apple Bonjour 或 Espressif esptool。各软件的商标、版权及
许可均归其各自权利人所有。

## UxPlay

- 项目：<https://github.com/FDH2/UxPlay>
- Windows winget 包标识：`leapbtw.uxplay`
- 许可证：GNU General Public License v3.0（以项目仓库中的 LICENSE 为准）
- 用途：作为 AirPlay 接收端显示 iPhone 画面

当前发布包**不直接捆绑 UxPlay 二进制**。管理员依赖脚本使用 winget 从该包的
发布来源安装 UxPlay。

## Apple Bonjour

- 产品信息：<https://support.apple.com/kb/DL999>
- Windows winget 包标识：`Apple.Bonjour`
- 许可：Apple 专有软件许可；安装时显示/提供的 Apple 条款适用
- 用途：提供 AirPlay 所需的 mDNS/服务发现

当前发布包**不直接捆绑 Bonjour 二进制**。管理员依赖脚本使用 winget 从 Apple
Bonjour 包来源安装。Bonjour、Apple、AirPlay 和 iPhone 是 Apple Inc. 的商标。

## Espressif esptool

- 项目：<https://github.com/espressif/esptool>
- 许可证：GNU General Public License v2.0 or later（以所分发版本附带的
  LICENSE 为准）
- 用途：将本项目生成的固件镜像写入 ESP32-C3

发布工作流从本机 Arduino ESP32 工具包复制 `esptool.exe`，并将其与烧录助手一同
分发。esptool 的对应源代码、许可证文本和版本信息可从上述项目及所使用的 Arduino
ESP32 工具包获得。本项目未对 esptool 主张所有权。

## PyInstaller

- 项目：<https://pyinstaller.org/> / <https://github.com/pyinstaller/pyinstaller>
- 许可证：GPL v2 or later，附带允许分发所生成应用程序的特殊例外
- 用途：生成本项目的 Windows 可执行文件

请以每个上游项目随具体版本发布的许可证文本为最终依据。
