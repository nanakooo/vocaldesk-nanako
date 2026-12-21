from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy import signal
import soundfile as sf

from vocaldesk import blocks, dsp
from vocaldesk.settings import SR, PRESETS, SPECS


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.p = PRESETS["流行通用"]

    def test_defaults(self):
        for p in PRESETS.values():
            p.validate()
        self.assertEqual([s.ticks for s in SPECS], [18,20,20,18,18,22,20,40,24])
        with self.assertRaises(ValueError):
            replace(self.p, wet=.401).validate()
        with self.assertRaises(ValueError):
            replace(self.p, compression=.47).validate()

    def test_mapping(self):
        for c, th, ratio in [(0,-10,1.5),(.35,-15.6,2.55),(.48,-17.68,2.94),(1,-26,4.5)]:
            np.testing.assert_allclose(dsp.compressor_params(c), [th,ratio,.015,.120,3*c])
        x = np.ones((SR, 2))
        self.assertAlmostEqual(20*np.log10(dsp.compress(x,.48)[-1,0]),
                               1.44-17.68*(1-1/2.94), places=3)

    def test_filter_centers(self):
        for f, db, q in [(250,-2.5,1.4),(3500,3.,1.),(11000,3.5,None)]:
            band = dsp.eq_band(f,db,q)
            _, h = signal.freqz(band[:3],band[3:],worN=[float(f)],fs=SR)
            self.assertAlmostEqual(20*np.log10(abs(h[0])), db if q else db/2, places=5)

    def test_hpf_and_deesser(self):
        def rms(freq, strength):
            wave = .1*np.sin(2*np.pi*freq*np.arange(SR)/SR)
            y = dsp.clean(np.column_stack((wave, wave)),replace(self.p, noise=0,deess=strength))
            return np.sqrt(np.mean(y[3000:-3000]**2))
        self.assertLess(rms(20,0),.01)
        self.assertLess(rms(7000,1),rms(7000,0)*.35)
        self.assertAlmostEqual(rms(2000,1),rms(2000,0),places=5)

    def test_noise_uses_quiet_sections_without_lowering_sustained_vowels(self):
        t = np.arange(2 * SR) / SR
        noise = np.random.default_rng(37).normal(0, .017, len(t))
        voice = .23 * np.sin(2 * np.pi * 440 * t) * ((t > .65) & (t < 1.65))
        stereo = np.c_[noise + voice, noise + voice]
        params = replace(self.p, noise=.8, deess=0)
        with patch.object(dsp, "noise_floor", side_effect=lambda power: np.quantile(power, .16, axis=1, keepdims=True)):
            previous = dsp.clean(stereo, params)[:, 0]
        current = dsp.clean(stereo, params)[:, 0]
        quiet = slice(SR // 10, SR // 2)
        self.assertLess(current[quiet].std(), previous[quiet].std() * .82)
        voiced = slice(SR, SR * 3 // 2)
        relative_level = np.dot(current[voiced], voice[voiced]) / np.dot(previous[voiced], voice[voiced])
        self.assertAlmostEqual(relative_level, 1., delta=.02)

    def test_room_time(self):
        impulse = np.zeros((2*SR,2), dtype="f")
        impulse[0] = 1
        y = dsp.room(impulse,.2)
        self.assertEqual(y.shape, impulse.shape)
        self.assertAlmostEqual(y[0,0], .8, places=5)
        self.assertLess(np.max(abs(y[1:round(.025*SR)])),1e-6)
        self.assertGreater(abs(y[round(.025*SR),0]),.01)
        self.assertLess(np.max(abs(y[round(1.026*SR):])),1e-6)

    def test_limiter_and_balance(self):
        x = np.full((SR,2),.1)
        np.testing.assert_allclose(dsp.mix(x,x,self.p), x*(1+dsp.gain(1.5)))
        x[[0, 7000, 7001, -1],0]=[5, 3, -4, 6]
        y=dsp.limit(x)
        self.assertLessEqual(np.max(abs(y)),dsp.CEILING)
        self.assertGreater(np.max(abs(y)),.89)
        np.testing.assert_allclose(y[:,0]/x[:,0],y[:,1]/x[:,1])

    def test_silent_short_files(self):
        for n in [1, 10, 2050]:
            x=np.zeros((n,2),dtype="f")
            y=dsp.clean(x,self.p)
            np.testing.assert_array_equal(dsp.room(dsp.tone(y,self.p),.4), x)

    def test_block_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"in.wav",Path(tmp)/"out.wav"
            x=np.full((blocks.BLOCK+500, 2),.2,dtype="f")
            x[blocks.BLOCK-1]=4
            x[blocks.BLOCK]=5
            sf.write(a,x,SR,subtype="FLOAT")
            blocks.render([a],b,dsp.limit,lambda *args: None,"limit",0,1,True)
            y,rate=sf.read(b)
            self.assertEqual(rate,SR)
            self.assertEqual(y.shape,x.shape)
            self.assertLessEqual(np.max(abs(y)),dsp.CEILING)
            self.assertLess(np.max(abs(y-dsp.limit(x))),2e-6)
