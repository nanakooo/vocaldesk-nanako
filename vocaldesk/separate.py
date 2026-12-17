"""MDX-Net 双声道推理。时频张量顺序为 L实、L虚、R实、R虚。"""
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from .engine import Engine
from .settings import HOME, MODEL, MODEL_URL, ROOT, SHA256, SR

NFFT, HOP, BINS, FRAMES = 7680, 1024, 3072, 256
LENGTH = HOP * (FRAMES - 1)
MARGIN = 16 * HOP
STRIDE = LENGTH - 2 * MARGIN
FADE = MARGIN // 2


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ensure_model(report):
    """先查本地。下载使用单独的临时文件，校验通过才移入缓存。"""
    target = HOME / "models" / MODEL
    for path in (ROOT / "models" / MODEL, target):
        if path.is_file():
            report(9, "校验本地人声模型")
            if checksum(path) != SHA256:
                raise RuntimeError(f"模型校验失败，请移走损坏文件后重试：{path}")
            return path
    target.parent.mkdir(parents=True, exist_ok=True)
    report(8, "首次下载人声模型 · 约 64 MiB")
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        try:
            with urllib.request.urlopen(MODEL_URL, timeout=25) as response, partial.open("wb") as f:
                while chunk := response.read(256 * 1024):
                    f.write(chunk)
                    if f.tell() > 70_000_000:
                        raise RuntimeError("模型文件大小异常")
                    pct = min(100, int(100 * f.tell() / 66759214))
                    report(8 + pct * .06, f"下载人声模型 · {pct}%")
        except OSError as e:
            raise RuntimeError(f"无法下载模型，请按指南手动放到 {target}。{e}") from e
        if checksum(partial) != SHA256:
            raise RuntimeError("下载内容校验失败，请检查网络或手动下载模型")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return target


class MDX:
    def __init__(self, path, report=None):
        self.window = signal.windows.hann(NFFT, sym=False).astype("f")
        status = (lambda text:report(14,text)) if report else None
        self.session = Engine(path, status)

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.session.close()

    def __call__(self, x):
        # SciPy 的 spectrum 标度除以窗和，模型使用未归一化频谱。
        _, _, z = signal.stft(x.T, SR, self.window, NFFT, NFFT-HOP,
                              boundary="even", padded=False)
        part = z[:, :BINS] * self.window.sum()
        data = np.stack((part.real, part.imag), axis=1).reshape(1, 4, BINS, FRAMES)
        data[:, :, :3] = 0
        raw = self.session(np.ascontiguousarray(data))[0]
        z.fill(0)
        z[:, :BINS] = (raw[::2] + 1j * raw[1::2]) / self.window.sum()
        _, voice = signal.istft(z, SR, self.window, NFFT, NFFT-HOP)
        return voice.T * np.float32(1.021)


def separate(source, vocal, music, model, report):
    """多读上下文并交叉淡化重叠区。残差法使两个 stem 相加还原原轨。"""
    report(14, "加载人声模型 · CPU")
    ramp = np.sin(np.linspace(0, np.pi/2, FADE, dtype="f"))[:, None] ** 2
    previous = None
    with MDX(model,report) as infer, sf.SoundFile(source) as src, \
         sf.SoundFile(vocal, "w", SR, 2, subtype="FLOAT") as v, \
         sf.SoundFile(music, "w", SR, 2, subtype="FLOAT") as m:
        total = len(src)
        count = (total + STRIDE - 1) // STRIDE
        for index, start in enumerate(range(0, total, STRIDE)):
            report(15 + 42 * start / total, f"人声分离 · {index+1} / {count}")
            left = max(0, start - MARGIN)
            src.seek(left)
            offset = left - (start - MARGIN)
            x = np.zeros((LENGTH, 2), dtype="f")
            src.read(out=x[offset:])
            prediction = infer(x)
            if not np.isfinite(prediction).all():
                raise ValueError("人声模型输出异常")
            size = min(STRIDE, total-start)
            chunk = prediction[MARGIN:MARGIN+size].copy()
            if previous is not None:
                n = min(size, FADE)
                chunk[:n] = chunk[:n] * ramp[:n] + previous[:n] * (1-ramp[:n])
            previous = prediction[MARGIN+STRIDE:MARGIN+STRIDE+FADE].copy()
            v.write(chunk)
            m.write(x[MARGIN:MARGIN+size] - chunk)
        report(57, "人声与伴奏分离完成")
