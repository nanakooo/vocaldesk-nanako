"""音频统一使用 (帧数, 2) 浮点数组。动态处理对左右声道共用同一个增益。"""
from functools import lru_cache
import math

import numpy as np
from scipy import signal, ndimage
from .settings import SR, compressor_params


def gain(db):
    return 10 ** (db / 20)


CEILING = gain(-1.0)


def noise_floor(power):
    """有清晰的录音间隙时，用这些片段估计持续底噪；否则保守估计。"""
    # 排除 STFT 首尾的补零帧，避免把曲首曲尾误当成无噪声。
    frames = power[:, 2:-2] if power.shape[1] > 8 else power
    floor = np.quantile(frames, .16, axis=1, keepdims=True).astype("f")
    energy = np.sum(frames, axis=0)
    quiet = np.quantile(energy, .16)
    pauses = energy <= quiet * 2.5
    if quiet > 0 and pauses.sum() >= 6 and np.quantile(energy, .75) > quiet * 8:
        # 中位数比频带最安静的少数样本更能反映持续的背景声。
        estimate = np.median(frames[:, pauses], axis=1, keepdims=True)
        return np.maximum(floor, estimate)
    return floor


def clean(x, p):
    """二阶高通、保守的谱减噪、按帧检测的 5–9 kHz 去齿音。"""
    sos = signal.butter(2, p.hpf, btype="highpass", fs=SR, output="sos")
    y = signal.sosfilt(sos, x, axis=0).astype("f")
    if not (p.noise or p.deess):
        return y
    size = 2048
    if len(y) < size:
        y = np.pad(y, ((0, size-len(y)), (0, 0)))
    f, _, z = signal.stft(y.T, SR, nperseg=size, noverlap=1536)
    power = np.mean(np.abs(z)**2, axis=0)
    mask = np.ones_like(power)
    if p.noise:
        floor = noise_floor(power)
        # 只在接近噪声底时衰减。保留最低增益，避免硬门限切断句尾。
        probability = (1.8 * floor) / (power + 1.8 * floor + 1e-13)
        mask -= .85 * p.noise * ndimage.gaussian_filter(probability, (1.6, 2))
    if p.deess:
        band = (f >= 5000) & (f <= 9000)
        hiss = power[band].sum(axis=0)
        ratio = hiss / (power.sum(axis=0) + 1e-12)
        activity = np.clip((ratio - .055) / .30, 0, 1) * np.clip(hiss / 1e-6, 0, 1)
        activity = ndimage.gaussian_filter1d(activity, 1.1)
        edge = np.clip(np.minimum(f-5000, 9000-f) / 450, 0, 1)
        mask *= gain(-12 * p.deess * edge[:, None] * activity[None, :])
    z *= mask[None, :, :]
    _, out = signal.istft(z, SR, nperseg=size, noverlap=1536)
    return out.T[:len(x)]


def eq_band(freq, db, q=None):
    """RBJ 双二阶滤波器。q 为空时使用斜率 S=1 的高架滤波器。"""
    a = 10 ** (db / 40)
    w = 2 * np.pi * freq / SR
    c = np.cos(w)
    if q is not None:
        alpha = np.sin(w) / (2 * q)
        num = [1+alpha*a, -2*c, 1-alpha*a]
        den = [1+alpha/a, -2*c, 1-alpha/a]
    else:
        b = np.sqrt(2*a) * np.sin(w)
        u, v = a+1, a-1
        num = [a*(u+v*c+b), -2*a*(v+u*c), a*(u+v*c-b)]
        den = [u-v*c+b, 2*(v-u*c), u-v*c-b]
    return np.array(num + den) / den[0]


