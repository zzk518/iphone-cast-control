"""ESP32-C3 firmware flashing helper for the Windows distribution."""

from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
from pathlib import Path

import serial.tools.list_ports


FLASH_LAYOUT = (
    ("0x0", "bootloader.bin"),
    ("0x8000", "partitions.bin"),
    ("0xe000", "boot_app0.bin"),
    ("0x10000", "application.bin"),
)


def configure_console() -> None:
    """Use UTF-8 for Chinese prompts in the Windows console."""
    if os.name == "nt":
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def application_dir() -> Path:
    """Return the directory containing the installed executable or this script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_resource(relative_path: str) -> Path:
    """Find an external release resource near the executable."""
    candidates = [
        application_dir() / relative_path,
        application_dir().parent / relative_path,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def ranked_ports():
    """Return serial ports ordered by likelihood of being an ESP32-C3."""
    ranked = []
    for port in serial.tools.list_ports.comports():
        haystack = " ".join(
            filter(None, (port.description, port.hwid, port.manufacturer, port.product))
        ).lower()
        score = 0
        if "ch343" in haystack:
            score += 100
        if "1a86" in haystack or "ch34" in haystack:
            score += 80
        if "303a" in haystack or "espressif" in haystack:
            score += 70
        if "cp210" in haystack:
            score += 50
        if "usb serial" in haystack or "usb-serial" in haystack:
            score += 30
        if score:
            ranked.append((score, port.device, port.description or "未知设备"))
    return sorted(ranked, key=lambda item: (-item[0], item[1]))


def choose_port(explicit_port: str | None) -> str:
    if explicit_port:
        return explicit_port
    ports = ranked_ports()
    if not ports:
        raise RuntimeError("未检测到 CH343 或 ESP32 串口。请检查 USB 数据线和驱动。")
    if len(ports) == 1:
        return ports[0][1]

    print("检测到多个可能的烧录串口：")
    for index, (_, device, description) in enumerate(ports, start=1):
        print(f"  {index}. {device}  {description}")
    while True:
        answer = input(f"请选择 [1-{len(ports)}，默认 1]：").strip()
        if not answer:
            return ports[0][1]
        if answer.isdigit() and 1 <= int(answer) <= len(ports):
            return ports[int(answer) - 1][1]
        print("输入无效，请重试。")


def build_command(port: str, baud: int) -> list[str]:
    esptool = find_resource(os.path.join("esptool", "esptool.exe"))
    firmware_dir = application_dir() / "firmware"
    if not firmware_dir.is_dir():
        firmware_dir = application_dir().parent / "firmware"

    missing = [str(esptool)] if not esptool.is_file() else []
    images = []
    for address, filename in FLASH_LAYOUT:
        image = firmware_dir / filename
        if not image.is_file():
            missing.append(str(image))
        images.extend((address, str(image)))
    if missing:
        raise FileNotFoundError("发布包缺少必要文件：\n  " + "\n  ".join(missing))

    return [
        str(esptool),
        "--chip",
        "esp32c3",
        "--port",
        port,
        "--baud",
        str(baud),
        "--before",
        "default_reset",
        "--after",
        "hard_reset",
        "write_flash",
        "-z",
        *images,
    ]


def main() -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="iPhone 投屏控制器 ESP32-C3 烧录助手")
    parser.add_argument("--port", help="手动指定串口，例如 COM5")
    parser.add_argument("--baud", type=int, default=460800, help="烧录波特率")
    parser.add_argument("--yes", action="store_true", help="不等待确认")
    args = parser.parse_args()

    try:
        port = choose_port(args.port)
        command = build_command(port, args.baud)
        print(f"\n将通过 {port} 烧录 ESP32-C3。")
        print("如果自动进入下载模式失败，请按住 BOOT 键后重新插入 USB。")
        if not args.yes:
            input("按 Enter 开始烧录，或关闭窗口取消...")
        completed = subprocess.run(command, check=False)
        if completed.returncode:
            print(f"\n烧录失败（退出码 {completed.returncode}）。")
            return completed.returncode
        print("\n烧录完成。设备将自动重启。")
        return 0
    except (FileNotFoundError, RuntimeError, OSError) as exc:
        print(f"\n错误：{exc}")
        return 1


if __name__ == "__main__":
    exit_code = main()
    if getattr(sys, "frozen", False):
        try:
            input("\n按 Enter 关闭窗口...")
        except EOFError:
            pass
    raise SystemExit(exit_code)
