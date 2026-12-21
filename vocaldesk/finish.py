"""人声修饰与全曲响度。所有包络左右声道联动，不改变样本数。"""
from dataclasses import replace
import numpy as np
from scipy import ndimage,signal
import soundfile as sf
from . import dsp,studio,live
from .settings import SR

def ramp(x,a,b):
    return np.clip((x-a)/(b-a),0.,1.)

def db(x):
    return 10*np.log10(np.maximum(x,1.e-14))

def detect(x):
    """40 ms 窗，10 ms 跳。用周期性过滤弱元音，以持续时间区分多数辅音和吸气。"""
    mono=x.mean(axis=1)
    # 若左右相消则改用左声道检测。
    if np.mean(mono**2)<.04*np.mean(x**2):
        mono=x[:,0]
    f,t,z=signal.stft(mono,SR,nperseg=1764,noverlap=1323,nfft=2048)
    power=abs(z)**2
    def energy(lo,hi):
        return np.sum(power[(f>=lo)&(f<hi)],axis=0)
    level=db(energy(90,15400))
    bass=db(energy(90,1000))-level
    hiss=db(energy(4700,13800))-level
    upper=db(energy(8650,14500))-level
    presence=db(energy(3400,6500))-level
    # 谐波音的自相关强，辅音与吸气的周期相关性弱。
    ac=np.fft.irfft(power,axis=0)
    periodic=ac[45:480].max(0)/np.maximum(ac[0],1.e-12)
    ref=ndimage.maximum_filter1d(ndimage.gaussian_filter1d(level,3),size=161)
    voice=ramp(periodic,.32,.68)*ramp(bass,-19,-6)
    valid=ramp(level,-72,-56)
    noise=(1-voice)*ramp(-bass,5,14)*valid
    # 必须低于邻近主唱，且不能是强而短的高频擦音。
    possible=noise*ramp(ref-level,7,15)*ramp(-hiss,2,8)*ramp(-level,21,31)
    possible*=ramp(ref,-53,-32)
    regions=ndimage.binary_closing(possible>.19,iterations=2)
    spans=np.flatnonzero(np.diff(np.r_[False,regions,False].astype(int))).reshape(-1,2)
    inhale=np.zeros_like(level)
    for a,b in spans:
        if b-a>=9:
            strength=np.clip((b-a-6)/7,.3,1.)
            inhale[a:b]=strength*np.maximum(possible[a:b],.7*np.median(possible[a:b]))
    inhale=ndimage.gaussian_filter1d(ndimage.maximum_filter1d(inhale,5),1.65)
    # 双区动态检测。高频相对占比是主指标，高强度辅音在绝对电平不高时也可触发。
    s1=np.maximum(ramp(hiss,-15,-3),.78*ramp(presence,-10,-2))
    s2=np.maximum(ramp(upper,-21,-7),.67*ramp(hiss,-11,-2))
    gate=valid*(.35+.65*ramp(-bass,3,13))*(1-.64*voice)
    def env(a):
        return ndimage.gaussian_filter1d(ndimage.maximum_filter1d(a*gate,3),1.05)
    return t,inhale,env(s1),env(s2),voice*valid,level,ref

def contour(t,v,n):
    return np.interp(np.arange(n)/SR,t,v)[:,None]

def suppress_plosives(x, amount):
    """短促的低频冲击才触发衰减，保持持续低音和同一时刻的高频咬字。"""
    if not amount or len(x) < 1764:
        return x
    sos = signal.butter(4, 160, fs=SR, output="sos")
    bass = signal.sosfiltfilt(sos, x, axis=0)
    low = studio.level(bass)
    rest = studio.level(x - bass)
    baseline = ndimage.median_filter(low, 31, mode="constant", cval=-120)
    contrast = low - baseline
    possible = (low > -46) & (low - rest > 3) & (contrast > 6)
    # 合并短暂中断的冲击，避免把一口气切成多个触发点。
    possible = ndimage.maximum_filter1d(possible, 3, mode="nearest")
    possible = ndimage.minimum_filter1d(possible, 3, mode="nearest")
    spans = np.flatnonzero(np.diff(np.r_[False, possible, False])).reshape(-1, 2)
    envelope = np.zeros_like(low)
    for start, end in spans:
        if end - start > 13:
            continue
        envelope[start:end] = ramp(np.max(contrast[start:end]), 6, 16)
    if not envelope.any():
        return x
    envelope = ndimage.gaussian_filter1d(ndimage.maximum_filter1d(envelope, 3), .7)
    return x + bass * (studio.curve(-22 * amount / 100 * envelope, len(x)) - 1)


