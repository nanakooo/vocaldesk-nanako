"""离线测试。使用确定性单声部音符，真实读写 WAV，Qt 鼠标与快捷键。"""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
import numpy as np
import soundfile as sf
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt,QPoint
from PyQt6.QtTest import QTest
from vocaldesk import pipeline,visual_audio as va,pitch
from vocaldesk.score import Edits
from vocaldesk.settings import PRESETS,SR
from vocaldesk.gui import MainWindow
from vocaldesk.worker import Worker
from vocaldesk.editor import PitchEditor

def signal(freq=225):
    t=np.arange(SR)/SR
    tone=np.sin(t*freq*2*np.pi)*.25
    return np.column_stack((tone,tone)).astype('f')

def quiet(*args):pass


class EditAudio(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.src=self.d/'02-vocal.wav'
        x=np.vstack([signal(),signal(261.63),np.zeros((SR//2,2)),signal(330)])
        sf.write(self.src,x,SR,subtype='FLOAT')
        self.score=va.analyze(self.d,quiet)
        self.raw=Edits(self.score.original)

    def test_phrase_cache_and_bypass(self):
        s=self.score
        self.assertEqual(len(s.phrases),2)
        self.assertGreaterEqual(len(s.original),3)
        self.assertEqual(s.original[0].severity,2)
        with patch.object(pitch,'analyze',side_effect=AssertionError('重复分析')):
            data,ms=va.preview(self.d,s,self.raw,0,'ab')
            self.assertAlmostEqual(sf.info(io.BytesIO(data)).duration,ms/500+.22,delta=.002)
            file=va.export(self.d,s,self.raw,quiet)
        np.testing.assert_array_equal(sf.read(self.src)[0],sf.read(file)[0])

    def test_measured_frequency_and_locality(self):
        s=self.score
        auto=replace(self.raw.apply(s,[0],True),amount=100)
        manual=self.raw.transpose([0],2,True)
        restored=manual.apply(s,[0],False)
        self.assertEqual(restored,self.raw)
        for edits,target in [(auto,220),(manual,246.94),(self.raw,225)]:
            out=va.export(self.d,s,edits,quiet)
            x=sf.read(out)[0]
            y=sf.read(self.src)[0]
            self.assertEqual(len(x),len(y))
            np.testing.assert_array_equal(x[SR+SR//4:],y[SR+SR//4:])
            amp=abs(np.fft.rfft(x[4500:39000,0]*np.hanning(34500),SR*5))
            self.assertAlmostEqual(amp.argmax()/5,target,delta=.6)
            with sf.SoundFile(self.src) as src:
                wet,dry=va.render_phrase(src,s,edits,s.phrases[0])
            np.testing.assert_allclose(wet,x[:len(wet)],atol=1e-6)

    def test_controls(self):
        hz=224*2**(.3*np.sin(np.arange(250)*.3)/12)
        s=va.segment(hz,250*pitch.HOP)
        e=Edits(s.original).apply(s,[0],True)
        self.assertEqual(len(s.original),1)
        def curve(**args):
            return va.movement(s,replace(e,**args),s.phrases[0])[1]
        self.assertTrue(np.all(curve(amount=0)==0))
        self.assertGreater(np.std(curve(vibrato=0)),np.std(curve(vibrato=100)))
        self.assertGreater(np.std(curve(glide=0)),np.std(curve(glide=100)))

    def test_pipeline_bypasses_legacy_corrector(self):
        def stems(wav,out,inst,model,report):
            x=sf.read(wav)[0]
            for dest,y in [(out,x),(inst,x*0)]:
                sf.write(dest,y,SR,subtype='FLOAT')
        job=pipeline.Job(self.src,self.d/'out','流行通用',PRESETS['流行通用'])
        def select(folder,s):
            return Edits(s.original).apply(s,range(len(s.original)),True)
        ev=[]
        with patch('vocaldesk.separate.ensure_model',return_value='fake'),patch(
                'vocaldesk.separate.separate',stems),patch.object(pitch,'correct',side_effect=AssertionError):
            result=pipeline.run(job,lambda value,_:ev.append(value),editor=select)
            self.assertEqual(sf.info(result.path).frames,sf.info(self.src).frames)
            self.assertEqual(ev,sorted(ev))
            self.assertIsNone(result.cache)
            with self.assertRaises(pipeline.Cancelled):
                pipeline.run(job,quiet,editor=lambda *_:None)
            self.assertEqual(list(job.destination.iterdir()),[result.path])


class EditorGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.main=MainWindow()
        self.worker=Worker({})
        self.s=va.segment(np.repeat([225.,261.,0.,330.],[100,100,45,100]),345*pitch.HOP)
        self.e=PitchEditor(self.s,self.worker,'demo.wav',self.main)
        self.e.show()
        self.app.processEvents()
        self.c=self.e.canvas

    def tearDown(self):
        self.e.reject()
        self.main.close()
        self.app.processEvents()

    def drag(self,a,b):
        QTest.mousePress(self.c,Qt.MouseButton.LeftButton,pos=a)
        QTest.mouseMove(self.c,b)
        QTest.mouseRelease(self.c,Qt.MouseButton.LeftButton,pos=b)

    def test_defaults_and_restore(self):
        e=self.e
        self.assertTrue(e.snap.isChecked())
        self.assertEqual([p[0].value() for p in e.controls.values()],[55,75,60])
        e.full.click()
        self.assertTrue(all(n.mode=='auto' for n in e.state.notes))
        e.region.click()
        self.assertEqual(e.state.notes[0].mode,'raw')
        self.assertEqual(e.state.notes[-1].mode,'auto')
        e.clear.click()
        e.fix.click()
        self.assertEqual(e.state.notes[-1].mode,'raw')
        e.next.click()
        self.assertEqual(self.c.index,1)
        e.plus.click()
        self.assertGreater(e.bar.maximum(),0)
        e.after.click()
        self.assertEqual(self.worker.commands.get_nowait()[3],1)

    def test_drag_multiselect_undo(self):
        e,c=self.e,self.c
        start=e.state
        a,b=[c.rect_for(j).center().toPoint() for j in (0,1)]
        QTest.mouseClick(c,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ControlModifier,b)
        self.assertEqual(c.selected,{0,1})
        self.drag(a,a-QPoint(0,round(c.unit)))
        for n in e.state.notes[:2]:
            self.assertEqual(n.mode,'manual')
            self.assertEqual(n.height(55),round(n.height(55)))
        QTest.keyClick(c,Qt.Key.Key_Z,Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(e.state,start)
        e.redo_btn.click()
        self.assertNotEqual(e.state,start)
        e.region.click()
        self.assertEqual(e.state,start)
        e.snap.click()
        self.drag(a,a-QPoint(0,round(c.unit*.25)))
        self.assertAlmostEqual(e.state.notes[0].offset,.25,delta=.04)
        e.clear.click()
        self.drag(QPoint(a.x(),b.y()-35),QPoint(b.x(),a.y()+25))
        self.assertEqual(c.selected,{0,1})

    def test_boundary_edit(self):
        c=self.c
        a=c.rect_for(0)
        x=QPoint(int(a.right()-1),round(a.center().y()))
        self.drag(x,x-QPoint(48,0))
        s=self.e.state
        self.assertLess(s.notes[0].end,self.s.original[0].end)
        self.assertEqual(s.notes[0].end,s.notes[1].start)
        self.e.clear.click()
        self.assertEqual(self.e.state.notes,self.s.original)

    def test_silence(self):
        s=va.segment(np.zeros(20),20*pitch.HOP)
        dialog=PitchEditor(s,self.worker,'silence.wav',self.main)
        dialog.show()
        self.app.processEvents()
        self.assertFalse(dialog.ab.isEnabled())
        self.assertTrue(dialog.confirm.isEnabled())
        dialog.reject()
