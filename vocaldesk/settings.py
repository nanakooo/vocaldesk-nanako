"""所有滑块共享一张规格表，避免界面和算法各维护一套默认值。"""
from dataclasses import dataclass, fields
from pathlib import Path
import os
import sys

SR = 44100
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
    Spec("高通滤波", 60, 150, 5, "滤掉低频震动，声音偏薄时调低", "Hz"),
    Spec("降噪", 0, 1, .05, "轻度削弱持续底噪，出现水声时调低"),
    Spec("去齿音", 0, 1, .05, "仅在 5–9 kHz 能量突出时衰减"),
    Spec("厚度 · 250 Hz", -6, 3, .5, "峰值均衡，Q = 1.4。声音浑浊时调低", "dB"),
    Spec("清晰 · 3.5 kHz", -3, 6, .5, "峰值均衡，Q = 1.0。咬字不清时调高", "dB"),
    Spec("空气 · 11 kHz", -3, 8, .5, "高架均衡。高音刺耳时调低", "dB"),
    Spec("压缩力度", 0, 1, .05, "起音 15 ms，释放 120 ms。网感预设精确使用 0.48"),
    Spec("混响干湿比", 0, .40, .01, "短房间混响，预延迟 25 ms，衰减约 1 秒"),
    Spec("人声增益", -6, 6, .5, "相对于伴奏调整人声电平", "dB"),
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
    "流行通用": "自然通透，保留演唱的强弱起伏",
    "网感歌手": "突出咬字与光泽，适合耳机和短视频",
    CUSTOM: "人声靠前，轻混响，突出清亮的咬字与气息",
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
    ("高频激励", "补充高频泛音，齿音明显时调低"),
    ("动态 EQ", "浑浊或刺耳时，自动收敛对应频段"),
    ("人声音量自动化", "平衡轻重句，静音时不抬底噪"),
    ("轻微饱和", "增加谐波厚度，柔化大动态峰值"),
    ("并行压缩", "混入强压缩人声，托住轻声细节"),
    ("伴奏动态避让", "演唱时让出伴奏中与咬字重叠的频段"),
)

CLOSE = "声卡近唱"
HALL = "空灵现场"
PRESETS.update({
    CLOSE: Settings(125, .10, .55, -4.5, 4.5, 7.5, .55, .04, 5.5),
    HALL: Settings(100, .10, .55, -2.5, 2.5, 6.5, .45, .40, 4.5),
})
EFFECT_PRESETS.update({
    CLOSE: Effects(78, 45, 45, 5, 32, 75),
    HALL: Effects(65, 35, 35, 5, 20, 25),
})
DESCRIPTIONS.update({
    CLOSE: "近场 · 伴奏额外降低 6 dB，突出贴耳感与气息",
    HALL: "现场 · 2.6 秒立体声长混响，演唱时收低湿声",
})


def preset_tuning(name):
    """各内置预设的默认音准设置：近唱与现场默认保留原唱音高。"""
    return PitchSettings(enabled=name not in (CLOSE, HALL), strength=65 if name == CUSTOM else 70)
