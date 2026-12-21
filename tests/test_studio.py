from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
import soundfile as sf

from vocaldesk import dsp, studio, reference
from vocaldesk.settings import Effects, PRESETS, EFFECT_PRESETS, SR, CUSTOM, Rack
from vocaldesk.pipeline import Job, Cancelled


def tone(freq, amplitude=.15):
    x = amplitude*np.sin(2*np.pi*freq*np.arange(SR)/SR)
    return np.c_[x,x].astype("f")


def harmonic(x,f):
    mid=x[SR//4:SR//4+SR//2,0]
    return abs(np.fft.rfft(mid)[int(f/2)])/len(mid)


class StudioTests(unittest.TestCase):
    def test_summer(self):
        job = Job(Path("test.wav"),Path("."),CUSTOM,PRESETS[CUSTOM])
        self.assertEqual(job.tuning.strength,65)
        self.assertEqual(job.effects,Effects(18,40,35,10,15,35))
        with self.assertRaises(ValueError):
            Effects(duck=101).validate()

    def test_bypass_matches_older_version(self):
        x=tone(240)+tone(2900,.02)
        for name in ["流行通用","网感歌手"]:
            p=PRESETS[name]
            np.testing.assert_array_equal(studio.voice(x,p,EFFECT_PRESETS[name]),dsp.tone(x,p))
        np.testing.assert_array_equal(studio.duck(x,x,0),x)

    def test_exciter_adds_harmonics(self):
        x=tone(3000)
        y=studio.excite(x,60)
        self.assertGreater(harmonic(y,9000),harmonic(x,9000)+.0002)
        self.assertAlmostEqual(harmonic(y,3000),harmonic(x,3000),delta=.001)

    def test_saturation_softens_peaks(self):
        x=tone(400,.82)
        y=studio.saturate(x,65)
        self.assertLess(np.max(abs(y)),.8)
        self.assertGreater(harmonic(y,1200),.001)

    def test_dynamic_eq_is_selective(self):
        for f in [250,3500]:
            x=tone(f)+tone(1000,.035)
            y=studio.dynamic_eq(x,100)
            self.assertLess(harmonic(y,f),harmonic(x,f)*.85)
            self.assertGreater(harmonic(y,1000),harmonic(x,1000)*.96)

    def test_rider_reduces_gap(self):
        x=np.vstack((tone(500,.025),tone(500,.24)))
        y=studio.rider(x,90)
        def ratio(z):
            return np.std(z[SR:])/np.std(z[:SR])
        self.assertLess(ratio(y),ratio(x))

    def test_parallel_supports_quiet_singing(self):
        x=tone(450,.02)
        self.assertGreater(np.std(studio.parallel(x,x,30)),np.std(x)*1.2)

    def test_duck_releases_and_preserves_bass(self):
        music=np.tile(tone(100)+tone(3100),(3,1))
        voice=np.zeros_like(music)
        voice[SR:2*SR]=tone(250)
        y=studio.duck(music,voice,70)
        self.assertAlmostEqual(harmonic(y,3100),harmonic(music,3100),delta=.0001)
        self.assertLess(harmonic(y[SR:],3100),harmonic(music,3100)*.7)
        self.assertAlmostEqual(harmonic(y[SR:],100),harmonic(music,100),delta=.0001)
        self.assertAlmostEqual(harmonic(y[2*SR:],3100),harmonic(music,3100),delta=.0001)

    def test_silence_and_length(self):
        for size in (1,120,44100):
            x=np.zeros((size,2),dtype="f")
            np.testing.assert_array_equal(studio.voice(x,PRESETS[CUSTOM],EFFECT_PRESETS[CUSTOM]),x)


class MatchingTests(unittest.TestCase):
    def test_reference_mix_uses_processed_voice_and_clamps_loudness(self):
        p = PRESETS["流行通用"]
        voice = tone(270) + tone(600) + tone(1100) + tone(4500, .04) + tone(10000, .006)
        backing = tone(130)
        target = voice + tone(10000, .025)
        baseline = reference.recommend(p, reference.profile([voice]), reference.profile([target]))
        matched = reference._match_mix(baseline, Rack(), [voice], [voice], [backing], [target],
                                       [backing * .5], -6.7, Effects(), "流行通用", lambda *_: None)
        self.assertEqual(matched.suggested_rack.target, -8)
        self.assertGreater(matched.suggested.vocal_db, p.vocal_db)
        self.assertGreater(matched.suggested_rack.bands[-1].db, 0)
        self.assertEqual(matched.previous_rack, Rack())
        self.assertEqual(matched.suggested.wet, p.wet)
        self.assertIsNone(reference._balance([voice], [np.zeros_like(voice)]))

    def test_suggestion_bounds(self):
        a=reference.builtin()
        self.assertGreater(a.seconds,10)
        b=replace(a,body=a.body-12,presence=a.presence+18,air=a.air+15,dynamics=a.dynamics-12)
        p=PRESETS[CUSTOM]
        q=reference.recommend(p,a,b).suggested
        self.assertEqual(q,replace(p,body=-5.,presence=5.,air=6.,compression=.65))
        self.assertEqual(reference.recommend(p,a,a).suggested,p)

    def test_invalid_and_gain_independent(self):
        with self.assertRaises(ValueError):
            reference.profile([np.zeros((SR,2))])
        x=tone(280)+tone(800)+tone(3200)+tone(11200)
        a=reference.profile([x])
        b=reference.profile([x*.2])
        self.assertAlmostEqual(a.air,b.air,places=4)
        self.assertAlmostEqual(a.presence,b.presence,places=4)

    def test_cancel(self):
        with self.assertRaises(Cancelled):
            reference.compare(Path("missing"),None,PRESETS[CUSTOM],Effects(),lambda *_:None,lambda:True)

    @unittest.skipUnless(os.environ.get("VOCALDESK_FULL")=="1","真实自选参考曲")
    def test_custom_reference(self):
        with tempfile.TemporaryDirectory() as f:
            a,b=Path(f)/"录音.wav",Path(f)/"参考.ogg"
            # 使用带颤音和轻重变化的样本。固定纯音在分离时常被归为乐器。
            t=np.arange(4*SR)/SR
            def melody(hz):
                phase=2*np.pi*hz*t+3*np.sin(24*t)
                x=(.22+.07*np.cos(7*t))*np.sin(phase)
                return np.column_stack((x,.9*x))
            sf.write(a,melody(220),SR)
            sf.write(b,melody(220)*(.77+.14*np.sin(3*t))[:,None],SR)
            values=[]
            result=reference.compare(a,b,PRESETS[CUSTOM],Effects(),lambda pct,msg:values.append(pct),lambda:False)
            self.assertGreater(result.source.seconds,.6)
            self.assertGreater(result.reference.seconds,.6)
            self.assertEqual(values,sorted(values))
            self.assertEqual(values[-1],100)
            result.suggested.validate()
