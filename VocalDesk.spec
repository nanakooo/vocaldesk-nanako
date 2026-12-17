# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。用法：pyinstaller --noconfirm --clean VocalDesk.spec"""
import os
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "vocaldesk" / "style.qss"), "vocaldesk"),
    (str(ROOT / "vocaldesk" / "summer.json"), "vocaldesk"),
]
binaries = []

# 随程序分发 VC++ 运行库，目标机器无需安装 VC++ Redistributable。
if sys.platform == "win32":
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for dll in ("MSVCP140.dll", "MSVCP140_1.dll", "VCRUNTIME140.dll", "VCRUNTIME140_1.dll"):
        path = system32 / dll
        if path.is_file():
            binaries.append((str(path), "."))
        else:
            print(f"WARNING: 未找到 {path}，打包后的程序可能依赖系统 VC++ 运行库")

# OpenVINO 没有内置 hook，需要手动收集二进制、配置文件和隐式导入。
ov_datas, ov_binaries, ov_hidden = collect_all("openvino")
datas += ov_datas
binaries += ov_binaries

hiddenimports = ov_hidden + [
    "vocaldesk",
    "vocaldesk.infer_child",
    "vocaldesk.reference",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VocalDesk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # 保留控制台子系统，推理子进程依赖标准输入输出管道；GUI 启动后自动隐藏窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="VocalDesk",
)
