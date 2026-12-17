"""用独立 FFT 峰值读出器检查真实音高变化，不用算法自己的基音估计当判据。"""
import tempfile
from pathlib import Path
import unittest

import numpy as np
from scipy import fft
import soundfile as sf

from vocaldesk.pitch import correct
from vocaldesk.settings import PitchSettings, SR


def tone(target, cents, seconds=1.3, vibrato=0.):
    time = np.arange(round(seconds*SR))/SR
    pitch = target * 2**((cents + vibrato*np.sin(2*np.pi*5*time))/1200.)
    phase = 2*np.pi*np.cumsum(pitch)/SR
    x = .32*np.sin(phase) + .12*np.sin(phase*2) + .06*np.sin(phase*3)
    return np.column_stack((x, .6*x)).astype("f")


def deviation(samples, target):
    x = samples[:, 0]
    size = max(SR*20, len(x))
    power = np.abs(fft.rfft(x*np.hanning(len(x)), n=size))
    peak = np.argmax(power)*SR/size
    return 1200*np.log2(peak/target)


class PitchTests(unittest.TestCase):
    def tune(self, x, **options):
        with tempfile.TemporaryDirectory() as folder:
            src, out = Path(folder)/"v.wav", Path(folder)/"t.wav"
            sf.write(src, x, SR, subtype="FLOAT")
            correct(src, out, PitchSettings(**options), lambda *_: None)
            y, rate = sf.read(out, dtype="float32", always_2d=True)
            self.assertEqual(rate, SR)
            self.assertEqual(y.shape, x.shape)
            self.assertTrue(np.isfinite(y).all())
            return y

    def test_sharp_flat_and_stereo(self):
        for f, cents in [(110, 32), (220,-38), (440,32), (440,-38), (880,28)]:
            y = self.tune(tone(f,cents), strength=100)
            mid = y[SR//5:-SR//5]
            self.assertLess(abs(deviation(mid, f)), 1.0)
            np.testing.assert_allclose(y[:, 1], .6*y[:, 0], atol=2e-6)

    def test_natural_strength(self):
        y = self.tune(tone(440, 32))
        self.assertAlmostEqual(deviation(y[SR//5:-SR//5],440),9.6,delta=1.)

    def test_target_key(self):
        # 高于 C4 80 音分，在 C 大调应向下修，在 D 大调应向上修到 C#。
        f=440*2**(-9/12)
        x=tone(f,80)
        for root, note in [(0,0), (2,1)]:
            y=self.tune(x, scale="大调",root=root,strength=100)
            self.assertAlmostEqual(deviation(y[9000:-9000], f),100*note, delta=1)
        y=self.tune(x,scale="自然小调",root=9,strength=100)
        self.assertAlmostEqual(deviation(y[9000:-9000], f),0,delta=1)

    def test_bypass(self):
        x=tone(440,30)
        for config in [dict(enabled=False),dict(strength=0)]:
            np.testing.assert_array_equal(self.tune(x,**config),x)
        for x in [np.zeros((1,2),"f"), np.zeros((SR,2),"f"),tone(440, 0),
                  tone(220,30,.05),np.random.default_rng(29).normal(0,.1,(SR,2)).astype("f")]:
            np.testing.assert_array_equal(self.tune(x),x)

    def test_disk_boundary(self):
        x=tone(220,-30,5.7)
        y=self.tune(x,strength=100)
        # 在 5 秒边界检查波形连续性和修正后音高。
        section=y[5*SR-SR//2:5*SR+SR//2]
        self.assertLess(np.max(np.abs(np.diff(section[:,0]))),.05)
        self.assertLess(abs(deviation(section,220)),1.)

    def test_vibrato(self):
        x=tone(220, 20, 2, vibrato=17.)
        y=self.tune(x)
        # 5 Hz 颤音在短时基频中仍应可见。
        samples=y[SR//2:SR+SR//2,0]
        edges=np.flatnonzero((samples[1:]>0)&(samples[:-1]<=0))
        crossing=edges-samples[edges]/(samples[edges+1]-samples[edges])
        cents=1200*np.log2(SR/np.diff(crossing)/220)
        self.assertGreater(np.std(cents),5)
        self.assertLess(abs(cents.mean()),10)

    def test_note_change_and_gap(self):
        x=np.concatenate([tone(196,32),np.zeros((SR//4,2),"f"),tone(330,-25)])
        y=self.tune(x,strength=100)
        self.assertLess(abs(deviation(y[8000:SR],196)),1.5)
        self.assertLess(abs(deviation(y[-SR:-8000],329.62756)),1.5)
        np.testing.assert_array_equal(x[len(x)//2-2000:len(x)//2+2000],
                                      y[len(x)//2-2000:len(x)//2+2000])
