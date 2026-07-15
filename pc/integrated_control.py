"""在 UxPlay 投屏画面上直接控制 iPhone。

程序会启动/复用 UxPlay，并在视频客户区覆盖透明输入层：
鼠标、滚轮和键盘事件经 COM 串口发给 ESP32-C3，再由 BLE HID 发给 iPhone。
"""

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox

import serial

from trackpad import (
    ARDUINO_KEYS,
    MOD_ALT,
    MOD_CTRL,
    MOD_GUI,
    MOD_SHIFT,
    Link,
    find_esp32_port,
)


TRANSPARENT = "#010203"
PANEL_BG = "#181825"
PANEL_FG = "#cdd6f4"
OK_COLOR = "#a6e3a1"
WARN_COLOR = "#f9e2af"
ERROR_COLOR = "#f38ba8"

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CREATE_NO_WINDOW = 0x08000000

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
)


def window_process_path(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value
    )
    if not process:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(
            process, 0, path, ctypes.byref(size)
        ):
            return path.value
        return ""
    finally:
        kernel32.CloseHandle(process)


def window_title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    if not length:
        return ""
    text = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, text, length + 1)
    return text.value


def client_bounds(hwnd):
    rect = RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    origin = POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    return origin.x, origin.y, width, height


def find_uxplay_window():
    """返回 UxPlay 的可见视频窗口句柄。"""
    matches = []

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        bounds = client_bounds(hwnd)
        if not bounds or bounds[2] < 320 or bounds[3] < 240:
            return True
        path = window_process_path(hwnd).lower()
        title = window_title(hwnd).lower()
        exe = os.path.basename(path)
        is_gstreamer_video = title in {
            "direct3d11 renderer",
            "direct3d12 renderer",
            "opengl renderer",
        }
        if exe == "uxplay.exe" or "uxplay" in title or is_gstreamer_video:
            matches.append((hwnd, bounds[2] * bounds[3]))
        return True

    callback = ENUM_WINDOWS_PROC(visit)
    user32.EnumWindows(callback, 0)
    if not matches:
        return None
    return max(matches, key=lambda item: item[1])[0]


def uxplay_is_running():
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq uxplay.exe"],
        capture_output=True,
        text=True,
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
    )
    return "uxplay.exe" in result.stdout.lower()


def locate_uxplay():
    candidates = [
        shutil.which("uxplay.exe"),
        os.path.join(
            os.environ.get("LOCALAPPDATA", ""),
            "Microsoft",
            "WinGet",
            "Links",
            "uxplay.exe",
        ),
        os.path.join(
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            "uxplay-windows",
            "_internal",
            "bin",
            "uxplay.exe",
        ),
        os.path.join(
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            "uxplay-windows",
            "_internal",
            "bin",
            "uxplay.exe",
        ),
    ]
    return next((path for path in candidates if path and os.path.isfile(path)), None)


