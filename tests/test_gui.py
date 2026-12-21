import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QThread

from vocaldesk.gui import MainWindow
from vocaldesk.settings import PRESETS, SPECS
from vocaldesk.pipeline import Cancelled


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_preset_and_reset(self):
        panel=self.window.parameters
        self.assertEqual(panel.snapshot(),PRESETS["流行通用"])
        panel.group.button(1).click()
        self.assertEqual(panel.snapshot(),PRESETS["网感歌手"])
        self.assertEqual(panel.readouts[6].text(),"0.48")
        for i, slider in enumerate(panel.sliders):
            slider.setValue(0)
            self.assertEqual(panel.values[i],SPECS[i].low)
            slider.setValue(1)
            self.assertEqual(panel.values[i],SPECS[i].low+SPECS[i].step)
            slider.setValue(slider.maximum())
            self.assertEqual(panel.values[i],SPECS[i].high)
        panel.reset.click()
        self.assertEqual(panel.snapshot(),PRESETS["网感歌手"])

    def test_pitch_controls(self):
        panel = self.window.parameters
        tuning = panel.pitch
        self.assertTrue(tuning.snapshot().active)
        self.assertEqual(tuning.snapshot().strength,70)
        self.assertFalse(tuning.root.isEnabled())
        tuning.mode.setCurrentText("自然小调")
        self.assertTrue(tuning.root.isEnabled())
        tuning.root.setCurrentIndex(9)
        tuning.amount.setValue(85)
        panel.group.button(1).click()
        self.assertEqual(tuning.snapshot().description, "A 自然小调 · 85%")
        tuning.enabled.click()
        self.assertFalse(tuning.snapshot().active)
        self.assertFalse(tuning.amount.isEnabled())
        panel.reset.click()
        self.assertEqual(tuning.snapshot().description,"十二平均律 · 70%")

    def test_summer_effects_and_match(self):
        from vocaldesk.settings import EFFECT_PRESETS, CUSTOM, Effects
        from vocaldesk.reference import recommend, builtin
        from dataclasses import replace
        p=self.window.parameters
        p.group.button(2).click()
        self.assertEqual(p.pitch.snapshot().strength,65)
        self.assertEqual(p.snapshot(), PRESETS[CUSTOM])
        self.assertEqual(p.advanced.snapshot(),EFFECT_PRESETS[CUSTOM])
        p.advanced.fill(Effects())
        self.assertEqual(p.advanced.snapshot(),Effects())
        p.reset.click()
        self.assertEqual(p.advanced.snapshot(),EFFECT_PRESETS[CUSTOM])
        a=builtin()
        proposal=recommend(p.snapshot(),a,replace(a,air=a.air+5))
        p.reference.show_result(proposal)
        self.assertEqual(p.snapshot(),proposal.before)
        p.reference.apply.click()
        self.assertEqual(p.snapshot(),proposal.suggested)
        p.reference.undo.click()
        self.assertEqual(p.snapshot(),proposal.before)
        p.advanced.effects[0].setValue(0)
        self.assertIsNone(p.reference.match)
        self.assertFalse(p.reference.apply.isEnabled())

    def test_mix_suggestion_applies_and_restores_all_settings(self):
        from dataclasses import replace
        from vocaldesk.reference import Match, builtin
        from vocaldesk.settings import Band
        panel = self.window.parameters
        before = panel.capture()
        rack = before[2]
        updated = replace(rack, target=-8, bands=(Band(1100, -2, 1.1), *rack.bands[1:]))
        proposal = Match(builtin(), builtin(), before[0], replace(before[0], vocal_db=4),
                         rack, updated, -7.7)
        panel.reference.show_result(proposal)
        panel.reference.apply.click()
        self.assertEqual(panel.rack.snapshot(), updated)
        self.assertEqual(panel.snapshot().vocal_db, 4)
        panel.reference.undo.click()
        self.assertEqual(panel.capture(), before)
        panel.reference.apply.click()
        panel.rack.master.setCurrentIndex(0)
        self.assertFalse(panel.reference.undo.isEnabled())

    def test_preset_switch_keeps_adjustments(self):
        panel = self.window.parameters
        panel.sliders[0].setValue(panel.sliders[0].value() + 2)
        panel.advanced.effects[0].setValue(30)
        adjusted_basic = panel.snapshot()
        adjusted_effects = panel.advanced.snapshot()
        self.assertNotEqual(adjusted_basic, PRESETS["流行通用"])
        panel.group.button(1).click()
        self.assertEqual(panel.snapshot(), PRESETS["网感歌手"])
        self.assertEqual(panel.advanced.snapshot().exciter, 0)
        panel.group.button(0).click()
        self.assertEqual(panel.snapshot(), adjusted_basic)
        self.assertEqual(panel.advanced.snapshot(), adjusted_effects)
        panel.reset.click()
        self.assertEqual(panel.snapshot(), PRESETS["流行通用"])
        self.assertEqual(panel.advanced.snapshot().exciter, 0)

    def test_custom_preset_add_and_delete(self):
        from PyQt6.QtWidgets import QMessageBox
        panel = self.window.parameters
        self.assertFalse(panel.remove_button.isEnabled())
        self.assertEqual(panel.unique_name(), "自定义 1")
        panel.sliders[2].setValue(panel.sliders[2].value() + 1)
        panel.advanced.effects[1].setValue(25)
        self.assertTrue(panel.add_custom("我的预设"))
        self.assertEqual(panel.preset, "我的预设")
        self.assertTrue(panel.remove_button.isEnabled())
        saved_basic = panel.snapshot()
        saved_effects = panel.advanced.snapshot()
        # 切换菜单后回到自定义项，之前的调整仍在
        panel.group.button(1).click()
        self.assertEqual(panel.snapshot(), PRESETS["网感歌手"])
        panel.buttons["我的预设"].click()
        self.assertEqual(panel.snapshot(), saved_basic)
        self.assertEqual(panel.advanced.snapshot(), saved_effects)
        # 继续调整后切换仍会保存，恢复默认回到创建时的参数
        panel.sliders[0].setValue(panel.sliders[0].value() + 1)
        changed = panel.snapshot()
        panel.group.button(0).click()
        panel.buttons["我的预设"].click()
        self.assertEqual(panel.snapshot(), changed)
        panel.reset.click()
        self.assertEqual(panel.snapshot(), saved_basic)
        # 非法名称与内置预设保护
        self.assertFalse(panel.add_custom(""))
        self.assertFalse(panel.add_custom("我的预设"))
        self.assertFalse(panel.add_custom("1234567890123"))
        panel.group.button(0).click()
        self.assertFalse(panel.remove_custom("流行通用"))
        self.assertFalse(panel.remove_custom("自定义"))
        # 通过按钮新建与删除
        with patch("vocaldesk.gui.QInputDialog.getText", return_value=("界面预设", True)):
            panel.add_button.click()
        self.assertIn("界面预设", panel.buttons)
        self.assertEqual(panel.preset, "界面预设")
        with patch("vocaldesk.gui.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            panel.remove_button.click()
        self.assertNotIn("界面预设", panel.buttons)
        self.assertEqual(panel.preset, "流行通用")
        self.assertFalse(panel.remove_button.isEnabled())
        # 删除当前自定义项
        panel.buttons["我的预设"].click()
        self.assertTrue(panel.remove_custom())
        self.assertNotIn("我的预设", panel.buttons)
        self.assertEqual(panel.preset, "流行通用")

    def test_live_presets_and_graphical_entry(self):
        from vocaldesk.settings import CLOSE, HALL, EFFECT_PRESETS
        w = self.window
        p = w.parameters
        self.assertFalse(w.graph.isEnabled())
        p.group.button(3).click()
        self.assertEqual(p.preset, CLOSE)
        self.assertEqual(p.snapshot(), PRESETS[CLOSE])
        self.assertEqual(p.advanced.snapshot(), EFFECT_PRESETS[CLOSE])
        self.assertFalse(p.pitch.snapshot().enabled)
        self.assertEqual(p.pitch.snapshot().strength, 70)
        p.group.button(4).click()
        self.assertEqual(p.preset, HALL)
        self.assertEqual(p.snapshot(), PRESETS[HALL])
        self.assertFalse(p.pitch.snapshot().enabled)
        self.assertIn("立体声长混响", p.sliders[7].toolTip())
        # 切换预设时保存调整，离开近唱/现场后恢复默认音准
        p.sliders[0].setValue(p.sliders[0].value() + 1)
        adjusted = p.snapshot()
        p.group.button(0).click()
        self.assertEqual(p.preset, "流行通用")
        self.assertTrue(p.pitch.snapshot().enabled)
        self.assertEqual(p.pitch.snapshot().strength, 70)
        self.assertNotIn("立体声长混响", p.sliders[7].toolTip())
        p.group.button(4).click()
        self.assertEqual(p.snapshot(), adjusted)
        self.assertFalse(p.pitch.snapshot().enabled)
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "demo.wav"
            file.touch()
            w.select(file)
            self.assertTrue(w.graph.isEnabled())

    def test_thread_and_cancel(self):
        w = self.window
        background = []
        def run(job, emit, cancelled):
            background.append(QThread.currentThread() != self.app.thread())
            emit(20,"测试进度")
            for _ in range(200):
                if cancelled():
                    break
                time.sleep(.01)
            raise Cancelled()
        def wait_for(predicate):
            deadline=time.monotonic()+4
            while not predicate() and time.monotonic()<deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertTrue(predicate())
        with tempfile.TemporaryDirectory() as directory, patch("vocaldesk.pipeline.run",run):
            file=Path(directory)/"demo.wav"
            file.touch()
            w.select(file)
            w.start.click()
            original=w.worker
            w.begin()
            self.assertIs(w.worker,original)
            self.assertFalse(w.start.isEnabled())
            wait_for(lambda:w.progress.value()==20)
            w.cancel.click()
            wait_for(lambda:w.worker is None)
            self.assertTrue(w.start.isEnabled())
            self.assertEqual(w.status.text(),"已取消")
            self.assertEqual(background,[True])


@unittest.skipUnless(os.environ.get("VOCALDESK_FULL")=="1","设置 VOCALDESK_FULL=1 验证预览")
class PreviewTests(unittest.TestCase):
    def test_decode_video_frame(self):
        from vocaldesk.pipeline import Result
        from vocaldesk.media import binary, FLAGS
        import subprocess
        app = QApplication.instance() or QApplication([])
        w = MainWindow()
        w.show()
        app.processEvents()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"demo.mp4"
            subprocess.check_call([binary("ffmpeg"), "-v","error","-f","lavfi","-i",
                "testsrc2=s=160x112:r=24:d=2","-f","lavfi","-i","sine=d=2",
                "-c:v","mpeg4","-c:a","aac",str(path)],creationflags=FLAGS)
            try:
                w.completed(Result(path,None,.125,[.125]*30,True))
                w.player.button.click()
                end = time.monotonic()+8
                while time.monotonic()<end and (w.player.video.image.isNull() or w.player.player.position()<150):
                    app.processEvents()
                    time.sleep(.01)
                self.assertEqual(w.player.video.image.width(),160)
                self.assertGreater(w.player.player.position(),0)
            finally:
                w.player.reset()
                w.close()
                app.processEvents()
