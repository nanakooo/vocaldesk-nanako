"""所有滑块共享一张规格表，避免界面和算法各维护一套默认值。"""
from dataclasses import dataclass, fields
from pathlib import Path
import os
import sys

SR = 44100
MASTER_TARGET = -14
MASTER_TARGETS = range(-20, -7)
MODEL = "UVR-MDX-NET-Voc_FT.onnx"
MODEL_URL = "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/" + MODEL
SHA256 = "534b2070fcc7df514b13ef660dc8cbb328679c2374d04354a5c42bb14ecce111"
HOME = Path(os.environ.get("VOCALDESK_HOME", Path.home() / ".vocaldesk")).expanduser()
FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    # 打包后 ROOT 指向 exe 所在目录（bin、models 放在这里），RESOURCE 指向只读资源目录。
    ROOT = Path(sys.executable).resolve().parent
    RESOURCE = Path(getattr(sys, "_MEIPASS", ROOT))
else:
    ROOT = Path(__file__).resolve().parents[1]
    RESOURCE = ROOT


@dataclass(frozen=True)
class Settings:
    hpf: int
    noise: float
    deess: float
    body: float
    presence: float
    air: float
    compression: float
    wet: float
    vocal_db: float

    def validate(self):
        for field, spec in zip(fields(self), SPECS, strict=True):
            value = getattr(self, field.name)
            if not spec.low <= value <= spec.high:
                raise ValueError(f"{spec.label} 超出范围")
            k = (value - spec.low) / spec.step
            if abs(k - round(k)) > 1e-6 and not (field.name == "compression" and value == .48):
                raise ValueError(f"{spec.label} 步长错误")


@dataclass(frozen=True)
class Spec:
    label: str
    low: float
    high: float
    step: float
    hint: str
    unit: str = ""

    @property
    def ticks(self):
        return round((self.high - self.low) / self.step)

    def from_tick(self, tick):
        return round(self.low + tick * self.step, 2)

    def display(self, value):
        if self.unit == "Hz":
            return f"{value:.0f} Hz"
        if self.unit == "dB":
            return f"{value:+.1f} dB"
        return f"{value:.2f}"


SPECS = (
    Spec("高通滤波", 60, 150, 5, "听到低沉的隆隆声或麦克风震动，就往上调。人声变薄时往回调。", "Hz"),
    Spec("降噪", 0, 1, .05, "有持续的风扇声或底噪，就加一点。听起来像隔着水、尾音变碎时调低。"),
    Spec("去齿音", 0, 1, .05, "唱到「s」「sh」时有刺耳的嘶声，就调高。咬字变含糊时调低。"),
    Spec("厚度 · 250 Hz", -6, 3, .5, "人声单薄就加一点。听起来闷、像蒙了一层布，就减一点。", "dB"),
    Spec("清晰 · 3.5 kHz", -3, 6, .5, "听不清字头就加一点。字头太尖或人声太冲，就减一点。", "dB"),
    Spec("空气 · 11 kHz", -3, 8, .5, "想让声音更轻亮、有一点细微的高音光泽，就加一点。听着发亮刺耳时往回调。", "dB"),
    Spec("压缩力度", 0, 1, .05, "大声的字突然冒出来、小声的字听不见，就加一点。演唱没了强弱起伏时调低。"),
    Spec("混响干湿比", 0, .40, .01, "调高会多一点房间回声，让人声听起来更有空间。想更贴近、或回声盖住字时，就调低。0 表示关闭。"),
    Spec("人声增益", -6, 6, .5, "整段人声都被伴奏盖住，就往上调。人声盖过伴奏，就往下调。0 dB 表示保持原来的音量。", "dB"),
)
PRESETS = {
    "流行通用": Settings(85, .25, .35, -2.5, 2, 2.5, .35, .08, 1.5),
    "网感歌手": Settings(95, .30, .45, -3, 3, 3.5, .48, .13, 2.5),
}


def compressor_params(c):
    return -10 - 16*c, 1.5 + 3*c, .015, .120, 3*c


ROOT_NOTES = ("C", "C♯ / D♭", "D", "D♯ / E♭", "E", "F",
              "F♯ / G♭", "G", "G♯ / A♭", "A", "A♯ / B♭", "B")
SCALES = {"十二平均律": tuple(range(12)),
          "大调": (0, 2, 4, 5, 7, 9, 11),
          "自然小调": (0, 2, 3, 5, 7, 8, 10)}