def clean(x,p,rack):
    x = suppress_plosives(x, rack.plosive)
    if not rack.inhale or len(x)<1764:
        return dsp.clean(x,p)
    t,inhale,*_=detect(x)
    # 先估计底噪，再压低吸气，避免衰减后的吸气干扰底噪估计。
    return dsp.clean(x,p)*dsp.gain(contour(t,-20*rack.inhale/100*inhale,len(x)))

def multiband(x,r):
    if not (r.low or r.middle or r.high) or len(x)<40:
        return x
    def lp(hz):
        sos=signal.butter(2,hz,fs=SR,output='sos')
        return signal.sosfiltfilt(sos,x,axis=0)
    lo,body=lp(250),lp(4000)
    y=x.astype('d',copy=True)
    for band,amt,threshold in ((lo,r.low,-25),(body-lo,r.middle,-22),(x-body,r.high,-31)):
        if not amt:
            continue
        level=studio.level(band)
        over=np.maximum(0,level-threshold)
        gain=-np.minimum(9.,over*.68)*amt/100
        gain=studio.smooth(ndimage.minimum_filter1d(gain,4),2*10)
        y+=band*(studio.curve(gain,len(x))-1)
    return y

def voice(x,p,fx,preset,r):
    eq=[dsp.eq_band(b.hz,b.db,b.q) for b in r.bands if b.db]
    if eq:
        x=signal.sosfilt(np.array(eq),x,axis=0)
    y=multiband(live.vocal(x,p,fx,preset),r)
    if len(x)<1764 or not (r.air or r.breath or r.silk):
        return y
    t,_,low,high,v,lvl,ref=detect(y)
    # 气声增强要求有人声谐波，且辅音检测器没有触发。
    safe=ndimage.gaussian_filter1d(v*(1-np.maximum(low,high)),2)
    if r.air:
        gain=contour(t,9*r.air/100*safe,len(y))
        y=y+studio.band(y,9650,14500)*(dsp.gain(gain)-1)
    if r.breath:
        gain=contour(t,6*r.breath/100*safe*(.45+.55*ramp(ref-lvl,1,9)),len(y))
        y=y+studio.band(y,5400,10400)*(dsp.gain(gain)-1)
    if r.silk:
        # 激励、EQ 和补偿增益之后再做一次选择性衰减，避免把整句压暗。
        f,_,z=signal.stft(y.T,SR,nperseg=1764,noverlap=1323,nfft=2048)
        first=ramp(f,3150,4850)*(1-ramp(f,7100,9600))
        second=ramp(f,7100,9600)*(1-ramp(f,14100,16900))
        reduction=first[:,None]*low*13+second[:,None]*high*14
        z*=dsp.gain(-reduction*r.silk/100)[None,:,:]
        _,y=signal.istft(z,SR,nperseg=1764,noverlap=1323,nfft=2048)
        y=y.T[:len(x)]
    return y

def room(x,p,preset,r):
    y=live.ambience(x,p.wet,preset)
    if not r.focus:
        return y
    mid=y.mean(axis=1,keepdims=True)
    return mid+(y-mid)*(1-r.focus/100)

def stabilize(hz,amount):
    """对长音局部慢漂移施加反向补偿，快速滑音与短音不处理。"""
    if not amount or len(hz)<26:
        return np.zeros(len(hz))
    m=69+12*np.log2(np.maximum(hz,1)/440.)
    center=ndimage.gaussian_filter1d(m,3.8,mode='nearest')
    stable=(ndimage.maximum_filter1d(m,21)-ndimage.minimum_filter1d(m,21))<1.1
    diff=ndimage.gaussian_filter1d(m,1.1)-ndimage.gaussian_filter1d(m,10.)
    gate=ndimage.gaussian_filter1d(stable.astype(float),2)
    gate*=1-ramp(abs(np.gradient(center)),.03,.095)
    return -np.clip(diff,-.32,.32)*gate*amount/100

