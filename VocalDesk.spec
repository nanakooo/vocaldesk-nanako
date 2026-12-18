# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。用法：pyinstaller --noconfirm --clean VocalDesk.spec"""
import os
from pathlib import Path
import shutil
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "vocaldesk" / "style.qss"), "vocaldesk"),
    (str(ROOT / "vocaldesk" / "summer.json"), "vocaldesk"),
]
binaries = []

# 随程序分发 VC++ 运行库，目标机器无需安装 VC++ Redistributable。
RUNTIME_DLLS = ("MSVCP140.dll", "MSVCP140_1.dll", "MSVCP140_2.dll",
                "VCRUNTIME140.dll", "VCRUNTIME140_1.dll")
if sys.platform == "win32":
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for dll in RUNTIME_DLLS:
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
    "vocaldesk.editor",
    "vocaldesk.finish",
    "vocaldesk.infer_child",
    "vocaldesk.live",
    "vocaldesk.reference",
    "vocaldesk.roll",
    "vocaldesk.score",
    "vocaldesk.visual_audio",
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

# PyQt6 的 Qt6/bin 自带旧版 VC++ 运行库（14.26），而 PyInstaller 会把该目录加入 DLL 搜索路径，
# 导致推理子进程加载到旧版 MSVCP140 后 onnxruntime 初始化失败。统一替换为新版运行库。
if sys.platform == "win32":
    qt_bin = Path(DISTPATH) / "VocalDesk" / "_internal" / "PyQt6" / "Qt6" / "bin"
    if qt_bin.is_dir():
        for dll in RUNTIME_DLLS:
            src, dst = system32 / dll, qt_bin / dll
            if dst.exists() and src.is_file():
                shutil.copy2(src, dst)
