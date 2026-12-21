"""长文件分段处理，各段带前后文和交叉淡化，内存占用与歌曲长度解耦。"""
from contextlib import ExitStack

import numpy as np
import soundfile as sf
from .settings import SR, PitchSettings, Effects, HALL, Rack
from . import dsp, pitch, studio, live, finish

BLOCK = 10*SR
CONTEXT = int(2.8*SR)
FADE = int(.12*SR)


def render(inputs, target, fn, report, label, lo, hi, final=False):
    with ExitStack() as stack:
        sources = [stack.enter_context(sf.SoundFile(f)) for f in inputs]
        total = len(sources[0])
        if total <= 0 or any(s.samplerate != SR or s.channels != 2 or len(s) != total
                             for s in sources):
            raise ValueError("轨道时长、声道或采样率不一致，请重新提取为 44.1 kHz 立体声")
        out = stack.enter_context(sf.SoundFile(target, "w", SR, 2,
                                               subtype="PCM_24" if final else "FLOAT"))
        previous = None
        for pos in range(0, total, BLOCK):
            report(lo+(hi-lo)*pos/total, label)
            first = max(0, pos-CONTEXT)
            last = min(total, pos+BLOCK+FADE+CONTEXT)
            arrays = []
            for stream in sources:
                stream.seek(first)
                arrays.append(stream.read(last-first, dtype="float32", always_2d=True))
            y = fn(*arrays)
            if y.shape != arrays[0].shape or not np.isfinite(y).all():
                raise ValueError(f"{label} 产生无效音频，请检查音源")
            begin = pos-first
            part = y[begin:begin+BLOCK].copy()
            if previous is not None:
                n = min(len(part), FADE)
                a = np.linspace(0, 1, n)[:, None]
                part[:n] = previous[:n]*(1-a) + part[:n]*a
            previous = y[begin+BLOCK:begin+BLOCK+FADE].copy()
            out.write(part)
        report(hi, label)


def render_vocal(folder, v, p, report, tuning, effects, preset, rack, *, edited=None, retire=lambda *paths: None):
    v = edited or v
    clean = folder / "04-clean.wav"
    tone = folder / "05-tone.wav"
    room = folder / "06-room.wav"
    cleanup = ["高通", "降噪", "去齿音"]
    if rack.plosive:
        cleanup.insert(0, "喷麦抑制")
    if rack.inhale:
        cleanup.insert(0, "吸气抑制")
    render([v], clean, lambda x: finish.clean(x, p, rack), report, "、".join(cleanup), 57, 61)
    retire(v)
    tuned = clean
    if edited is not None:
        report(68, "图形化音高已应用")
    elif tuning.active:
        tuned = folder / "04b-tuned.wav"
        pitch.correct(clean, tuned, tuning, report, rack.stable)
        retire(clean)
    else:
        report(68, "音准修正已关闭")
    effects.validate()
    title = "均衡与压缩 · 进阶人声处理" if effects != Effects() else "EQ 与动态压缩"
    render([tuned], tone, lambda x: finish.voice(x, p, effects, preset, rack), report, title, 68, 75)
    retire(tuned)
    render([tone], room, lambda x: finish.room(x, p, preset, rack), report,
           ("立体声长混响" if preset==HALL else "轻度房间混响"), 75, 78)
    return tone, room


def process(folder, p, report, tuning=PitchSettings(), effects=Effects(), preset="", *, edited=None, release=False, rack=Rack()):
    music = folder / "03-instrumental.wav"
    master = folder / "07-master.wav"

    def retire(*paths):
        # 只在新建的单任务目录内回收缓存，Windows 文件锁留到 finally 统一重试。
        if release:
            for file in paths:
                if file.parent == folder:
                    try:
                        file.unlink(missing_ok=True)
                    except OSError:
                        pass

    tone, room = render_vocal(folder, folder / "02-vocal.wav", p, report, tuning, effects, preset, rack,
                              edited=edited, retire=retire)
    backing = music
    if effects.duck:
        backing = folder / "06b-ducked.wav"
        render([music,tone], backing, lambda x,v: studio.duck(x,v,effects.duck),
               report, "伴奏动态避让", 78, 81)
    retire(tone)
    if backing != music:
        retire(music)
    render([room, backing], master, lambda x,y: live.master(x,y,p,preset),
           report, "混音与 -1.0 dBFS 峰值限制", 81, 83 if rack.target else 85, final=True)
    retire(room,backing)
    ready = finish.master(master, rack.target, report)
    if ready != master:
        retire(master)
    return ready


def analyze(path, bins=190):
    """返回真实的采样峰值和简略波形，供限幅校验与试听使用。"""
    with sf.SoundFile(path) as src:
        stride = max(1, (len(src)+bins-1)//bins)
        peaks = [float(np.max(np.abs(b))) for b in src.blocks(blocksize=stride, dtype="float32")]
        if not peaks or not np.isfinite(peaks).all():
            raise ValueError("音轨为空或含无效采样")
        return max(peaks), peaks
