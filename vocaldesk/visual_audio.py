"""全曲只分析一次。编辑器只传数据，试听和导出在同一个工作线程调用同一合成器。"""
from dataclasses import asdict, replace
import io
import json
import numpy as np
import soundfile as sf
from scipy import ndimage
from . import pitch, rhythm
from .settings import SR
from .score import Score, Note, Phrase

H = pitch.HOP


def segment(hz, samples):
    midi = np.zeros(len(hz))
    ok = hz > 0
    midi[ok] = 69+12*np.log2(hz[ok]/440.)
    # 只在分块时桥接短漏检，绝不向未检测到基音的区域合成元音。
    indexes = np.flatnonzero(ok)
    if not len(indexes):
        return Score(midi, (), (), samples)
    filled = np.interp(np.arange(len(hz)), indexes, midi[ok])
    smooth = ndimage.median_filter(filled, size=7, mode='nearest')
    smooth = ndimage.gaussian_filter1d(smooth, 1.6)
    groups = np.split(indexes, np.flatnonzero(np.diff(indexes)>4)+1)
    notes = []
    for group in groups:
        if len(group) < 9:
            continue
        start, end = int(group[0]), int(group[-1])+1
        cuts = [start]
        # 持续的台阶才分音。先平滑，再比较相邻的音高平台，避免按颤音逐周期切块。
        t = start+9
        while t <= end-9:
            if abs(smooth[t+3]-smooth[t-4]) > .5:
                a = np.median(smooth[t-9:t])
                b = np.median(smooth[t:t+9])
                if abs(b-a) >= .84 and np.count_nonzero(abs(smooth[t:t+9]-a)>.6)>=6:
                    candidates = range(t, min(t+6, end-8))
                    t = min(candidates, key=lambda j: abs((smooth[j-1]+smooth[j])/2-(a+b)/2))
                    cuts.append(t)
                    t += 9
                    continue
            if t-cuts[-1] >= 500:
                cuts.append(t)
                t += 9
            else:
                t += 1
        for a,b in zip(cuts, cuts[1:]+[end]):
            good = midi[a:b][ok[a:b]]
            if len(good)>=6:
                notes.append(Note(a,b,float(np.median(good)),0))
    phrases = []
    i = 0
    while i < len(notes):
        j = i+1
        while j < len(notes) and notes[j].start-notes[j-1].end < 26 and notes[j].end-notes[i].start <= 900:
            j += 1
        lo = max(0,notes[i].start-40)
        hi = min(len(midi),notes[j-1].end+40)
        if i:
            lo = max(lo,(notes[i-1].end+notes[i].start)//2)
        if j < len(notes):
            hi = min(hi,(notes[j-1].end+notes[j].start)//2)
        for k in range(i,j):
            notes[k] = replace(notes[k],phrase=len(phrases))
        phrases.append(Phrase(lo,hi,i,j))
        i = j
    midi.setflags(write=False)
    return Score(midi,tuple(notes),tuple(phrases),samples)


def analyze(folder, report):
    with sf.SoundFile(folder/'02-vocal.wav') as source:
        def progress(v, _):
            report(57+(v-61)*1.5,'分析音高 · 分段检测人声')
        hz = pitch.analyze(source, progress)
        report(62,'识别音符与乐句')
        score = segment(hz,len(source))
    np.save(folder/'pitch-hz.npy',hz,allow_pickle=False)
    backing = folder / '03-instrumental.wav'
    if backing.is_file() and score.phrases:
        report(62, "检测伴奏节拍")
        score = replace(score, beats=rhythm.beats(backing, report))
    return score


def movement(score, edits, phrase):
    """以每个音符的中位音高为锚点，保留短时颤音，平滑衔接，不挪动时间轴。"""
    midi = score.midi[phrase.start:phrase.end]
    delta = np.zeros(len(midi))
    mask = np.zeros(len(midi),bool)
    for i in phrase.ids():
        n = edits.notes[i]
        if n.mode == 'raw':
            continue
        w = edits.amount/100 if n.mode=='auto' else 1.
        if w == 0:
            continue
        sl = slice(n.start-phrase.start,n.end-phrase.start)
        m = midi[sl]
        if not (m>0).any():
            continue
        # 消除音符中心偏差，可选择保留围绕中心的颤音。
        wobble = np.clip(m-n.center, -.85,.85)
        delta[sl] = n.height(edits.amount)-n.center - wobble*w*(1-edits.vibrato/100)
        if score.stable and n.mode=="auto" and len(m)>=26:
            from .finish import stabilize
            hz=440*2**((np.where(m>0,m,n.center)+delta[sl]-69)/12)
            delta[sl]+=stabilize(hz,score.stable)*w
        mask[sl] = True
    sigma = .35+edits.glide*.047
    delta = ndimage.gaussian_filter1d(delta,sigma,mode='nearest')
    # 未编辑音符和气声原样透传。平滑仅作用在编辑区以内。
    delta[~mask | (midi==0)] = 0
    return midi,delta,mask


def render_phrase(source, score, edits, phrase):
    tuned, dry = _render_pitch(source, score, edits, phrase)
    return rhythm.stretch(tuned, *edits.timing(score, phrase)), dry


def _render_pitch(source, score, edits, phrase):
    midi,delta,mask = movement(score,edits,phrase)
    start = phrase.start*H
    length = min(score.samples,phrase.end*H)-start
    x = pitch.read_range(source,start-pitch.HALO,length+2*pitch.HALO)
    dry = x[pitch.HALO:-pitch.HALO]
    if not np.any(abs(delta)>.005):
        return dry.copy(), dry
    hz = np.where(midi>0,440*2**((midi-69)/12),0.)
    # 编辑区截开相位积分，以免前面改动后，未编辑的后半句也出现相位变化。
    hz[~mask] = 0
    pulses,_ = pitch.schedule(hz,None,lambda *_:None,steps=delta)
    out = pitch.synthesize(x,pulses)
    if len(out)!=length or not np.isfinite(out).all():
        raise ValueError('人声合成异常，请还原当前句后重试。')
    return out,dry


def preview(folder,score,edits,index,kind):
    with sf.SoundFile(folder/'02-vocal.wav') as src:
        render = _render_pitch if kind == "mix_before" else render_phrase
        wet,dry = render(src,score,edits,score.phrases[index])
    if kind in ("mix", "mix_before"):
        with sf.SoundFile(folder/'03-instrumental.wav') as backing:
            backing.seek(score.phrases[index].start * H)
            music = backing.read(len(wet))
        wet = wet + music
        dry = dry + music
    if kind == 'ab':
        # 同一增益 A/B，中间留 220ms，两个段落均做极短防爆音淡化。
        y = np.vstack((dry,np.zeros((round(.22*SR),2)),wet))
        bounds = (0,len(y)-len(wet))
    else:
        y = (dry if kind=='before' else wet).copy()
        bounds = (0,)
    for i in bounds:
        fade = np.linspace(0,1,min(350,len(dry)//2))[:,None]
        y[i:i+len(fade)] *= fade
        y[i+len(dry)-len(fade):i+len(dry)] *= fade[::-1]
    y *= min(1.,.88/max(1.e-8,np.max(abs(wet)),np.max(abs(dry))))
    buf = io.BytesIO()
    sf.write(buf,y,SR,format='WAV',subtype='PCM_16')
    return buf.getvalue(),round(1000*len(dry)/SR)


def export(folder,score,edits,report, *, vocal=None):
    target = folder/'03b-graphic.wav'
    with sf.SoundFile(vocal or folder/'02-vocal.wav') as src, sf.SoundFile(
            target,'w',SR,2,subtype='FLOAT') as dst:
        def copy_to(stop):
            while dst.tell()<stop:
                report(None,None)
                src.seek(dst.tell())
                part = src.read(min(stop-dst.tell(),SR*5),dtype='float32')
                if not len(part):
                    raise IOError('原人声缓存已被截断')
                dst.write(part)
        for i,q in enumerate(score.phrases):
            report(63+4*i/len(score.phrases),'按编辑结果合成人声')
            copy_to(q.start*H)
            dst.write(render_phrase(src,score,edits,q)[0])
        copy_to(score.samples)
        if dst.tell()!=score.samples:
            raise ValueError('编辑后的采样数与人声不一致')
    (folder/'edits.json').write_text(json.dumps(asdict(edits),ensure_ascii=False),encoding='utf8')
    return target
