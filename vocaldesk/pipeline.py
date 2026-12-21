"""与 Qt 解耦的任务入口。只有全部处理成功才发布文件。"""
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from datetime import datetime
import json
import shutil
import tempfile
import uuid

from . import media, blocks, separate, dsp, finish
from .score import Score, Edits
from .settings import Settings, PitchSettings, Effects, Rack, EFFECT_PRESETS, RACK_PRESETS, CRYSTAL, SOFT, MASTER_TARGET, preset_tuning


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class AppliedPitch:
    source_stamp: str
    score: Score
    edits: Edits
    revision: str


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
    preview_dir: Path | None = None
    applied_pitch: AppliedPitch | None = None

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


def _source_info(path, report):
    source = path.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"无法找到原文件：{source}")
    media.binary("ffmpeg")
    info = media.probe(source)
    kind = "视频" if info.video else "音频"
    report(1, f"{kind} · 音轨 {info.audio['index']} · {info.audio['codec_name']} · "
              f"{info.audio.get('sample_rate', '?')} Hz")
    return source, info


def _stems(folder):
    return folder / "02-vocal.wav", folder / "03-instrumental.wav"


def _source_stamp(source):
    stat = source.stat()
    return json.dumps([str(source), stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns])


def _has_preview_stems(folder, stamp):
    marker = folder / "source.json"
    return (marker.is_file() and marker.read_text(encoding="utf8") == stamp
            and all(path.is_file() for path in _stems(folder)))


def _separate(wav, folder, report):
    model = separate.ensure_model(report)
    separate.separate(wav, *_stems(folder), model, report)


def _validate(job):
    job.params.validate()
    job.tuning.validate()
    job.effects.validate()
    job.rack.validate()


def _session_report(notify, cancelled):
    last = -1

    def report(value, message):
        nonlocal last
        if cancelled():
            raise Cancelled("任务已取消")
        if message:
            last = max(last, int(value))
            notify(last, message)

    return report


def _prepare_session_stems(source, info, folder, report):
    stamp = _source_stamp(source)
    if _has_preview_stems(folder, stamp):
        report(57, "使用本次会话已分离的人声")
    else:
        marker = folder / "source.json"
        marker.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            wav = media.extract(source, info, Path(temporary), report)
            _separate(wav, folder, report)
            report(None, None)
            if _source_stamp(source) != stamp:
                raise RuntimeError("处理期间原文件已变化，请重新选择文件")
            marker.write_text(stamp, encoding="utf8")
    return stamp


def _check_applied_pitch(job, source, cached):
    if job.applied_pitch is not None and (
            not cached or job.applied_pitch.source_stamp != _source_stamp(source)):
        raise ValueError("原文件或分轨缓存已变化。请继续编辑以重新分析，或切换为主界面的音准设置。")


def run_edit(job, notify, cancelled, editor):
    from . import visual_audio

    report = _session_report(notify, cancelled)
    report(0, "准备图形化修音")
    source, info = _source_info(job.source, report)
    folder = job.preview_dir
    stamp = _prepare_session_stems(source, info, folder, report)
    previous = job.applied_pitch
    if previous is not None and previous.source_stamp == stamp:
        score, initial = previous.score, previous.edits
    else:
        score, initial = visual_audio.analyze(folder, report), None
    report(63, "图形化修音 · 等待应用")
    edits = editor(folder, replace(score, stable=job.rack.stable), initial)
    if edits is None:
        raise Cancelled("已退出图形化修音")
    report(100, "已应用图形化修音")
    if previous is not None and initial is not None and edits == initial:
        return previous
    return AppliedPitch(stamp, score, edits, uuid.uuid4().hex)


def _render_applied_pitch(job, report):
    from . import visual_audio

    pitch = job.applied_pitch
    folder = job.preview_dir
    target = folder / "03b-graphic.wav"
    marker = folder / "pitch-render.json"
    key = json.dumps([pitch.revision, job.rack.stable])
    if not (target.is_file() and marker.is_file() and marker.read_text(encoding="utf8") == key):
        marker.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            staged = visual_audio.export(Path(temporary), replace(pitch.score, stable=job.rack.stable),
                                         pitch.edits, report, vocal=_stems(folder)[0])
            report(None, None)
            staged.replace(target)
            marker.write_text(key, encoding="utf8")
    report(67, "已应用图形化音高")
    return target