PITCH_HINTS = (
    ("自动纠正跑调", "轻微唱偏时，把稳定的音拉向附近的目标音。想保留原唱音高就关闭。只想改几个音时可以用图形化修音。"),
    ("目标音阶", "不知道伴奏是什么调，先用「十二平均律」，软件会就近找音。知道是大调或自然小调时，再按歌曲选。"),
    ("歌曲主音", "选歌曲调名里的那个音，例如 C 大调选 C。只有选大调或自然小调时才需要设置。"),
    ("修正力度", "越高越靠近目标音。轻微跑调可以从中间试起。声音发直或像电子音就调低。0% 保留原音高。"),
)
GRAPHICAL_HINTS = (
    ("半音吸附", "打开后，拖动音符会停在琴键对应的音高。想只挪一小点时关掉。"),
    ("修准力度", "只影响点过自动修准的音符。越高越贴近标准音，手动拖动的位置会保留。"),
    ("自然度 / 保留颤音", "想保留尾音的抖动和原唱味道，就调高。尾音抖得太明显时可以稍微调低。"),
    ("滑音衔接", "两个音接起来太生硬时调高。换音听起来拖沓时调低。"),
)


@dataclass(frozen=True)
class PitchSettings:
    enabled: bool = True
    strength: int = 70
    scale: str = "十二平均律"
    root: int = 0

    @property
    def active(self):
        return self.enabled and self.strength > 0

    @property
    def description(self):
        if not self.active:
            return "关闭"
        key = "" if self.scale == "十二平均律" else ROOT_NOTES[self.root] + " "
        return f"{key}{self.scale} · {self.strength}%"

    def validate(self):
        if (self.scale not in SCALES or self.root not in range(12)
                or self.strength not in range(101)):
            raise ValueError("音准修正参数超出范围")


CUSTOM = "自定义"
PRESETS[CUSTOM] = Settings(100, .20, .45, -3., 3., 4., .50, .06, 2.)
DESCRIPTIONS = {
    "流行通用": "不知道选哪套时从这里开始，保留自然的强弱起伏。",
    "网感歌手": "想让字更清楚、声音更亮时用，适合短视频。",
    CUSTOM: "人声靠前，带一点回声，适合在此基础上自己微调。",
}


@dataclass(frozen=True)
class Effects:
    """六个独立强度百分比，零表示完整旁通该模块。"""
    exciter: int = 0
    dynamic: int = 0
    rider: int = 0
    saturation: int = 0
    parallel: int = 0
    duck: int = 0

    def validate(self):
        for key in fields(self):
            if getattr(self,key.name) not in range(101):
                raise ValueError("进阶效果必须在 0～100% 之间")


EFFECT_PRESETS = {
    "流行通用": Effects(),
    "网感歌手": Effects(),
    CUSTOM: Effects(18, 40, 35, 10, 15, 35),
}
EFFECT_LABELS = (
    ("高频激励", "声音发暗时加一点，让它更亮。嘶声或尖锐感变明显就调低。"),
    ("动态 EQ", "人声只有某些字特别闷或特别刺时加一点，让软件只在这些地方收一收。"),
    ("人声音量自动化", "有些句太轻、有些句太响时调高。想保留轻唱和重唱的反差，就调低。"),
    ("轻微饱和", "想让声音多一点暖厚感时加一点。听着发糙时往回调。"),
    ("并行压缩", "轻声的咬字容易听不见时加一点，让细节更容易听到。听起来太挤时调低。"),
    ("伴奏动态避让", "唱歌时伴奏盖住字，就加一点。只在有歌声时让出一部分声音，导出后听效果。"),
)

CLOSE = "声卡近唱"
HALL = "空灵现场"
CRYSTAL = "水晶通透"
SOFT = "成全 · 柔亮"
PRESETS.update({
    CLOSE: Settings(125, .10, .55, -4.5, 4.5, 7.5, .55, .04, 5.5),
    HALL: Settings(100, .10, .55, -2.5, 2.5, 6.5, .45, .40, 4.5),
    CRYSTAL: Settings(80, .10, .35, 0., .5, 7.5, .50, .06, 1.),
    SOFT: Settings(80, .10, .35, 1., -.5, 2.5, .40, .08, -1.),
})
EFFECT_PRESETS.update({
    CLOSE: Effects(78, 45, 45, 5, 32, 75),
    HALL: Effects(65, 35, 35, 5, 20, 25),
    CRYSTAL: Effects(55, 25, 35, 10, 20, 15),
    SOFT: Effects(32, 25, 30, 8, 18, 12),
})
DESCRIPTIONS.update({
    CLOSE: "像贴近麦克风唱，伴奏更轻，气息更明显。",
    HALL: "像在较大的场地演唱，回声拖得更长。",
    CRYSTAL: "让暗一点的人声更明亮，歌词听起来更集中。",
    SOFT: "声音更柔和，压低尖嘶声和换气声，保留轻唱细节。",
})


