"""两套强对比预设。亮度跟随齿音活动，长混响与干声独立调节。"""
from functools import lru_cache
import numpy as np
from scipy import signal
from . import studio,dsp
from .settings import SR,CLOSE,HALL


def vocal(x, params, effects, preset):
    voice=studio.voice(x,params,effects)
    if preset not in (CLOSE,HALL):
        return voice
    # 以声道共用的齿音检测器控制亮度，限制连续尖锐辅音。
    high=studio.band(voice,5100,11200)
    balance=studio.level(high)-studio.level(voice)
    attack=studio.smooth(np.clip((balance+14.)/10.,0,1),13)
    curve=studio.curve(-3.5*attack,len(voice))
    voice=voice+high*(curve-1)
    if not effects.exciter:
        return voice
    # 高频激励之外增加有声区的清晰度，强齿音处自动减小。
    lift=studio.curve((1-attack)*2.8*effects.exciter/100.,len(voice))
    return voice + studio.band(voice,5600,15200)*(lift-1)


@lru_cache(maxsize=1)
def plate_ir():
    """生成左右去相关的高密度响应，约 2.6 秒衰减 60 dB，60 ms 预延迟。"""
    rng=np.random.default_rng(8064)
    t=np.arange(round(SR*2.6))/SR
    noise=rng.normal(size=(len(t),2))
    # 保持左右平衡，缩短最高频尾巴，避免残留尖锐齿音。
    warm=studio.band(noise,250,4400)
    sheen=studio.band(noise,4400,10500)
    tail=warm*np.exp(-6.908*t[:,None]/2.6)+.7*sheen*np.exp(-6.908*t[:,None]/1.55)
    tail*=np.minimum(1,t/.02)[:,None]
    tail/=np.sqrt((tail**2).sum(axis=0))
    return np.pad(tail,((round(.060*SR),0),(0,0)))


def ambience(x,wet,preset):
    if preset!=HALL:
        return dsp.room(x,wet)
    if not wet:
        return x
    # 保留中置干声。侧面早期反射和渐散的回声让收尾更明显。
    source=np.repeat(np.mean(x,axis=1,keepdims=True),2,axis=1)
    late=signal.oaconvolve(source,plate_ir(),axes=0)[:len(x)]
    early=studio.band(source,230,6900)
    reflection=np.zeros_like(late)
    for ms,left,right in [(75,.24,.08),(114,.07,.23),(262,.42,.15),
                          (373,.14,.39),(524,.26,.07),(746,.08,.18)]:
        delay=round(SR*ms/1000)
        if len(x)>delay:
            reflection[delay:]+=early[:-delay]*np.array([left,right])
    activity=np.clip((studio.level(x)+49)/26,0,1)
    duck=studio.curve(-4.8*studio.smooth(activity,49),len(x))
    return (1-wet)*x+wet*duck*(1.08*late+reflection)


def master(x, music, params, preset):
    if preset==CLOSE:
        music=music*dsp.gain(-6.)
    return dsp.mix(x,music,params)
