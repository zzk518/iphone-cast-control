from pathlib import Path


ROOT = Path(SPECPATH).parent
PC_DIR = ROOT / "pc"

a = Analysis(
    [str(PC_DIR / "flash_helper.py")],
    pathex=[str(PC_DIR)],
    binaries=[],
    datas=[],
    hiddenimports=["serial.tools.list_ports", "serial.tools.list_ports_windows"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ESP32Flasher",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
