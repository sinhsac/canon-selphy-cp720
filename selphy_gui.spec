# -*- mode: python ; coding: utf-8 -*-
"""Cấu hình PyInstaller: đóng gói thành MỘT file SelphyCP720.exe chạy ngay,
người dùng cuối không cần cài Python.

Build:
    pyinstaller --clean --noconfirm selphy_gui.spec
"""

import os

from PyInstaller.utils.hooks import collect_data_files

# customtkinter nạp theme + font từ file JSON/asset lúc chạy, không phải
# import bình thường -> PyInstaller không tự thấy, phải khai báo thủ công.
datas = collect_data_files("customtkinter")

icon_path = os.path.join("assets", "icon.ico")
if not os.path.exists(icon_path):
    icon_path = None  # thiếu icon thì vẫn build được, chỉ là dùng icon mặc định

a = Analysis(
    ["selphy_gui.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "PIL._tkinter_finder",  # cầu nối Pillow <-> Tk, hay bị bỏ sót
        "piexif",
    ],
    hookspath=[],
    runtime_hooks=[],
    # Bỏ những gói nặng không dùng để exe không phình lên vài trăm MB
    excludes=[
        "numpy", "scipy", "pandas", "matplotlib",
        "PyQt5", "PyQt6", "PySide2", "PySide6",
        "pytest", "unittest", "pydoc_data",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SelphyCP720",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,      # app GUI: không hiện cửa sổ console đen
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path,
)
