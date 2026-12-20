"""与 Qt 解耦的任务入口。只有全部处理成功才发布文件。"""
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from datetime import datetime
import json
import shutil
import tempfile
import uuid

from . import media, blocks, separate, dsp, finish
from .settings import Settings, PitchSettings, Effects, Rack, EFFECT_PRESETS, RACK_PRESETS, CRYSTAL, SOFT, MASTER_TARGET, preset_tuning


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Job:
    source: Path
    destination: Path
    preset: str
    params: Settings
    keep: bool = False
    tuning: PitchSettings | None = None
    effects: Effects | None = None
    rack: Rack | None = None

    def __post_init__(self):
        if self.rack is None:
            object.__setattr__(self, "rack", RACK_PRESETS[self.preset] if self.preset in (SOFT, CRYSTAL) else Rack())
        if self.tuning is None:
            object.__setattr__(self,"tuning",preset_tuning(self.preset))
        if self.effects is None:
            object.__setattr__(self,"effects",EFFECT_PRESETS.get(self.preset,Effects()))


@dataclass
class Result:
    path: Path
    cache: Path | None
    peak: float
    wave: list
    video: bool


@dataclass(frozen=True)
class MasterJob:
    source: Path
    destination: Path
    keep: bool = False


def run(job, notify, cancelled=lambda: False, *, editor=None):
    last = -1
    mastering = isinstance(job, MasterJob)

    def report(value, message):
        nonlocal last
        if cancelled():
            raise Cancelled("任务已取消")
        if message:
            last = max(last, int(value))
            notify(last, message)

    report(0, "检查文件与运行环境")
    if not mastering:
        job.params.validate()
        job.tuning.validate()
        job.effects.validate()
        job.rack.validate()
    source = job.source.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"无法找到原文件：{source}")
    media.binary("ffmpeg")
    info = media.probe(source)
    kind = "视频" if info.video else "音频"
    report(1, f"{kind} · 音轨 {info.audio['index']} · {info.audio['codec_name']} · "
              f"{info.audio.get('sample_rate', '?')} Hz")
    dest = job.destination.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    action = "母带" if mastering else "修音"
    name = f"{source.stem[:64]}_{action}_{stamp}_{uuid.uuid4().hex[:6]}"
    final = dest / (name + media.suffix(source, info))
    folder = Path(tempfile.mkdtemp(prefix="VocalDesk-", dir=dest))
    stage = folder / ("output" + final.suffix)
    try:
        if job.keep:
            report(1, f"保留中间缓存 · {folder}")
            if mastering:
                settings = {"mode": "mastering", "target_lufs": MASTER_TARGET}
            else:
                settings = {"preset": job.preset, "rack": asdict(job.rack), "params": asdict(job.params),
                            "tuning": asdict(job.tuning), "effects": asdict(job.effects)}
            settings["source"] = str(source)
            (folder / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf8")
        wav = media.extract(source, info, folder, report)
        if not mastering:
            model = separate.ensure_model(report)
            separate.separate(wav, folder/"02-vocal.wav", folder/"03-instrumental.wav", model, report)
            if not job.keep and wav.parent == folder:
                wav.unlink(missing_ok=True)
        if mastering:
            master = finish.master(wav, MASTER_TARGET, report, standalone=True)
        elif editor is None:
            master = blocks.process(folder, job.params, report, job.tuning, job.effects, job.preset,
                                    release=not job.keep, rack=job.rack)
        else:
            from . import visual_audio
            score = replace(visual_audio.analyze(folder, report), stable=job.rack.stable)
            report(63, "图形化修音 · 等待确认")
            edits = editor(folder, score)
            if edits is None:
                raise Cancelled("已退出图形化修音")
            report(63,"准备合成音高")
            tuned = visual_audio.export(folder,score,edits,report)
            if not job.keep:
                (folder/"02-vocal.wav").unlink(missing_ok=True)
            del score, edits
            def dsp_progress(value,msg):
                report(67+(value-57)*18/28 if value is not None else None,msg)
            master = blocks.process(folder,job.params,dsp_progress,job.tuning,job.effects,job.preset,
                                    edited=tuned,release=not job.keep,rack=job.rack)
            if job.keep:
                (folder/"settings.json").write_text(json.dumps({
                    "preset":job.preset,"rack":asdict(job.rack),"params":asdict(job.params),
                    "effects":asdict(job.effects),"tuning":{"mode":"graphical","file":"edits.json"},
                    "source":str(source)
                },ensure_ascii=False,indent=2),encoding="utf8")
        if info.video:
            peak, wave = media.mux(source, info, master, stage, folder, report)
        else:
            report(94, "检查 WAV 母带峰值")
            peak, wave = blocks.analyze(master)
            if peak > dsp.CEILING:
                raise RuntimeError("母带峰值复检未通过")
            if job.keep:
                shutil.copyfile(master, stage)
            else:
                stage = master
        report(99, "保存成品")
        if final.exists():
            raise FileExistsError("输出文件已存在，请重试")
        stage.rename(final)
    finally:
        if not job.keep:
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                notify(last, f"未能清理缓存 {folder} · {exc}")
    notify(100, f"{action}完成")
    return Result(final, folder if job.keep else None, peak, wave, bool(info.video))
