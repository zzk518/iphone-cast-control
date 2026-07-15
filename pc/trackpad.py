"""
iPhone 虚拟触控板 (Windows 端)
--------------------------------
把这个窗口当成 iPhone 的触控板:
  - 点击窗口内部开始控制(鼠标被捕获,移动/点击/滚轮/键盘都发到 iPhone)
  - 按 Esc 释放鼠标,回到 Windows
  - 左键=轻点, 右键=iPhone 的"更多操作", 滚轮=页面滚动

数据流: 本程序 --USB串口--> ESP32C3 --蓝牙BLE--> iPhone (AssistiveTouch 光标)

用法:
  python trackpad.py            # 自动找 ESP32 串口
  python trackpad.py --port COM5 --sensitivity 1.5
"""

import argparse
import sys
import time
import tkinter as tk

import serial
import serial.tools.list_ports

FRAME_HEAD = 0xAB
TYPE_MOVE = 0x01
TYPE_BUTTON = 0x02
TYPE_WHEEL = 0x03
TYPE_KEY = 0x04
TYPE_PING = 0x05

# Arduino BLE Keyboard 库的特殊键码
ARDUINO_KEYS = {
    "Return": 0xB0, "Escape": 0xB1, "BackSpace": 0xB2, "Tab": 0xB3,
    "space": ord(" "),
    "Up": 0xDA, "Down": 0xD9, "Left": 0xD8, "Right": 0xD7,
    "Delete": 0xD4, "Home": 0xD2, "End": 0xD5,
    "Prior": 0xD3, "Next": 0xD6,  # PageUp / PageDown
}

MOD_CTRL, MOD_SHIFT, MOD_ALT, MOD_GUI = 0x01, 0x02, 0x04, 0x08


def find_esp32_port():
    """按常见 USB 芯片特征自动寻找 ESP32 串口。"""
    candidates = []
    for p in serial.tools.list_ports.comports():
        desc = (p.description or "").lower()
        hwid = (p.hwid or "").lower()
        # ESP32-C3 原生 USB CDC 的 VID 是 303a (Espressif);外挂 CH340/CH343/CP210x 也一并匹配
        if any(k in desc or k in hwid for k in ("303a", "usb serial", "ch34", "cp210", "usb-serial", "jtag", "1a86")):
            candidates.append(p.device)
    return candidates[0] if candidates else None


class Link:
    """串口帧编码与发送。"""

    def __init__(self, port, baud=115200):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = baud
        self.ser.timeout = 0.2
        # CH343 的 DTR/RTS 接到 EN/BOOT；先固定电平，避免打开串口时重启开发板。
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.open()
        time.sleep(0.2)

    def _send(self, ftype, payload=b""):
        checksum = 0
        for b in payload:
            checksum ^= b
        self.ser.write(bytes([FRAME_HEAD, ftype]) + payload + bytes([checksum]))

    @staticmethod
    def _i8(v):
        return max(-127, min(127, int(v))) & 0xFF

    def move(self, dx, dy):
        # 大位移拆成多个 int8 帧
        while dx or dy:
            sx = max(-127, min(127, dx))
            sy = max(-127, min(127, dy))
            self._send(TYPE_MOVE, bytes([sx & 0xFF, sy & 0xFF]))
            dx -= sx
            dy -= sy

    def button(self, buttons, press):
        self._send(TYPE_BUTTON, bytes([buttons, 1 if press else 0]))

    def wheel(self, amount):
        self._send(TYPE_WHEEL, bytes([self._i8(amount)]))

    def key(self, modifiers, keycode, press):
        self._send(TYPE_KEY, bytes([modifiers, keycode, 1 if press else 0]))

    def ping(self):
        self.ser.reset_input_buffer()
        self._send(TYPE_PING)
        line = self.ser.readline().decode(errors="ignore").strip()
        if line.startswith("OK"):
            return line.endswith("1")  # True = iPhone 已连上蓝牙
        return None