def run_preview(job, notify, cancelled=lambda: False):
    """试听处理后的人声。分轨和图形化音高缓存只在当前会话内复用。"""
    report = _session_report(notify, cancelled)
    report(0, "准备人声试听")
    _validate(job)
    source, info = _source_info(job.source, report)
    folder = job.preview_dir
    if job.applied_pitch is not None:
        _check_applied_pitch(job, source, _has_preview_stems(folder, _source_stamp(source)))
    _prepare_session_stems(source, info, folder, report)
    edited = _render_applied_pitch(job, report) if job.applied_pitch is not None else None

    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        work = Path(temporary)
        vocal, _ = _stems(folder)
        _, room = blocks.render_vocal(work, vocal, job.params, report, job.tuning, job.effects, job.preset, job.rack,
                                      edited=edited)
        staged = work / "preview.wav"
        blocks.render([room], staged, lambda x: dsp.limit(x * dsp.gain(job.params.vocal_db)),
                      report, "准备人声音量与波形", 78, 95, final=True)
        peak, wave = blocks.analyze(staged)
        report(99, "加载人声试听")
        preview = folder / f"preview-{uuid.uuid4().hex}.wav"
        staged.rename(preview)
    notify(100, "人声试听就绪")
    return Result(preview, None, peak, wave, False)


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
        _validate(job)
    source, info = _source_info(job.source, report)
    preview_dir = None if mastering else job.preview_dir
    cached = preview_dir is not None and _has_preview_stems(preview_dir, _source_stamp(source))
    applied = None if mastering else job.applied_pitch
    if applied is not None:
        _check_applied_pitch(job, source, cached)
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
                if applied is not None or editor is not None:
                    settings["tuning"] = {"mode": "graphical", "file": "edits.json"}
            settings["source"] = str(source)
            (folder / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf8")
        if mastering or job.keep or not cached:
            wav = media.extract(source, info, folder, report)
        if cached:
            report(54, "复用本次会话中分离的人声与伴奏")
            for track, target in zip(_stems(preview_dir), _stems(folder)):
                report(None, None)
                shutil.copyfile(track, target)
            report(57, "人声与伴奏已就绪")
        elif not mastering:
            _separate(wav, folder, report)
            if not job.keep and wav.parent == folder:
                wav.unlink(missing_ok=True)
        if mastering:
            master = finish.master(wav, MASTER_TARGET, report, standalone=True)
        else:
            tuned = None
            if applied is not None:
                tuned = _render_applied_pitch(job, report)
                if job.keep:
                    kept_tuned = folder / tuned.name
                    shutil.copyfile(tuned, kept_tuned)
                    tuned = kept_tuned
                    shutil.copyfile(preview_dir / "pitch-hz.npy", folder / "pitch-hz.npy")
                    (folder / "edits.json").write_text(json.dumps(asdict(applied.edits), ensure_ascii=False), encoding="utf8")
            elif editor is not None:
                from . import visual_audio
                score = replace(visual_audio.analyze(folder, report), stable=job.rack.stable)
                report(63, "图形化修音 · 等待确认")
                edits = editor(folder, score)
                if edits is None:
                    raise Cancelled("已退出图形化修音")
                report(63, "准备合成音高")
                tuned = visual_audio.export(folder, score, edits, report)
            if tuned is not None and not job.keep:
                _stems(folder)[0].unlink(missing_ok=True)

            def dsp_progress(value, message):
                report(67 + (value - 57) * 18 / 28 if value is not None else None, message)

            master = blocks.process(folder, job.params, dsp_progress if tuned is not None else report,
                                    job.tuning, job.effects, job.preset, edited=tuned,
                                    release=not job.keep, rack=job.rack)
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
