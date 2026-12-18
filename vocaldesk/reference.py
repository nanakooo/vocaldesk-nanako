"""本地参考音色比较。分离若干人声片段，汇总频带比值和短时动态。"""
from dataclasses import dataclass, replace
from pathlib import Path
import json
import tempfile

import numpy as np
from scipy import fft
import soundfile as sf

from . import media, separate
from .settings import RESOURCE, SR, Settings


@dataclass(frozen=True)
class Profile:
    body: float
    presence: float
    air: float
    dynamics: float
    seconds: float


@dataclass(frozen=True)
class Match:
    source: Profile
    reference: Profile
    before: Settings
    suggested: Settings


def excerpts(path, directory, model, report, low, high, title):
    """从整首歌曲不同位置采样。短文件只分析一次，避免重复统计同一段。"""
    info = media.probe(path)
    def progress(pct, msg):
        report(low + (pct or 0)*(high-low)*.0125, title+" · 解码" if msg else None)
    wav = media.extract(path, info, directory, progress)
    result = []
    length, margin = separate.LENGTH, separate.MARGIN
    with sf.SoundFile(wav) as stream:
        if len(stream) < .8*SR:
            raise ValueError(title+"过短，请选择包含清晰演唱的片段")
        count = max(1, min(6, len(stream)//separate.STRIDE))
        for i in range(count):
            report(low + (.1+.9*i/count)*(high-low), f"{title} · 分离人声 {i+1}/{count}")
            center = int((i+.5)*len(stream)/count)
            start = int(np.clip(center-length//2, -margin, max(-margin, len(stream)-length+margin)))
            x = np.zeros((length,2), dtype="f")
            stream.seek(max(0, start))
            x[max(0,-start):] = stream.read(length-max(0,-start), dtype="float32", fill_value=0.)
            region = slice(margin, min(length-margin, len(stream)-start))
            voice = model(x)[region]
            if not np.isfinite(voice).all():
                raise ValueError("分离结果包含无效采样")
            if np.mean(voice**2) > max(1.e-8, .008*np.mean(x[region]**2)):
                result.append(voice.copy())
    report(high, title+" · 分离完成")
    if not result:
        raise ValueError(title+"中未检测到足够的人声，请换用主唱清晰的片段")
    return result


def profile(clips):
    """以 500～1800 Hz 为基准。对独立的 80 ms 帧做稳健聚合，减弱响度和空拍影响。"""
    size = int(.08*SR)
    window = np.hanning(size).astype("f")[None,:,None]
    freq = fft.rfftfreq(size, 1/SR)
    bands = ((150,400), (500,1800), (2300,4900), (9000,14500))
    rows = []
    for clip in clips:
        n = len(clip)//size
        if not n:
            continue
        frames = clip[:n*size].reshape(n,size,2)
        power = np.mean(np.abs(fft.rfft(frames*window, axis=1))**2, axis=2)
        levels = [np.sum(power[:,(freq>=a)&(freq<b)],axis=1) for a,b in bands]
        rows.append(np.column_stack([np.mean(frames**2, axis=(1,2)), *levels]))
    if not rows:
        raise ValueError("可用片段太短，请选择主唱更清晰的素材")
    data = np.vstack(rows)
    db = 10*np.log10(np.maximum(1.e-14,data))
    active = db[:,0] > max(-65., np.percentile(db[:,0],90)-21)
    db = db[active]
    if len(db)<8:
        raise ValueError("有效人声不足 0.64 秒，请选择主唱更清晰的素材")
    # 对极弱频带设下限，避免把编码截止频率当作人声缺陷。
    ratios = np.clip(db[:,[1,3,4]]-db[:,[2]], -52., 26.)
    tone = np.mean(np.clip(ratios,*np.percentile(ratios,[10,90],axis=0)),axis=0)
    dynamic = np.percentile(db[:,0],85)-np.percentile(db[:,0],15)
    return Profile(*map(float,tone),float(dynamic),round(.08*len(db),2))


def builtin():
    path = RESOURCE / "vocaldesk" / "summer.json"
    return Profile(**json.loads(path.read_text(encoding="utf8"))["profile"])


def recommend(current, source, reference):
    """将差异折算为有界增量。只改三段 EQ 和压缩，不推测歌手音高、调性或混响。"""
    def adjust(name, factor, low, high):
        diff = getattr(reference,name)-getattr(source,name)
        shift = np.clip(factor*diff,-2.,2.)
        return float(np.clip(getattr(current,name)+round(shift*2)/2,low,high))
    delta = float(np.clip((source.dynamics-reference.dynamics)*.025,-.15,.15))
    c = current.compression
    if abs(delta)>=.025:
        c = round(float(np.clip(round((c+delta)*20)/20.,0.,1.)),2)
    updated = replace(current, body=adjust("body",.38,-6,3),
                      presence=adjust("presence",.48,-3,6),
                      air=adjust("air",.35,-3,8), compression=c)
    updated.validate()
    return Match(source, reference, current, updated)


def compare(source, reference, params, effects, notify, cancelled, preset="", rack=None):
    from .pipeline import Cancelled
    from . import finish
    from .settings import Rack
    rack = rack or Rack()
    last = 0
    def report(pct, msg):
        nonlocal last
        if cancelled():
            raise Cancelled("取消分析")
        if msg:
            last = max(last,int(pct))
            notify(last,msg)
    report(0,"准备参考匹配")
    if reference is not None and source.samefile(reference):
        raise ValueError("原始文件与参考文件相同，请分别选择自己的录音和参考歌曲")
    path = separate.ensure_model(report)
    with separate.MDX(path, report) as model, tempfile.TemporaryDirectory(prefix="VocalDesk-match-") as folder:
        root = Path(folder)
        clips = excerpts(source, root, model, report, 15, 52 if reference else 88, "原始文件")
        if reference is not None:
            target = profile(excerpts(reference,root,model,report,52,88,"参考文件"))
        else:
            target = builtin()
        judged = []
        for i,x in enumerate(clips):
            report(88+10*i/len(clips),f"分析当前音色 · {i+1}/{len(clips)}")
            judged.append(finish.voice(finish.clean(x, params, rack), params, effects, preset, rack))
        result = recommend(params,profile(judged),target)
    report(100,"参考匹配完成 · 请检查推荐值")
    return result