class TrackpadApp:
    def __init__(self, link: Link, sensitivity: float):
        self.link = link
        self.sens = sensitivity
        self.capturing = False
        self.last_xy = None

        self.root = tk.Tk()
        self.root.title("iPhone 触控板")
        self.root.geometry("640x420")
        self.root.configure(bg="#1e1e2e")

        self.status = tk.Label(
            self.root, text="", fg="#cdd6f4", bg="#1e1e2e", font=("Microsoft YaHei UI", 11)
        )
        self.status.pack(pady=8)

        self.pad = tk.Frame(self.root, bg="#313244", cursor="hand2")
        self.pad.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.hint = tk.Label(
            self.pad,
            text="点击这里开始控制 iPhone\n\nEsc 退出控制  |  左键=轻点  |  滚轮=滚动",
            fg="#a6adc8", bg="#313244", font=("Microsoft YaHei UI", 12),
        )
        self.hint.place(relx=0.5, rely=0.5, anchor="center")

        self.pad.bind("<Button-1>", self.on_left_down)
        self.pad.bind("<ButtonRelease-1>", self.on_left_up)
        self.pad.bind("<Button-3>", self.on_right_down)
        self.pad.bind("<ButtonRelease-3>", self.on_right_up)
        self.pad.bind("<Motion>", self.on_motion)
        self.pad.bind("<MouseWheel>", self.on_wheel)
        self.root.bind("<KeyPress>", self.on_key_down)
        self.root.bind("<KeyRelease>", self.on_key_up)
        self.hint.bind("<Button-1>", self.on_left_down)

        self.update_status()

    # ---------- 状态 ----------

    def update_status(self):
        try:
            connected = self.link.ping()
        except serial.SerialException:
            self.status.config(text="串口断开,请检查 USB 线", fg="#f38ba8")
            self.root.after(2000, self.update_status)
            return
        if connected:
            txt = "已连接 iPhone" + ("  [控制中,Esc 退出]" if self.capturing else "")
            self.status.config(text=txt, fg="#a6e3a1")
        else:
            self.status.config(
                text="等待 iPhone 蓝牙连接… (设置→辅助功能→触控→AssistiveTouch→设备→ESP32)",
                fg="#f9e2af",
            )
        self.root.after(2000, self.update_status)

    # ---------- 捕获控制 ----------

    def start_capture(self):
        self.capturing = True
        self.hint.place_forget()
        self.pad.config(cursor="none")
        self.center_pointer()

    def stop_capture(self):
        self.capturing = False
        self.pad.config(cursor="hand2")
        self.hint.place(relx=0.5, rely=0.5, anchor="center")

    def center_pointer(self):
        cx = self.pad.winfo_width() // 2
        cy = self.pad.winfo_height() // 2
        self.pad.event_generate("<Motion>", warp=True, x=cx, y=cy)
        self.last_xy = (cx, cy)

    # ---------- 鼠标事件 ----------

    def on_motion(self, e):
        if not self.capturing or self.last_xy is None:
            return
        dx = (e.x - self.last_xy[0]) * self.sens
        dy = (e.y - self.last_xy[1]) * self.sens
        if dx or dy:
            self.link.move(int(dx), int(dy))
        # 指针拉回中心,实现无边界相对移动
        cx = self.pad.winfo_width() // 2
        cy = self.pad.winfo_height() // 2
        if abs(e.x - cx) > 100 or abs(e.y - cy) > 100:
            self.center_pointer()
        else:
            self.last_xy = (e.x, e.y)

    def on_left_down(self, e):
        if not self.capturing:
            self.start_capture()
            return
        self.link.button(0x01, True)

    def on_left_up(self, e):
        if self.capturing:
            self.link.button(0x01, False)

    def on_right_down(self, e):
        if self.capturing:
            self.link.button(0x02, True)

    def on_right_up(self, e):
        if self.capturing:
            self.link.button(0x02, False)

    def on_wheel(self, e):
        if self.capturing:
            self.link.wheel(e.delta // 120)

    # ---------- 键盘事件 ----------

    def modifiers_of(self, e):
        m = 0
        if e.state & 0x0004:
            m |= MOD_CTRL
        if e.state & 0x0001:
            m |= MOD_SHIFT
        if e.state & 0x20000:
            m |= MOD_ALT
        return m

    def keycode_of(self, e):
        if e.keysym in ARDUINO_KEYS:
            return ARDUINO_KEYS[e.keysym]
        if len(e.char) == 1 and 32 <= ord(e.char) < 127:
            return ord(e.char)
        return 0

    def on_key_down(self, e):
        if e.keysym == "Escape":
            if self.capturing:
                self.stop_capture()
            return
        if not self.capturing:
            return
        code = self.keycode_of(e)
        if code:
            self.link.key(self.modifiers_of(e), code, True)

    def on_key_up(self, e):
        if self.capturing and e.keysym != "Escape":
            self.link.key(0, 0, False)  # 固件里是 releaseAll

    def run(self):
        self.root.mainloop()


def main():
    ap = argparse.ArgumentParser(description="iPhone 虚拟触控板")
    ap.add_argument("--port", help="串口号,如 COM5;不填自动检测")
    ap.add_argument("--sensitivity", type=float, default=1.5, help="鼠标灵敏度(默认1.5)")
    args = ap.parse_args()

    port = args.port or find_esp32_port()
    if not port:
        print("未找到 ESP32 串口。请确认已插好 USB 线,或用 --port COM5 手动指定。")
        print("当前可用串口:")
        for p in serial.tools.list_ports.comports():
            print(f"  {p.device}  {p.description}")
        sys.exit(1)

    print(f"使用串口 {port}")
    try:
        link = Link(port)
    except serial.SerialException as e:
        print(f"打开串口失败: {e}")
        sys.exit(1)

    TrackpadApp(link, args.sensitivity).run()


if __name__ == "__main__":
    main()
