"""媒体探测、转码进度、时间戳补偿和编码后复检。所有命令使用参数数组。"""
import functools
import json
import os
from pathlib import Path
import shutil
import subprocess
from dataclasses import dataclass
import math
import time

import soundfile as sf

from .settings import FROZEN, HOME, ROOT, SR
from .blocks import analyze
from .dsp import CEILING

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@functools.lru_cache(maxsize=None)
def bundled(tool):
    """项目 bin 与系统 PATH 都没有时，使用 static-ffmpeg 依赖提供的可执行文件。"""
    try:
        from static_ffmpeg import run
    except ImportError:
        return None, "未安装 static-ffmpeg"
    try:
        if FROZEN:
            # 免安装版的程序目录可能不可写，FFmpeg 与锁文件放到用户缓存目录，与模型保持一致。
            home_bin = HOME / "bin"
            home_bin.mkdir(parents=True, exist_ok=True)
            run.LOCK_FILE = str(home_bin / "lock.file")
            folder = str(home_bin / run.get_platform_key())
            ffmpeg, ffprobe = run.get_or_fetch_platform_executables_else_raise(download_dir=folder)
        else:
            ffmpeg, ffprobe = run.get_or_fetch_platform_executables_else_raise()
    except Exception as exc:  # 网络、权限或平台不支持
        return None, f"static-ffmpeg 获取失败：{exc}"
    path = ffmpeg if tool == "ffmpeg" else ffprobe
    if not os.path.isfile(path):
        return None, f"static-ffmpeg 未提供 {tool}"
    return path, ""


def binary(name):
    local = ROOT / "bin" / (name + (".exe" if os.name == "nt" else ""))
    found = str(local) if local.is_file() else shutil.which(name)
    if not found and name in ("ffmpeg", "ffprobe"):
        found, reason = bundled(name)
        if not found:
            hint = ("请联网后重试，或手动将 FFmpeg 与 FFprobe 放到程序目录的 bin 文件夹或加入 PATH。"
                    if FROZEN else
                    "请联网后重试，或执行 pip install -r requirements.txt 安装 static-ffmpeg；"
                    "也可手动将 FFmpeg 与 FFprobe 放到 bin 或加入 PATH。")
            raise FileNotFoundError(f"找不到 {name}。{hint}{reason}")
    if not found:
        raise FileNotFoundError(f"找不到 {name}。请将 FFmpeg 与 FFprobe 放到 bin 或加入 PATH。")
    return found


def number(value, default=0.):
    try:
        v = float(value)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


@dataclass
class Media:
    audio: dict
    video: dict | None
    duration: float
    origin: float

    @property
    def audio_offset(self):
        return number(self.audio.get("start_time"), self.origin) - self.origin

    @property
    def difference(self):
        if not self.video:
            return 0
        return self.audio_offset - (number(self.video.get("start_time"), self.origin)-self.origin)


def probe(path):
    args = [binary("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    result = subprocess.run(args, capture_output=True, timeout=45, creationflags=FLAGS)
    if result.returncode:
        raise RuntimeError("无法读取媒体：" + result.stderr.decode("utf8", "replace")[-900:])
    obj = json.loads(result.stdout)
    streams = obj.get("streams", [])
    audio = [s for s in streams if s["codec_type"] == "audio"]
    video = [s for s in streams if s["codec_type"] == "video"
             and not s.get("disposition", {}).get("attached_pic")]
    if not audio:
        raise ValueError("没有找到音轨，请选择含声音的文件")
    def preferred(seq):
        return max(seq, key=lambda s: s.get("disposition", {}).get("default", 0))
    fmt = obj.get("format", {})
    return Media(preferred(audio), preferred(video) if video else None,
                 number(fmt.get("duration")), number(fmt.get("start_time")))


def ffmpeg(args, folder, report, title, lo, hi, seconds):
    """轮询 FFmpeg 结构化进度，stderr 单独写文件，避免管道阻塞。"""
    progress, errors = folder / "progress.txt", folder / "ffmpeg.log"
    progress.write_text("")
    cmd = [binary("ffmpeg"), "-nostdin", "-y", "-v", "error", "-xerror",
           "-nostats", "-progress", str(progress), *map(str, args)]
    report(lo, title)
    with errors.open("ab") as log:
        process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=log, creationflags=FLAGS)
        try:
            with progress.open("r", encoding="utf8", errors="replace") as reader:
                while process.poll() is None:
                    for line in reader.readlines():
                        if line.startswith("out_time_us=") and seconds > 0:
                            fraction = number(line.split("=", 1)[1]) / 1e6 / seconds
                            report(lo + (hi-lo)*min(.99, max(0, fraction)), title)
                    report(None, None)  # 即使暂无进度也响应取消
                    time.sleep(.1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    if process.returncode:
        with errors.open("rb") as log:
            log.seek(max(0, errors.stat().st_size - 1800))
            raise RuntimeError(f"{title} 失败\n" + log.read().decode("utf8", "replace"))
    report(hi, title)


def extract(source, info, folder, report):
    wav = folder / "01-source.wav"
    ffmpeg(["-i", source, "-map", f"0:{info.audio['index']}", "-vn",
            "-af", f"aresample={SR}:async=1", "-ac", "2", "-ar", SR,
            "-c:a", "pcm_f32le", "-rf64", "auto", wav],
           folder, report, "提取音轨 · 44.1 kHz 立体声", 2, 8, info.duration)
    if not sf.info(wav).frames:
        raise ValueError("音轨没有可解码的采样")
    return wav


def suffix(source, info):
    if not info.video:
        return ".wav"
    ext = source.suffix.lower()
    return ext if ext in (".mp4", ".mov", ".mkv") else ".mkv"


def mux(source, info, master, stage, folder, report):
    """复制选中的原视频流。保留首帧与首个音频包之间的相对偏移。"""
    lossless = stage.suffix == ".mkv"
    check = folder / "08-check.wav"
    correction = 0.
    for attempt in range(3):
        args = ["-copyts", "-start_at_zero", "-i", source,
                "-itsoffset", f"{info.audio_offset:.9f}", "-i", master,
                "-map", f"0:{info.video['index']}", "-map", "1:a:0",
                "-c:v", "copy", "-disposition:a:0", "default"]
        if correction:
            args += ["-af", f"volume={correction:.5f}dB"]
        args += (["-c:a", "flac", "-sample_fmt", "s32"] if lossless else
                 ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"])
        title = "合并音视频 · 复制画面流" if not attempt else f"编码峰值补偿 · {correction:.2f} dB"
        ffmpeg([*args, stage], folder, report, title, 85, 94, info.duration)
        output = probe(stage)
        if not output.video or output.video["codec_name"] != info.video["codec_name"]:
            raise RuntimeError("复检未找到对应画面流")
        if abs(output.difference - info.difference) > .060:
            raise RuntimeError("复检发现音画起点偏差超过 60 ms，请检查原文件时间戳")
        ffmpeg(["-i", stage, "-map", "0:a:0", "-c:a", "pcm_f32le", "-rf64", "auto", check],
               folder, report, "回读成品 · 校验音轨与峰值", 94, 99, info.duration)
        if abs(sf.info(check).duration - sf.info(master).duration) > .080:
            raise RuntimeError("复检发现音轨时长变化超过 80 ms，未发布异常成品")
        peak, wave = analyze(check)
        if peak <= CEILING:
            return peak, wave
        # 有损编码可能重新生成超限峰值，从无损母带重编，避免串联有损编码。
        correction += 20*math.log10(CEILING/peak) - .35
    raise RuntimeError("编码后三次峰值复检未通过，请保留缓存并检查母带")