def compress(x, c):
    """约 1 ms 的峰值检测帧，攻击/释放用一阶包络跟踪，再插值到每个采样。"""
    threshold, ratio, attack, release, makeup = compressor_params(c)
    hop = round(.001 * SR)
    ticks = np.arange(0, len(x), hop)
    peak = np.maximum.reduceat(np.max(np.abs(x), axis=1), ticks)
    over = 20*np.log10(np.maximum(peak, 1e-10)) - threshold
    target = np.maximum(over, 0) * (1 - 1/ratio)
    ga, gr = (math.exp(-hop / (SR*s)) for s in (attack, release))
    reduction = np.zeros(len(target)+1)
    state = 0.
    for i, value in enumerate(target.tolist(), 1):
        coeff = ga if value > state else gr
        state = coeff * state + (1-coeff) * value
        reduction[i] = state
    envelope = np.interp(np.arange(len(x)), np.arange(len(reduction))*hop, reduction)
    return x * gain(makeup - envelope[:, None])


def equalize(x, p):
    sos = np.stack([eq_band(250, p.body, 1.4), eq_band(3500, p.presence, 1.),
                    eq_band(11000, p.air)])
    return signal.sosfilt(sos, x, axis=0)


def tone(x, p):
    return compress(equalize(x, p), p.compression)


@lru_cache(maxsize=1)
def room_ir():
    """程序合成的立体声短房间响应。指数包络在 1 秒处降至 -60 dB。"""
    rng = np.random.default_rng(45031)
    t = np.arange(SR) / SR
    tail = rng.normal(size=(SR, 2)) * np.exp(-np.log(1000)*t[:, None])
    # 减少低频轰鸣并略收最上端高频，保留明亮的中高频反射。
    sos = signal.butter(2, [190, 14500], btype="bandpass", fs=SR, output="sos")
    tail = signal.sosfilt(sos, tail, axis=0)
    tail /= np.sqrt((tail**2).sum(axis=0))
    for ms, weight in [(0, .42), (7, -.24), (14, .17), (23, .11)]:
        tail[round(ms*SR/1000)] += weight
    tail /= np.sqrt((tail**2).sum(axis=0))
    return np.pad(tail.astype("f"), ((round(.025*SR), 0), (0, 0)))


def room(x, wet):
    if not wet:
        return x
    reflections = signal.oaconvolve(x, room_ir(), axes=0)[:len(x)]
    return (1-wet)*x + wet*reflections


def limit(x, *, fast=False):
    """默认前瞻 5 ms、释放 90 ms。高响度母带缩短包络以免瞬态压低整句。"""
    look = round(SR * (.002 if fast else .005))
    release_seconds = .030 if fast else .090
    peak = np.max(np.abs(x), axis=1).astype("d")
    # 奇数窗以当前点为左端。平滑时把起音的时间限制在前瞻窗内。
    n = look + 1 + look % 2
    ahead = ndimage.maximum_filter1d(peak, n, origin=-(n//2), mode="constant")
    need = np.maximum(0., 20*np.log10(np.maximum(ahead, 1e-12) / (CEILING-2e-6)))
    if not np.any(need):
        return x
    # max(当前需求, 上一采样衰减量 * exp(-dt/tau)) 的向量化等价形式。
    # 每 10 秒重置指数时间轴，保留衰减状态，避免独立处理超长数组时溢出。
    release = np.empty_like(need)
    step = 10*SR
    previous = 0.
    for pos in range(0, len(x), step):
        piece = need[pos:pos+step]
        weights = np.exp((np.arange(len(piece))+1) / (release_seconds*SR))
        held = np.maximum.accumulate(piece*weights)
        release[pos:pos+step] = np.maximum(held, previous) / weights
        previous = max(held[-1], previous) / weights[-1]
    smooth = ndimage.uniform_filter1d(release, n, origin=n//2, mode="nearest")
    attenuation = np.maximum(smooth, np.maximum(0., 20*np.log10(
        np.maximum(peak, 1e-12)/(CEILING-2e-6))))
    return x * gain(-attenuation[:, None])


def mix(voice, instrumental, p):
    return limit(voice * gain(p.vocal_db) + instrumental)
