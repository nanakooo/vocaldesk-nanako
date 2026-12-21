"""从伴奏提取节奏重音，按人声起音锚点做双声道同步的重叠相加。"""
import numpy as np
from scipy import ndimage, signal
import soundfile as sf

from .pitch import HOP
from .settings import SR


def beats(path, report):
    """只采纳有重复节奏支持的实际起音，弱节奏和无伴奏片段留给手调。"""
    flux = []
    previous = np.zeros((HOP + 1, 2))
    with sf.SoundFile(path) as source:
        for block in source.blocks(blocksize=5 * SR + HOP, overlap=HOP, dtype="float32"):
            report(None, None)
            count = len(block) // HOP - 1
            if count < 1:
                break
            frames = block[:(count+1)*HOP].reshape(count+1, HOP, 2)
            pairs = np.concatenate((frames[:-1], frames[1:]), axis=1)
            spectrum = np.abs(np.fft.rfft(pairs * np.hanning(2*HOP)[None, :, None], axis=1))
            spectrum = np.log1p(spectrum)
            diff = np.diff(spectrum, axis=0, prepend=previous[None])
            flux.extend(np.maximum(diff, 0).sum(axis=(1, 2)))
            previous = spectrum[-1]
    if len(flux) < 65:
        return ()
    novelty = np.maximum(0, flux - ndimage.median_filter(flux, 17))
    if novelty.max() < .01:
        return ()
    peaks, _ = signal.find_peaks(novelty, distance=14, prominence=max(
        np.percentile(novelty, 90) * .45, novelty.max() * .045))
    if len(peaks) < 3:
        return ()
    # 每四秒估计一次主拍。窗口两侧各带两秒上下文，避免把连续的细分音都当作主拍。
    supported = []
    periods = np.arange(31., 90.5, .5)[:, None, None]
    for start in range(0, len(flux), 400):
        report(None, None)
        region = peaks[np.searchsorted(peaks, start-200):np.searchsorted(peaks, start+600)]
        if len(region) < 3:
            continue
        weights = novelty[region]
        weights = np.minimum(weights, 2 * np.median(weights))
        # 由每个真实起音提出节拍相位，比较周期性和主拍强度。
        gaps = region[None, :] - region[:, None]
        errors = gaps - np.rint(gaps / periods) * periods
        agreement = np.exp(-.5 * (errors / 2.4)**2)
        scores = (agreement @ weights) * np.sqrt(periods[:, 0, :])
        tempo, anchor = np.unravel_index(scores.argmax(), scores.shape)
        period = periods[tempo, 0, 0]
        matched = np.abs(errors[tempo, anchor]) <= 4
        expected = (region[-1] - region[0]) / period + 1
        if matched.sum() < max(3, .55 * expected):
            continue
        for tick in region[matched]:
            if start <= tick < start+400 and (not supported or tick-supported[-1] >= 24):
                supported.append(int(tick))
    return tuple(supported)


def stretch(x, original, moved):
    """按目标位置反查源位置，在附近寻找波形最相似的拼接点，不改变采样率。"""
    if original == moved:
        return x
    source = (np.asarray(original) - original[0]) * HOP
    target = (np.asarray(moved) - original[0]) * HOP
    source[-1] = target[-1] = len(x)
    hop = HOP * 2
    radius = round(.007 * SR)
    fade = np.sin(np.linspace(0, np.pi/2, hop))[:, None] ** 2
    output = x.copy()
    channel = int(np.argmax(np.mean(x**2, axis=0)))
    mono = x[:, channel].astype(float)
    delay = target[0]
    if delay:
        output[:delay] = 0
        output[delay:delay+2*hop] = x[:2*hop]
    positions = np.arange(delay+hop, len(x)-2*hop+1, hop)
    mapped = np.interp(positions + hop, target, source) - hop
    for pos, start in zip(positions, mapped):
        start = int(np.clip(round(start), 0, len(x)-2*hop))
        if start != pos and pos + 3*hop <= len(x):
            lo = max(0, start-radius)
            hi = min(len(x)-2*hop, start+radius)
            ref = output[pos:pos+hop, channel].astype(float)
            section = mono[lo:hi+hop]
            energy = np.cumsum(np.r_[0., section**2])
            norm = np.sqrt(np.maximum(energy[hop:] - energy[:-hop], 0) * np.dot(ref, ref))
            corr = signal.correlate(section, ref, mode="valid") / (norm + 1e-12)
            start = lo + int(np.argmax(corr - .05 * ((np.arange(lo, hi+1)-start)/radius)**2))
        else:
            start = pos
        output[pos:pos+hop] += (x[start:start+hop] - output[pos:pos+hop]) * fade
        output[pos+hop:pos+2*hop] = x[start+hop:start+2*hop]
    return output
