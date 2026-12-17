import unittest
from pathlib import Path
from vocaldesk.settings import PRESETS, CLOSE,HALL, SR, EFFECT_PRESETS
from vocaldesk.pipeline import Job
from vocaldesk.live import vocal, ambience, master
import numpy as np

class LiveTests(unittest.TestCase):
    def test_no_retune(self):
        for preset in [CLOSE,HALL]:
            p=PRESETS[preset]
            p.validate()
            j=Job(Path("in.mp4"),Path("out"),preset,p)
            self.assertFalse(j.tuning.active)
            self.assertGreaterEqual(j.effects.exciter,65)
    def test_hall_and_dry(self):
        x=np.zeros((SR*3,2))
        x[0,:]=1
        self.assertTrue(np.array_equal(ambience(x,0,HALL),x))
        self.assertGreater(np.std(ambience(x,.40,HALL)[SR:]),1.e-6)
    def test_preserve_pitch(self):
        for preset in [CLOSE,HALL]:
            x=np.sin(np.arange(SR)*2*np.pi*330/SR)*.17
            x=np.c_[x,x]
            p=PRESETS[preset]
            y=vocal(x,p,EFFECT_PRESETS[preset],preset)
            z=master(ambience(y,p.wet,preset),np.zeros_like(y),p,preset)
            self.assertEqual(z.shape,x.shape)
            self.assertTrue(np.isfinite(z).all())
            self.assertLess(np.max(abs(z)),.892)
            self.assertEqual(np.argmax(abs(np.fft.rfft(z[:,0]))),330)
