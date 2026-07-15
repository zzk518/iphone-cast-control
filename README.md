# iPhone 投屏 + 操作 (Windows + ESP32-C3)

在 Windows 上**看到** iPhone 画面(AirPlay 投屏),并用鼠标键盘**操作** iPhone
(ESP32-C3 模拟蓝牙鼠标,配合 iOS 的 AssistiveTouch 光标)。全程无需越狱。

```
┌─────────┐  屏幕镜像(WiFi)   ┌──────────────┐
│ iPhone  │ ───────────────→ │  Windows      │
│         │                   │  · UxPlay 显示 │
│ Assistive│ ←── BLE 蓝牙 ──  │ · integrated_control.py │
│ Touch光标│    ┌─────────┐   │       │        │
└─────────┘    │ ESP32-C3 │←──┴─ USB 串口
               └─────────┘
```

## 一键安装（推荐）

把 `dist/installer/iPhoneCastControl-Setup.exe` 发给朋友即可。安装器包含控制程序、
ESP32-C3 烧录助手和固件；安装结束时可自动安装 UxPlay、Bonjour 并配置防火墙。
首次使用按 `QUICKSTART.md` 完成固件烧录和 iPhone 蓝牙配对。

也可分享免安装包 `dist/iPhoneCastControl-1.0.0-win64.zip`。

从源码重建发布包：

```powershell
.\scripts\build_release.ps1
```

## 目录结构

| 路径 | 说明 |
|------|------|
| `firmware/esp32c3_ble_hid/` | ESP32-C3 固件:串口指令 → BLE 鼠标/键盘 |
| `pc/integrated_control.py` | 覆盖 UxPlay 画面的透明鼠标键盘控制层 |
| `pc/trackpad.py` | 旧版独立虚拟触控板程序 |
| `scripts/build_release.ps1` | 构建 EXE、ZIP 和安装器 |
| `installer/` | Inno Setup 安装包配置 |

---

## 第一步:烧录 ESP32-C3 固件

1. 安装 [Arduino IDE](https://www.arduino.cc/en/software),在 **文件 → 首选项 → 附加开发板管理器网址** 填入:
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
   然后在 **开发板管理器** 搜索安装 `esp32 by Espressif`。
2. 在库管理器安装 **NimBLE-Arduino 2.x**。固件已内置 HID 描述符和
   串口桥接实现，不再依赖经过修改的第三方 HID 组合库。
3. 合宙经典版开发板选择 **AirM2M CORE ESP32C3**，USB CDC 保持 Disabled（串口由 CH343 提供）。
4. 打开 `firmware/esp32c3_ble_hid/esp32c3_ble_hid.ino`,连接开发板,点烧录。
   如果烧录失败,按住板上 **BOOT** 键再插 USB 进入下载模式。

## 第二步:iPhone 配对蓝牙鼠标

1. iPhone:**设置 → 辅助功能 → 触控 → AssistiveTouch → 打开**。
2. 同一页面往下:**设备 → 蓝牙设备**,找到 ESP32 设备并配对。
3. 配对成功后屏幕上会出现一个**圆形光标**,这就是我们要控制的"鼠标"。
4. 建议顺手调整:
   - AssistiveTouch 页面 → **跟踪灵敏度** 调高;
   - **设置 → 显示与亮度 → 自动锁定 → 永不**(投屏时防止锁屏)。

## 第三步:Windows 投屏(AirPlay 接收端)

推荐 [UxPlay](https://github.com/FDH2/UxPlay)(开源免费):

1. 先安装 [Apple Bonjour](https://support.apple.com/kb/DL999)(或装 iTunes 自带),UxPlay 依赖它做设备发现。
2. 按 UxPlay 的 [Windows 说明](https://github.com/FDH2/UxPlay#windows) 获取程序(可用 MSYS2 构建,或下载社区打包的 exe)。
3. 运行 `uxplay`,然后 iPhone 下拉控制中心 → **屏幕镜像** → 选择 UxPlay,画面就出现在 Windows 上。

> 前提:iPhone 必须连接 WiFi；电脑可以使用同一路由器的有线网络。
> 两者必须在同一局域网，且未启用访客网络/AP 隔离。如果嫌 UxPlay 配置麻烦,
> 也可以用 5KPlayer、AirServer 等现成软件,投屏部分和本项目相互独立。

## 第四步:运行投屏控制一体化程序

```powershell
cd pc
py -m pip install -r requirements.txt
py integrated_control.py --port COM3
```

- 程序自动启动或复用 UxPlay，并跟随其视频窗口。
- UxPlay 出现投屏画面后，程序会在画面上覆盖透明输入层。
- **直接点击投屏画面**开始控制鼠标和键盘。
- **Esc** 释放鼠标，**F12** 退出一体化程序。
- 灵敏度可调:`py integrated_control.py --port COM3 --sensitivity 2.0`

## 使用技巧与已知限制

- 光标点按 = 触摸屏轻点;**长按左键** = 长按手势;按住左键移动 = 拖动。
- iPhone 上按鼠标**右键**默认呼出 AssistiveTouch 菜单(可在设置里自定义)。
- 回主屏幕:AssistiveTouch 菜单 → 主屏幕,或在设置里把中键映射为 Home。
- **做不到的事**:多点触控(捏合缩放)、绝对坐标定位(光标是相对移动的,像触控板)。
- 键盘输入支持英文/数字/常用控制键;中文输入建议用 iPhone 自带听写或手动输入。

## 串口协议(固件 ↔ PC)

帧格式:`0xAB + 类型 + 载荷 + 校验(载荷异或)`,波特率 115200。

| 类型 | 含义 | 载荷 |
|------|------|------|
| 0x01 | 鼠标移动 | int8 dx, int8 dy |
| 0x02 | 鼠标按键 | buttons(bit0左/bit1右/bit2中), press(1/0) |
| 0x03 | 滚轮 | int8 wheel |
| 0x04 | 键盘 | modifiers, keycode(Arduino键码), press(1/0) |
| 0x05 | 心跳 | 无,回复 `OK <0/1>` 表示 iPhone 蓝牙是否已连 |
