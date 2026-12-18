"""单声部人声音准修正。仅在稳定的有声段合成，输入和输出长度相同。"""
import numpy as np
from scipy import fft, ndimage, signal
import soundfile as sf

from .settings import SR, SCALES

HOP = SR // 100                 # 每 10 ms 估计一次音高
RATE = SR // 3                  # 检测用 14.7 kHz，合成仍用原采样率
STEP = HOP // 3
LOW, HIGH = 65, 1050
MAX_LAG = int(np.ceil(RATE / LOW))
MIN_LAG = int(RATE / HIGH)
SPAN = 2 * (MAX_LAG + 1)
WINDOW = SPAN + MAX_LAG + 1
PAD = 6 * HOP
BATCH = 500                     # 每次读 5 秒音频
HALO = 1500                     # 合成窗口两侧的额外采样


def detect(frames):
    """YIN 累计均值归一化差分。用 FFT 计算滑动内积，选第一个可信谷底。"""
    rows = np.arange(len(frames))
    lags = np.arange(1, MAX_LAG + 2)
    size = fft.next_fast_len(WINDOW)
    a = fft.rfft(frames[:, :SPAN], size)
    b = fft.rfft(frames, size)
    cross = fft.irfft(b * a.conj(), size)[:, lags]
    energy = np.pad(np.cumsum(frames**2, axis=1), ((0, 0), (1, 0)))
    first = energy[:, SPAN, None]
    distance = np.maximum(0., first + energy[:, SPAN+lags] - energy[:, lags] - 2*cross)
    diff = distance*lags / np.maximum(np.cumsum(distance, axis=1), 1e-16)
    diff = np.pad(diff, ((0, 0), (1, 0)), constant_values=1.)
    local = (diff[:, 1:-1] <= diff[:, :-2]) & (diff[:, 1:-1] < diff[:, 2:])
    valid = local & (diff[:, 1:-1] < .18)
    valid[:, :MIN_LAG-1] = False
    lag = np.argmax(valid, axis=1) + 1
    # 亚采样插值对高音尤其重要。用差分函数本身求谷底，减少归一化偏差。
    at = np.maximum(2, lag) - 1
    l, m, r = (distance[rows, at+i] for i in (-1, 0, 1))
    fraction = np.clip(.5*(l-r) / np.maximum(l+r-2*m, 1e-15), -.5, .5)
    hz = RATE/(lag+fraction)
    voiced = (valid.any(axis=1) & (first[:, 0] > SPAN*1.e-7)
              & (hz >= LOW) & (hz <= HIGH))
    return np.where(voiced, hz, 0.)


def read_range(src, start, size):
    """超出文件的左右边缘补零，防止引入时间偏移。"""
    data = np.zeros((size, 2), dtype=np.float32)
    src.seek(max(0, start))
    src.read(out=data[max(0, -start):])
    return data


def analyze(src, report):
    # 下采样和低通仅影响检测支路，不改变被处理的人声频谱。
    sos = signal.butter(3, (55, 2100), fs=RATE, btype="bandpass", output="sos")
    total = (len(src) + HOP - 1)//HOP
    hz = np.zeros(total)
    for i in range(0, total, BATCH):
        report(61 + 3*i/total, "检测人声音高")
        count = min(total-i, BATCH)
        data = read_range(src, i*HOP-PAD, count*HOP+2*PAD)
        mono = np.mean(data, axis=1, dtype=np.float64)
        x = signal.sosfiltfilt(sos, signal.resample_poly(mono, 1, 3))
        first = PAD//3 - WINDOW//2
        frames = np.lib.stride_tricks.sliding_window_view(x[first:], WINDOW)[::STEP][:count]
        hz[i:i+count] = detect(frames)
    return hz


def plan(hz, options):
    """处理音符中心的偏差，保留短时变化。音阶模式仅允许指定调内的音符。"""
    notes = np.arange(0, 128)
    scale = notes[np.isin((notes-options.root) % 12, SCALES[options.scale])]
    midi = 69 + 12*np.log2(hz/440.)
    stable = ndimage.median_filter(midi, size=3, mode="nearest")
    center = ndimage.gaussian_filter1d(stable, 4.0, mode="nearest")
    # 在快速换音附近缩小修正量，避免把滑音拉成台阶。
    flow = np.clip(1 - np.abs(stable-center)/.85, 0, 1)
    target = scale[np.abs(center[:, None]-scale).argmin(axis=1)]
    error = target-center
    # 调内最大移动一半音。音准已接近目标时留一段容差。
    confidence = np.clip((np.abs(error)-.035)/.055, 0, 1)
    move = np.clip(error, -1., 1.) * confidence * flow * options.strength/100.
    move = ndimage.gaussian_filter1d(move, 2.2, mode="nearest")
    return 440 * 2**((stable-69)/12.), move