class IntegratedControl:
    def __init__(self, link, sensitivity, uxplay_path=None):
        self.link = link
        self.sensitivity = sensitivity
        self.uxplay_path = uxplay_path or locate_uxplay()
        self.uxplay_process = None
        self.target = None
        self.overlay = False
        self.capturing = False
        self.warping = False
        self.pending_dx = 0.0
        self.pending_dy = 0.0
        self.mouse_flush_job = None
        self.center_x = 0
        self.center_y = 0
        self.status_hide_job = None

        self.root = tk.Tk()
        self.root.title("iPhone 投屏控制")
        self.root.geometry("480x190")
        self.root.configure(bg=PANEL_BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.status = tk.Label(
            self.root,
            text="正在启动 AirPlay 接收端…",
            bg=PANEL_BG,
            fg=WARN_COLOR,
            font=("Microsoft YaHei UI", 11),
            justify="center",
            padx=14,
            pady=9,
        )
        self.status.pack(expand=True)

        self.root.bind("<Motion>", self.on_motion)
        self.root.bind("<Button-1>", self.on_left_down)
        self.root.bind("<ButtonRelease-1>", self.on_left_up)
        self.root.bind("<Button-3>", self.on_right_down)
        self.root.bind("<ButtonRelease-3>", self.on_right_up)
        self.root.bind("<MouseWheel>", self.on_wheel)
        self.root.bind("<KeyPress>", self.on_key_down)
        self.root.bind("<KeyRelease>", self.on_key_up)

        self.ensure_uxplay()
        self.root.after(200, self.follow_uxplay)
        self.root.after(1000, self.update_connection)

    def ensure_uxplay(self):
        if uxplay_is_running():
            self.status.config(
                text="UxPlay 已运行\n请在 iPhone 开启“屏幕镜像”",
                fg=OK_COLOR,
            )
            return
        if not self.uxplay_path:
            self.status.config(
                text="未找到 UxPlay\n请先安装 uxplay-windows",
                fg=ERROR_COLOR,
            )
            return
        try:
            self.uxplay_process = subprocess.Popen(
                [self.uxplay_path],
                cwd=os.path.dirname(self.uxplay_path),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
            self.status.config(
                text="UxPlay 已启动\n请在 iPhone 开启“屏幕镜像”",
                fg=OK_COLOR,
            )
        except OSError as exc:
            self.status.config(text=f"UxPlay 启动失败\n{exc}", fg=ERROR_COLOR)

    def enter_overlay(self):
        self.overlay = True
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        # Windows 会让透明色像素参与穿透命中测试，导致点击落到
        # Direct3D renderer。使用近乎透明的整体 Alpha，画面仍清晰，
        # 但窗口可以可靠接收鼠标和键盘事件。
        try:
            self.root.wm_attributes("-transparentcolor", "")
        except tk.TclError:
            pass
        self.root.attributes("-alpha", 0.02)
        self.root.configure(bg="#000000", cursor="crosshair")
        self.status.pack_forget()
        self.status.configure(
            bg=PANEL_BG,
            fg=OK_COLOR,
            text="点击画面开始控制 · Esc 释放 · F12 退出",
            font=("Microsoft YaHei UI", 9),
            padx=9,
            pady=5,
        )
        self.status.place(x=10, y=10)
        self.root.deiconify()

    def leave_overlay(self):
        if self.capturing:
            self.stop_capture()
        self.overlay = False
        self.target = None
        self.root.overrideredirect(False)
        self.root.attributes("-topmost", False)
        self.root.attributes("-alpha", 1.0)
        try:
            self.root.wm_attributes("-transparentcolor", "")
        except tk.TclError:
            pass
        self.root.configure(bg=PANEL_BG, cursor="arrow")
        self.status.place_forget()
        self.status.configure(
            bg=PANEL_BG,
            fg=WARN_COLOR,
            text="等待 UxPlay 投屏画面…\n请在 iPhone 打开“屏幕镜像”",
            font=("Microsoft YaHei UI", 11),
            padx=14,
            pady=9,
        )
        self.status.pack(expand=True)
        self.root.geometry("480x190")

    def follow_uxplay(self):
        found = find_uxplay_window()
        if found:
            self.target = found
            if not self.overlay:
                self.enter_overlay()
            bounds = client_bounds(found)
            if bounds:
                x, y, width, height = bounds
                self.root.geometry(f"{width}x{height}+{x}+{y}")
                self.center_x = x + width // 2
                self.center_y = y + height // 2
        elif self.overlay:
            self.leave_overlay()
        self.root.after(100, self.follow_uxplay)

    def show_status(self, text, color=OK_COLOR, auto_hide=False):
        if not self.overlay:
            return
        if self.status_hide_job:
            self.root.after_cancel(self.status_hide_job)
            self.status_hide_job = None
        self.status.config(text=text, fg=color)
        self.status.place(x=10, y=10)
        if auto_hide:
            self.status_hide_job = self.root.after(2200, self.status.place_forget)

    def update_connection(self):
        try:
            connected = self.link.ping()
            if self.overlay and not self.capturing:
                if connected:
                    self.show_status("点击画面开始控制 · Esc 释放 · F12 退出")
                else:
                    self.show_status("等待 iPhone 蓝牙连接…", WARN_COLOR)
        except serial.SerialException:
            self.show_status("ESP32 串口已断开", ERROR_COLOR)
        self.root.after(2000, self.update_connection)

    def start_capture(self):
        if not self.overlay:
            return
        self.capturing = True
        self.root.focus_force()
        self.root.configure(cursor="none")
        self.status.configure(cursor="none")
        self.show_status("控制中 · Esc 释放鼠标", auto_hide=True)
        self.recenter()

    def stop_capture(self):
        if self.mouse_flush_job:
            self.root.after_cancel(self.mouse_flush_job)
            self.mouse_flush_job = None
        dx, dy = int(self.pending_dx), int(self.pending_dy)
        self.pending_dx = self.pending_dy = 0.0
        if dx or dy:
            self.link.move(dx, dy)
        self.link.button(0x01, False)
        self.link.button(0x02, False)
        self.link.key(0, 0, False)
        self.capturing = False
        self.root.configure(cursor="crosshair")
        self.status.configure(cursor="arrow")
        self.show_status("已释放 · 点击画面继续控制", WARN_COLOR)

    def recenter(self):
        self.warping = True
        user32.SetCursorPos(self.center_x, self.center_y)
        self.root.after(2, self.clear_warp)

    def clear_warp(self):
        self.warping = False

    def on_motion(self, event):
        if not self.capturing or self.warping:
            return
        dx = (event.x_root - self.center_x) * self.sensitivity
        dy = (event.y_root - self.center_y) * self.sensitivity
        if dx or dy:
            self.pending_dx += dx
            self.pending_dy += dy
            if not self.mouse_flush_job:
                # 合并高频 Motion 事件，避免串口/BLE 队列积压。
                self.mouse_flush_job = self.root.after(8, self.flush_mouse)
            self.recenter()

    def flush_mouse(self):
        self.mouse_flush_job = None
        if not self.capturing:
            self.pending_dx = self.pending_dy = 0.0
            return
        dx, dy = int(self.pending_dx), int(self.pending_dy)
        self.pending_dx -= dx
        self.pending_dy -= dy
        if dx or dy:
            self.link.move(dx, dy)

    def on_left_down(self, _event):
        if not self.overlay:
            return
        if not self.capturing:
            self.start_capture()
        self.link.button(0x01, True)

    def on_left_up(self, _event):
        if self.capturing:
            self.link.button(0x01, False)

    def on_right_down(self, _event):
        if self.capturing:
            self.link.button(0x02, True)

    def on_right_up(self, _event):
        if self.capturing:
            self.link.button(0x02, False)

    def on_wheel(self, event):
        if self.capturing:
            self.link.wheel(event.delta // 120)

    @staticmethod
    def modifiers_of(event):
        modifiers = 0
        if event.state & 0x0004:
            modifiers |= MOD_CTRL
        if event.state & 0x0001:
            modifiers |= MOD_SHIFT
        if event.state & 0x20000:
            modifiers |= MOD_ALT
        return modifiers

    @staticmethod
    def keycode_of(event):
        if event.keysym in ARDUINO_KEYS:
            return ARDUINO_KEYS[event.keysym]
        if len(event.char) == 1 and 32 <= ord(event.char) < 127:
            return ord(event.char)
        # Windows 中文输入法可能吞掉 char；改用物理虚拟键码，
        # 让字母仍可发送给 iPhone 自己的拼音输入法。
        shift = bool(event.state & 0x0001)
        if 65 <= event.keycode <= 90:
            letter = chr(event.keycode)
            return ord(letter if shift else letter.lower())
        if 48 <= event.keycode <= 57:
            normal = "0123456789"
            shifted = ")!@#$%^&*("
            index = event.keycode - 48
            return ord(shifted[index] if shift else normal[index])
        punctuation = {
            186: (";", ":"),
            187: ("=", "+"),
            188: (",", "<"),
            189: ("-", "_"),
            190: (".", ">"),
            191: ("/", "?"),
            192: ("`", "~"),
            219: ("[", "{"),
            220: ("\\", "|"),
            221: ("]", "}"),
            222: ("'", '"'),
        }
        if event.keycode in punctuation:
            return ord(punctuation[event.keycode][1 if shift else 0])
        return 0

    def on_key_down(self, event):
        if event.keysym == "F12":
            self.close()
            return
        if event.keysym == "Escape":
            if self.capturing:
                self.stop_capture()
            return
        if not self.capturing:
            return
        code = self.keycode_of(event)
        if code:
            self.link.key(self.modifiers_of(event), code, True)

    def on_key_up(self, event):
        if self.capturing and event.keysym not in ("Escape", "F12"):
            self.link.key(0, 0, False)

    def close(self):
        if self.capturing:
            self.stop_capture()
        try:
            self.link.ser.close()
        except serial.SerialException:
            pass
        if self.uxplay_process and self.uxplay_process.poll() is None:
            self.uxplay_process.terminate()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="iPhone 投屏画面直接控制")
    parser.add_argument("--port", help="ESP32 串口，如 COM3；不填则自动检测")
    parser.add_argument(
        "--sensitivity", type=float, default=1.5, help="鼠标灵敏度（默认 1.5）"
    )
    parser.add_argument("--uxplay", help="uxplay.exe 的完整路径")
    args = parser.parse_args()

    port = args.port or find_esp32_port()
    if not port:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "iPhone 投屏控制",
            "未找到 ESP32 串口。\n请连接设备并检查 USB 数据线或 CH343 驱动。",
            parent=root,
        )
        root.destroy()
        sys.exit(1)
    try:
        link = Link(port)
    except serial.SerialException as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("iPhone 投屏控制", f"打开串口失败：\n{exc}", parent=root)
        root.destroy()
        sys.exit(1)

    IntegratedControl(link, args.sensitivity, args.uxplay).run()


if __name__ == "__main__":
    main()
