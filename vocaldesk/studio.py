"""人声进阶效果。控制信号由双声道共同生成，处理时不改变音频总长度。"""
import numpy as np
from scipy import ndimage, signal

from .settings import SR
from . import dsp

HOP = SR//100


def level(x):
    """每 10 ms 的双声道 RMS，以 dBFS 表示。"""
    starts = np.arange(0, len(x), HOP)
    energy = np.add.reduceat(np.mean(np.square(x, dtype="d"), axis=1),starts)
    return 10*np.log10(np.maximum(1.e-12, energy/np.diff(np.r_[starts,len(x)])))


def smooth(values, ms):
    return ndimage.gaussian_filter1d(values, ms/10., mode="nearest")


def curve(db, n):
    positions = np.arange(len(db))*HOP + HOP//2
    return dsp.gain(np.interp(np.arange(n),positions,db))[:,None]


def band(x, low, high):
    # 零相位带通，让原轨和被衰减的频段对齐，不引入梳状滤波或延迟。
    sos = signal.butter(2,[low,high],btype="bandpass",fs=SR,output="sos")
    return signal.sosfiltfilt(sos,x,axis=0,padlen=min(24,len(x)-1))


def rider(x, amount):
    if not amount:
        return x
    rms = level(x)
    activity = np.clip((rms+57)/16,0,1)
    voiced = smooth(activity, 90)
    # 只统计有效句子。用邻近句子作参照，避免静音段把目标音量拉低。
    target = smooth(rms*activity,520)/np.maximum(.001,smooth(activity,520))
    phrase = smooth(rms*activity,90)/np.maximum(.001,voiced)
    shift = np.clip((target-phrase)*.85,-6,6)*voiced*amount/100
    return x*curve(smooth(shift,50),len(x))


def dynamic_eq(x, amount):
    if not amount:
        return x
    full = level(x)
    active = np.clip((full+60)/18,0,1)
    out = x.astype("d",copy=True)
    # 低中频占比过高时控制浑浊，高中频突起时抑制刺耳感。
    for low,high,threshold,depth in [(170,385,-5,4.5),(2700,5700,-12,5)]:
        part = band(x,low,high)
        excess = np.clip((level(part)-full-threshold)/(-threshold),0,1)
        reduction = depth*(amount/100)*smooth(excess*active,25)
        out += part*(curve(-reduction,len(x))-1)
    return out


def nonlinear_delta(x, drive):
    """在两倍采样率上生成非线性差值，降采样前滤掉超出原带宽的成分。"""
    up = signal.resample_poly(x,2,1,axis=0)
    delta = np.tanh(up*drive)/drive - up
    return signal.resample_poly(delta,1,2,axis=0)[:len(x)]


def saturate(x, amount):
    if not amount:
        return x
    return x + (.65*amount/100)*nonlinear_delta(x,2.6)


def excite(x, amount):
    if not amount:
        return x
    # 从中高频生成泛音，只加入高频差值。齿音强时自动减少激励量。
    mids = band(x,1800,5200)
    harmonics = band(nonlinear_delta(mids,12.),5300,16700)
    ratio = level(band(x,5000,9000))-level(x)
    protection = smooth(np.clip((-ratio-3)/10,0,1),22)
    return x + harmonics*curve(20*np.log10(np.maximum(protection,.001)),len(x))*amount/100


def parallel(x, dry, amount):
    if not amount:
        return dry
    # 支路与主压缩从同一均衡后信号分流。强压缩支路在停唱时淡出。
    rms = level(x)
    gain_db = 9 - np.maximum(0,rms+30)*(1-1/7.)
    wet = x*curve(smooth(gain_db,22),len(x))
    ratio = smooth(np.clip((rms+60)/20,0,1),35)
    weight = np.interp(np.arange(len(x)), np.arange(len(ratio))*HOP+HOP//2,ratio)
    return dry + (wet-dry)*weight[:,None]*(amount/100)


def voice(x, params, effects):
    """预处理 → 静态 EQ → 动态 EQ → 主压缩和并行支路 → 饱和与激励。"""
    x = rider(x,effects.rider)
    x = dsp.equalize(x,params)
    x = dynamic_eq(x,effects.dynamic)
    dry = dsp.compress(x,params.compression)
    x = parallel(x,dry,effects.parallel)
    return excite(saturate(x,effects.saturation),effects.exciter)


def duck(music, dry_voice, amount):
    """由混响前的人声触发，让伴奏在 1.5～4.8 kHz 最多降低 6 dB。"""
    if not amount:
        return music
    active = np.clip((level(dry_voice)+51)/24,0,1)
    # 短暂维持避让，防止在音节之间抽吸。
    held = ndimage.maximum_filter1d(active,11,origin=4,mode="nearest")
    db = -6*(amount/100)*smooth(held,32)
    return music + band(music,1500,4800)*(curve(db,len(music))-1)