def marks(freq):
    """由频率轨迹积分得到连续相位，再反查每个整数周期的采样位置。"""
    turns = np.r_[0., np.cumsum((freq[1:]+freq[:-1])*.5*HOP/SR)]
    return np.interp(np.arange(0., turns[-1], 1.), turns, np.arange(len(freq))*HOP)


def schedule(hz, options, report, *, steps=None, stable=0):
    """先构建全曲的音高标记，确保跨越磁盘读写边界时不会重置相位。"""
    boundaries = np.flatnonzero(np.diff(np.r_[False, hz>0, False].astype(int)))
    parts = []
    changed = 0
    for first, end in boundaries.reshape(-1, 2):
        if end-first < (5 if steps is not None else 9):         # 略过短促辅音和不足 90 ms 的片段
            continue
        report(None, None)
        if steps is None:
            base, delta = plan(hz[first:end], options)
            if stable:
                from .finish import stabilize
                delta += stabilize(base*2**(delta/12), stable)
        else:
            base = ndimage.median_filter(hz[first:end],size=3,mode="nearest")
            delta = steps[first:end]
        if np.max(np.abs(delta)) < (.005 if steps is not None else .008):
            continue
        changed += np.count_nonzero(np.abs(delta) >= .008)
        source = marks(base)
        target = marks(base * 2**(delta/12.))
        # 每一个目标周期取时间上最近的原始周期，左右声道共享映射。
        index = np.searchsorted(source, target).clip(1, len(source)-1)
        index -= (target-source[index-1] < source[index]-target)
        radius = 1.25 * SR / np.interp(target, np.arange(len(base))*HOP, base)
        margin = np.minimum(target, (len(base)-1)*HOP-target)
        fade = np.clip((margin - .012*SR)/(.025*SR), 0., 1.)
        if steps is not None:
            fade = np.clip((margin-.003*SR)/(.012*SR),0.,1.)
        parts.append(np.column_stack((target+first*HOP, source[index]-target, radius, fade)))
    return (np.vstack(parts) if parts else np.empty((0, 4))), changed


def synthesize(padded, pulses):
    """时域基音同步叠加（TD-PSOLA）。按目标周期布置原声小片段，仅改变周期间距。"""
    dry = padded[HALO:-HALO]
    if not len(pulses):
        return dry
    acc = np.zeros_like(dry, dtype=np.float64)
    weight = np.zeros(len(dry))
    blend = np.zeros(len(dry))
    for center, shift, radius, fade in pulses:
        lo, hi = max(0, int(np.ceil(center-radius))), min(len(dry), int(center+radius)+1)
        if hi <= lo:
            continue
        # 归一化余弦窗。三次插值读取小数延迟，减小高频失真。
        w = .5 + .5*np.cos(np.pi*(np.arange(lo, hi)-center)/radius)
        offset = int(np.floor(shift))
        f = shift - offset
        start = HALO + lo + offset
        a, b, c, d = (padded[start+k:start+k+hi-lo] for k in (-1, 0, 1, 2))
        grain = b + .5*f*(c-a + f*(2*a-5*b+4*c-d + f*(3*(b-c)+d-a)))
        acc[lo:hi] += w[:, None]*grain
        weight[lo:hi] += w
        blend[lo:hi] += w*fade
    norm = np.maximum(1.e-8, weight)
    wet = acc/norm[:, None]
    return dry + (wet-dry)*(blend/norm)[:, None]


def correct(source, output, options, report, stable=0):
    """仅对清理后的人声执行，伴奏独立保留。"""
    options.validate()
    report(61, "音准修正 · " + options.description)
    with sf.SoundFile(source) as src, sf.SoundFile(output, "w", SR, 2, subtype="FLOAT") as dst:
        if src.channels != 2 or src.samplerate != SR or not len(src):
            raise ValueError("音准修正需要 44.1 kHz 立体声人声轨")
        pulses, changed = np.empty((0, 4)), 0
        if options.active:
            hz = analyze(src, report)
            report(64, "计算目标音符")
            pulses, changed = schedule(hz, options, report, stable=stable)
        for start in range(0, len(src), BATCH*HOP):
            report(64 + 4*start/len(src), "音准修正 · 保持原时长")
            n = min(BATCH*HOP, len(src)-start)
            x = read_range(src, start-HALO, n+2*HALO)
            a, b = np.searchsorted(pulses[:, 0], [start-HALO, start+n+HALO])
            local = pulses[a:b].copy()
            local[:, 0] -= start
            y = synthesize(x, local)
            if not np.isfinite(y).all() or len(y) != n:
                raise ValueError("音准修正产生无效音频")
            dst.write(y)
    report(68, f"已修正约 {changed/100:.2f} 秒人声" if changed else "未发现需要修正的稳定音段")