@dataclass(frozen=True)
class Band:
    hz: int
    db: float
    q: float

    def validate(self):
        if not (60 <= self.hz <= 16000 and -9 <= self.db <= 9 and .3 <= self.q <= 5):
            raise ValueError("均衡器参数超出范围")


RACK_LABELS = {
    "plosive": ("喷麦抑制", "唱到「P」「B」时突然砰一声，就调高。人声的低音变薄时往回调。"),
    "inhale": ("吸气抑制", "两句之间的吸气太抢耳时调高。想保留自然换气时调低。"),
    "silk": ("加强去齿音", "调亮音色以后仍有「s」「sh」的尖嘶声时加一点。字头变软时调低。"),
    "air": ("空气感", "想让轻声的高音更透亮时加一点。听起来太亮时调低。"),
    "breath": ("气声增强", "想听清带气的轻唱细节时加一点。句子间的吸气太响要调「吸气抑制」。"),
    "focus": ("人声聚焦", "人声和回声听起来太散时调高，让它们更靠中间。想要更宽的空间感就调低。"),
    "stable": ("长音稳定", "一个音拖长后慢慢偏走时加一点。需开启自动纠音，画布里只影响自动修准的音符。"),
    "low": ("低频压缩", "只有个别字低音突然轰起来时加一点。人声变薄时调低。"),
    "middle": ("中频压缩", "有几个字突然特别冲时加一点。声音听起来太平时调低。"),
    "high": ("高频压缩", "偶尔冒出很尖的字头时加一点。觉得字头变钝时调低。"),
}

EQ_HINTS = (
    ("频率 Hz", "决定调声音的哪一部分。数值小偏低沉，中间影响音色和咬字，数值大偏明亮。"),
    ("增益 dB", "决定这部分声音加多少或减多少。正数加，负数减，0 表示关闭这一段。"),
    ("宽度 Q", "决定顺带影响多少相邻的声音。数值小会调得更宽，数值大只动一小片。不确定就先用默认。"),
)
RACK_MASTER_HINT = "导出时统一整首歌的音量。LUFS 表示听起来有多响，−12 通常比 −16 响。软件会压住过响的瞬间，所以成品可能达不到目标。"
ONE_CLICK_MASTER_HINT = f"手头已有混好的音频或视频，只想统一整首的音量时用。目标为 {MASTER_TARGET} LUFS，会压住过高的瞬间音量。"
REFERENCE_HINT = "选一段主唱清楚的参考音视频，可匹配人声音色、强弱、人声与伴奏的比例和整曲响度。内置参考只匹配音色与压缩。"


@dataclass(frozen=True)
class Rack:
    """录音室参数。默认构造为完全旁通，保证旧的脚本调用结果不变。"""
    inhale: int = 0
    silk: int = 0
    air: int = 0
    breath: int = 0
    focus: int = 0
    low: int = 0
    middle: int = 0
    high: int = 0
    stable: int = 0
    bands: tuple = (Band(300, 0, 1), Band(2000, 0, 1.2), Band(4100, 0, 1.4), Band(10800, 0, 1.7))
    target: int = 0
    plosive: int = 0

    def validate(self):
        for key in RACK_LABELS:
            if getattr(self, key) not in range(101):
                raise ValueError("录音室参数超出范围")
        if self.target not in (0, *MASTER_TARGETS) or len(self.bands) != 4:
            raise ValueError("响度目标或均衡器配置无效")
        for band in self.bands:
            band.validate()


RACK_PRESETS = {key: Rack(inhale=60, silk=40, plosive=55) for key in PRESETS}
RACK_PRESETS[CRYSTAL] = Rack(68, 57, 56, 25, 65, 20, 24, 24, 28,
    (Band(260, 1.5, 1.2), Band(1950, 3.5, 1.3), Band(4100, -3., 1.5), Band(10800, 2., 1.7)), -14, plosive=55)
RACK_PRESETS[SOFT] = Rack(88, 69, 34, 25, 58, 18, 30, 20, 26,
    (Band(270, 1.5, 1.3), Band(440, -2., 1.6), Band(2060, 3., 1.1), Band(9600, 2., 1.6)), -13, plosive=55)


def preset_tuning(name):
    """各内置预设的默认音准设置：近唱与现场默认保留原唱音高。"""
    return PitchSettings(enabled=name not in (CLOSE, HALL),
                         strength=65 if name in (CUSTOM, CRYSTAL) else 60 if name == SOFT else 70)
