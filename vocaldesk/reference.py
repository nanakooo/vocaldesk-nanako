"""本地参考音色比较。分离若干人声片段，汇总频带比值和短时动态。"""
from dataclasses import dataclass, replace
from pathlib import Path
import json
import tempfile

import numpy as np
from scipy import fft, signal
import soundfile as sf

from . import media, separate, dsp, finish, studio
from .settings import RESOURCE, SR, Settings, Rack, Band, CLOSE, MASTER_TARGETS

TONE_EDGES = (150, 370, 700, 1800, 3200, 5700, 8400, 12500)
TONE_CENTERS = (250, 510, 1100, 2350, 4300, 6900, 10200)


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
    previous_rack: Rack | None = None
    suggested_rack: Rack | None = None
    loudness: float | None = None


def excerpts(path, directory, model, report, low, high, title):
    """从整首歌曲不同位置采样。短文件只分析一次，避免重复统计同一段。"""
    info = media.probe(path)
    def progress(pct, msg):
        report(low + (pct or 0)*(high-low)*.0125, title+" · 解码" if msg else None)
    wav = media.extract(path, info, directory, progress)
    result = []
    backing = []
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
                backing.append(x[region] - voice)
    report(high, title+" · 分离完成")
    if not result:
        raise ValueError(title+"中未检测到足够的人声，请换用主唱清晰的片段")
    return result, backing, wav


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


def _tone_bands(clips):
    """以人声主体的总能量作基准，区分厚度、鼻音、咬字、嘶声和高频细节。"""
    power = np.zeros(len(TONE_CENTERS))
    for clip in clips:
        freq, density = signal.welch(clip, SR, nperseg=2048, axis=0)
        for i, (low, high) in enumerate(zip(TONE_EDGES, TONE_EDGES[1:])):
            power[i] += density[(freq >= low) & (freq < high)].sum()
    return finish.db(power / max(power[:5].sum(), 1e-14))


def _fit_tone(params, rack, current, target):
    # 用实际均衡器的频响联合求解。保留已启用的手动频点，空段补足基础 EQ 的间隙。
    extra = (Band(1100, 0, 1.1), Band(2350, 0, 1.5), Band(4800, 0, 1.5), Band(10000, 0, 1.6))
    bands = [b if b.db else default for b, default in zip(rack.bands, extra)]
    filters = [(250, 1.4), (3500, 1.), (11000, None)] + [(b.hz, b.q) for b in bands]
    response = []
    for hz, q in filters:
        coeff = dsp.eq_band(hz, 1., q)
        _, h = signal.freqz(coeff[:3], coeff[3:], worN=TONE_CENTERS, fs=SR)
        response.append(20 * np.log10(abs(h)))
    matrix = np.array(response).T
    difference = np.clip(target - current, -9., 9.)
    # 音频编码可能截断高频。双方有可用信号时才据此提亮。
    difference[np.minimum(target, current) < -43] = 0
    delta = np.linalg.solve(matrix.T @ matrix + .18 * np.eye(len(filters)), matrix.T @ difference)
    delta = np.round(np.clip(.9 * delta, -5, 6) * 2) / 2
    adjusted = replace(params, body=float(np.clip(params.body + delta[0], -6, 3)),
                       presence=float(np.clip(params.presence + delta[1], -3, 6)),
                       air=float(np.clip(params.air + delta[2], -3, 8)))
    updated = tuple(replace(b, db=float(np.clip(b.db + change, -9, 9))) if change else old
                    for b, old, change in zip(bands, rack.bands, delta[3:]))
    return adjusted, replace(rack, bands=updated)


def _balance(voices, music):
    """以相同的演唱片段比较人声和伴奏。清唱及分离残留不参与配比。"""
    ratios = []
    for voice, backing in zip(voices, music):
        vocal_power = np.mean(voice ** 2)
        backing_power = np.mean(backing ** 2)
        if vocal_power > 1e-8 and backing_power > .005 * vocal_power:
            ratios.append(10 * np.log10(vocal_power / backing_power))
    return float(np.median(ratios)) if ratios else None


def _match_mix(result, rack, clean, judged, backing, target_clips, target_music, loudness, effects, preset, report):
    target_bands = _tone_bands(target_clips)
    params, updated = _fit_tone(result.before, rack, _tone_bands(judged), target_bands)
    params = replace(params, compression=result.suggested.compression)
    # 压缩和去齿音会改变实际提升量。复测人声后，只对仍然明显的偏差小幅修正。
    voices, music = [], []
    for i, (x, track) in enumerate(zip(clean, backing)):
        report(94 + 5*i/len(clean), "复测人声音色与伴奏的比例")
        tone = finish.voice(x, params, effects, preset, updated)
        voices.append(finish.room(tone, params, preset, updated))
        track = studio.duck(track, tone, effects.duck)
        music.append(track * dsp.gain(-6) if preset == CLOSE else track)
    measured = _tone_bands(voices)
    residual = target_bands - measured
    refined = []
    for old, band in zip(rack.bands, updated.bands):
        index = np.searchsorted(TONE_EDGES[1:-1], band.hz, side="right")
        change = 0
        if (TONE_EDGES[0] <= band.hz < TONE_EDGES[-1] and min(measured[index], target_bands[index]) > -43
                and abs(residual[index]) > 1.5 and (band.db - old.db) * residual[index] > 0):
            change = round(float(np.clip(.5 * residual[index], -1.5, 1.5)) * 2) / 2
        refined.append(replace(band, db=float(np.clip(band.db + change, -9, 9))))
    updated = replace(updated, bands=tuple(refined))
    wanted = _balance(target_clips, target_music)
    if wanted is not None:
        actual = _balance(voices, music)
        if actual is not None:
            adjustment = np.clip(wanted, -6, 6) - (actual + params.vocal_db)
            gain = params.vocal_db + round(float(np.clip(adjustment, -4, 4)) * 2) / 2
            params = replace(params, vocal_db=float(np.clip(gain, -6, 6)))
    if loudness is not None:
        target = int(np.clip(round(loudness), min(MASTER_TARGETS), max(MASTER_TARGETS)))
        updated = replace(updated, target=target)
    params.validate()
    updated.validate()
    return replace(result, suggested=params, previous_rack=rack, suggested_rack=updated, loudness=loudness)


def compare(source, reference, params, effects, notify, cancelled, preset="", rack=None, bypass=False):
    from .pipeline import Cancelled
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
        clips, backing, _ = excerpts(source, root, model, report, 15, 52 if reference else 88, "原始文件")
        if reference is not None:
            target_clips, target_music, wav = excerpts(reference,root,model,report,52,88,"参考文件")
            target = profile(target_clips)
        else:
            target = builtin()
        judged, clean = [], []
        for i,x in enumerate(clips):
            report(88+6*i/len(clips),f"分析当前音色 · {i+1}/{len(clips)}")
            clean.append(finish.clean(x, params, rack))
            judged.append(finish.voice(clean[-1], params, effects, preset, rack))
        result = recommend(params,profile(judged),target)
        if reference is not None and not bypass:
            report(94, "测量参考曲的整曲响度与音色")
            loudness = finish.measure(wav, report)
            result = _match_mix(result, rack, clean, judged, backing, target_clips, target_music,
                                loudness, effects, preset, report)
    report(100,"参考匹配完成 · 请检查推荐值")
    return result