def measure(file,report):
    """44.1 kHz 双声道 K 加权，400 ms 窗，100 ms 步进，绝对与相对门限。"""
    sos=np.array([[1.530841230050347,-2.650979995154729,1.169079079921586,1,-1.663655113256020,.712595428073225],
                  [1,-2,1,1,-1.989169673629795,.989199035787039]])
    state=np.zeros((2,2,2))
    powers=[]
    hop=SR//10
    with sf.SoundFile(file) as src:
        for block in src.blocks(blocksize=hop*50):
            report(None,None)
            y,state=signal.sosfilt(sos,block,axis=0,zi=state)
            y=np.sum(y**2,axis=1)
            if not powers and len(y)<4*hop:
                powers=[y.mean()]*4
                break
            n=len(y)//hop
            powers.extend(y[:n*hop].reshape(n,hop).mean(axis=1))
    if not powers:
        return None
    blocks=np.convolve(powers,np.ones(4)/4,mode='valid')
    levels=db(blocks)-.691
    active=levels>-70
    if not active.any():
        return None
    gate=db(blocks[active].mean())-.691-10
    return float(db(blocks[active & (levels>=gate)].mean())-.691)

def master(file,target,report, *, standalone=False):
    if not target:
        return file
    if standalone:
        report(12, "分析整轨响度")
    level=measure(file,report)
    if level is None and not standalone:
        return file
    boost = 0. if level is None else target - level
    if not standalone:
        boost = float(np.clip(boost, -18, 8))
    start_pct = 45 if standalone else 84
    title = (f"母带限幅 · 输入 {level:.1f} LUFS，目标 {target} LUFS" if level is not None
             else "母带限幅 · 音量低于响度门限，保留原增益")
    report(start_pct, title)
    fast = target > -10
    dest = _limit_master(file, dsp.gain(boost), report, fast, title if standalone else None)
    if fast and level is not None:
        # 限幅会降低实际响度。只从原混音补偿一次，避免反复压缩成品。
        measured = measure(dest, report)
        if measured is not None and target - measured > .4 and boost < 8:
            boost = min(8, boost + min(2., 1.5 * (target - measured)))
            report(84, "复测响度 · 补偿限幅造成的音量损失")
            dest = _limit_master(file, dsp.gain(boost), report, fast)
    return dest


def _limit_master(file, gain, report, fast, progress_title=None):
    # 4 倍过采样限幅，用前后文覆盖磁盘边界。输出仍为原始采样率和精确长度。
    dest=file.with_name('07b-loud.wav')
    with sf.SoundFile(file) as src,sf.SoundFile(dest,'w',SR,2,subtype='PCM_24') as out:
        for pos in range(0,len(src),SR*3):
            if progress_title:
                report(45 + 39*pos/len(src), progress_title)
            else:
                report(None,None)
            start=max(0,pos-SR)
            src.seek(start)
            x=src.read(min(len(src)-start, pos+4*SR-start))
            x *= gain
            if not np.isfinite(x).all():
                raise ValueError("音轨含无效采样")
            up=signal.resample_poly(x,4,1,axis=0)
            peaks=np.max(abs(up.reshape(-1,4,2)),axis=(1,2))
            # 将采样间峰值送入原有前瞻限幅器，额外预留编码余量。
            carrier=np.column_stack((peaks,peaks))
            carrier/=dsp.gain(-.65)
            ratio=dsp.limit(carrier, fast=fast)[:,0]/np.maximum(carrier[:,0],1.e-14)
            ratio=np.where(peaks<1.e-12,1,ratio)
            y=dsp.limit(x*ratio[:,None])
            out.write(y[pos-start:pos-start+min(3*SR,len(src)-pos)])
    return dest
