"""独立检测环境，不读取用户视频。--fetch-model 下载缺失的权重，--smoke 真实推理。"""
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import traceback
from importlib.metadata import PackageNotFoundError,version


def windows_info():
    if os.name != "nt":
        return
    import ctypes
    print("VC++ 运行库检测（DLL 可加载不代表版本一定足够）")
    for name in ["vcruntime140.dll","vcruntime140_1.dll","msvcp140.dll"]:
        try:
            ctypes.WinDLL(name, winmode=0x800)
            print(name,"OK")
        except OSError as exc:
            print(name,"不可用",exc)
    print("微软官方下载 https://aka.ms/vc14/vc_redist.x64.exe")


def main():
    print("VocalDesk | Windows DLL 修复版")
    print(f"{platform.system()} {platform.release()} / {platform.machine()}")
    print(f"Python {sys.version.split()[0]} / {8*struct.calcsize('P')} bit / venv={sys.prefix!=sys.base_prefix}")
    if sys.version_info[:2] not in ((3,11),(3,12)) or struct.calcsize("P")!=8:
        raise RuntimeError("请使用 64 位 Python 3.11 或 3.12")
    windows_info()
    for pkg in ("PyQt6","PyQt6-Qt6","numpy","scipy","soundfile","onnxruntime",
                "onnxruntime-gpu","onnxruntime-directml","openvino","static-ffmpeg"):
        try:
            print(pkg,version(pkg))
        except PackageNotFoundError:
            if pkg in {"openvino","onnxruntime"}:
                print(pkg,"未安装")
    from vocaldesk import engine, media, separate
    from vocaldesk.settings import ROOT,HOME,MODEL
    import numpy as np
    ok=[]
    for key,name in engine.NAMES.items():
        try:
            with engine.Engine(None,mode=key):
                print(name,"独立进程加载成功")
            ok.append(key)
        except engine.EngineError as exc:
            print(name,"不可用",str(exc).splitlines()[-1])
    if not ok:
        raise RuntimeError("两个推理引擎均无法启动。请先安装/修复 Microsoft Visual C++ x64，再运行 repair.bat")
    from PyQt6 import QtMultimedia, QtWidgets
    print("Qt 导入成功")
    print("检查 FFmpeg 与 FFprobe（首次运行由 static-ffmpeg 下载，约 190 MB）")
    for tool in ("ffmpeg","ffprobe"):
        result = subprocess.check_output([media.binary(tool),"-version"],timeout=15,creationflags=media.FLAGS)
        print(result.decode("utf8","replace").splitlines()[0])
    available = any(p.is_file() for p in (ROOT/"models"/MODEL,HOME/"models"/MODEL))
    if "--fetch-model" in sys.argv or available:
        model = separate.ensure_model(lambda pct,msg: print(msg) if int(pct)%2==0 else None)
        print("模型 SHA-256 校验通过")
        if "--smoke" in sys.argv:
            def status(pct,msg):
                print(msg)
            with separate.MDX(model, status) as net:
                t=np.arange(separate.LENGTH)/44100
                s=.18*np.sin(2*np.pi*220*t+3*np.sin(24*t))
                x=np.column_stack((s,.9*s)).astype("f")
                y=net(x)
                if not np.isfinite(y).all() or y.shape!=x.shape or not np.any(y):
                    raise RuntimeError("模型推理返回异常数据")
                print("真实模型推理通过",engine.NAMES[net.session.key])
    else:
        print("未发现本地权重，未测试推理。首次处理会自动下载。")
    print("检查通过")


if __name__=="__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
