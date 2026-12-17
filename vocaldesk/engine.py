"""与隔离的 CPU 推理进程通信。每个任务只加载一次模型。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

import numpy as np

CHILD = Path(__file__).with_name("infer_child.py").resolve()
NAMES = {"ort":"ONNX Runtime", "openvino":"OpenVINO"}
SHAPE = (1,4,3072,256)
SIZE = int(np.prod(SHAPE))*4
WINDOWS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class EngineError(RuntimeError):
    pass


class Process:
    def __init__(self, name, path):
        if getattr(sys, "frozen", False):
            # 打包后的 exe 没有独立解释器，用 --infer-child 参数复用自身进程入口。
            command = [sys.executable, "--infer-child", name]
        else:
            command = [sys.executable, "-I", str(CHILD), name]
        if path is not None:
            command.append(str(Path(path).resolve()))
        self.log = tempfile.TemporaryFile()
        self.child = None
        try:
            self.child = subprocess.Popen(command, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=self.log, cwd=CHILD.parent,
                    creationflags=WINDOWS_FLAGS)
            if self.guarded(lambda:self.child.stdout.readline(512)) != b"VD_READY\n":
                raise EngineError(self.details())
        except BaseException:
            self.close()
            raise

    def guarded(self, operation):
        # 限时仅用于本机 CPU 推理，不涉及模型下载或用户操作。
        def stop():
            if self.child.poll() is None:
                self.child.kill()
        timer = threading.Timer(240,stop)
        timer.daemon = True
        timer.start()
        try:
            return operation()
        finally:
            timer.cancel()

    def details(self):
        try:
            code = self.child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.child.kill()
            code = self.child.wait()
        self.log.seek(0)
        msg = self.log.read().decode("utf8","replace").strip()
        return msg[-1800:] or f"推理进程退出，代码 {code} (0x{code & 0xffffffff:08X})"

    def request(self, data):
        def transfer():
            self.child.stdin.write(data.tobytes())
            self.child.stdin.flush()
            return self.child.stdout.read(SIZE)
        try:
            out = self.guarded(transfer)
        except OSError as exc:
            raise EngineError(self.details()) from exc
        if len(out)!=SIZE:
            raise EngineError(self.details())
        return np.frombuffer(out, dtype=np.float32).reshape(SHAPE)

    def close(self):
        p = self.child
        if p is not None:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()
        self.log.close()


class Engine:
    def __init__(self, path, notify=None, mode=None):
        self.path = path
        self.notify = notify or (lambda message:None)
        mode = mode or os.environ.get("VOCALDESK_ENGINE","auto").lower()
        if mode not in ("auto",*NAMES):
            raise ValueError("VOCALDESK_ENGINE 应为 auto、ort 或 openvino")
        self.remaining = list(NAMES) if mode=="auto" else [mode]
        self.errors = []
        self.current = None
        self.start()

    def start(self):
        while self.remaining:
            self.key = self.remaining.pop(0)
            self.notify("加载独立推理引擎 · "+NAMES[self.key])
            try:
                self.current = Process(self.key,self.path)
                return
            except (EngineError,OSError) as exc:
                self.record(exc)
        raise EngineError("人声引擎启动失败。请安装或修复 Microsoft Visual C++ x64 运行库，"
                          "再运行 repair.bat。详细信息见 diagnose.bat 生成的 diagnostic.txt。\n"
                          + "\n".join(self.errors))

    def record(self,exc):
        reason = str(exc)
        self.errors.append(NAMES[self.key]+": "+reason)
        if self.remaining:
            self.notify(f"{NAMES[self.key]} 不可用，正在切换备用引擎")

    def __call__(self, x):
        if x.shape!=SHAPE or x.dtype!=np.float32:
            raise ValueError("模型输入形状或数据类型不匹配")
        while True:
            try:
                return self.current.request(x)
            except EngineError as exc:
                self.close()
                self.record(exc)
                self.start()

    def close(self):
        if self.current is not None:
            self.current.close()
            self.current = None

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()
