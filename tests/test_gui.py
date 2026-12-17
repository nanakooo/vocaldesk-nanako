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
