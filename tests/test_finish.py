import unittest,tempfile,os
from dataclasses import replace
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy import signal
from vocaldesk import finish,dsp
from vocaldesk.settings import SR,SOFT,PRESETS,RACK_PRESETS,Rack,Effects,Band

def ignore(*args):
    pass

class FinishTests(unittest.TestCase):
    def setUp(self):
        self.p=PRESETS[SOFT]
        t=np.arange(SR)/SR
        self.x=np.repeat((.3*np.sin(t*220*2*np.pi))[:,None],2,axis=1)

    def test_breath(self):
        a=self.x
        noise=signal.sosfilt(signal.butter(4,[1500,4300],fs=SR,output='sos',btype='bandpass'),
                            np.random.default_rng(4).normal(size=SR))*.04
        for i,j in [(12000,24000),(31000,32500)]:
            a[i:j]=noise[i:j,None]
        y=finish.clean(a,self.p,Rack(inhale=85))
        x=dsp.clean(a,self.p)
        self.assertLess(y[14000:22000].std(),x[14000:22000].std()*.35)
        self.assertAlmostEqual(y[31100:32300].std()/x[31100:32300].std(),1,delta=.01)

    def test_plosive_control_preserves_voice_and_stereo(self):
        t = np.arange(2 * SR) / SR
        voice = .16 * np.sin(2 * np.pi * 95 * t) + .09 * np.sin(2 * np.pi * 720 * t)
        clean = np.c_[voice, -.6 * voice]
        np.testing.assert_array_equal(finish.suppress_plosives(clean, 100), clean)
        burst = np.zeros_like(t)
        burst_time = np.arange(round(.066 * SR)) / SR
        regions = []
        for offset, hz in ((.36, 85), (.98, 110), (1.59, 130)):
            start = round(offset * SR)
            span = slice(start, start + len(burst_time))
            burst[span] = .72 * np.sin(2 * np.pi * hz * burst_time) * signal.windows.tukey(len(burst_time), .7)
            regions.append(span)
        incoming = clean + np.c_[burst, -.6 * burst]
        np.testing.assert_array_equal(finish.suppress_plosives(incoming, 0), incoming)
        params = replace(self.p, noise=0, deess=0)
        before = finish.clean(incoming, params, Rack())
        after = finish.clean(incoming, params, Rack(plosive=55))
        self.assertEqual(after.shape, incoming.shape)
        for span in regions:
            self.assertLess(after[span, 0].std(), before[span, 0].std() * .65)
            upper_tone = np.sin(2 * np.pi * 720 * t[span])
            relative_level = np.dot(after[span, 0], upper_tone) / np.dot(before[span, 0], upper_tone)
            self.assertAlmostEqual(relative_level, 1, delta=.04)
        np.testing.assert_allclose(after[:, 1], -.6 * after[:, 0], atol=1e-7)

    def test_hiss(self):
        noise=signal.sosfilt(signal.butter(4,[5100,13000],fs=SR,output='sos',btype='bandpass'),
                            np.random.default_rng(8).normal(size=SR))*.15
        self.x[12000:18000]=noise[12000:18000,None]
        def level(s):
            return finish.voice(self.x,self.p,Effects(),SOFT,Rack(silk=s))[13000:17000].std()
        self.assertLess(level(80),level(0)*.6)

    def test_stereo_and_bands(self):
        self.x[:,1]*=.4
        y=finish.room(self.x,self.p,SOFT,Rack(focus=100))
        np.testing.assert_allclose(y[:,0],y[:,1])
        np.testing.assert_array_equal(finish.multiband(self.x,Rack()),self.x)
        self.assertLess(finish.multiband(self.x,Rack(low=90)).std(),self.x.std())
        self.assertLess(finish.voice(self.x,self.p,Effects(),SOFT,Rack(bands=(Band(220,-9,1),)+Rack().bands[1:])).std(),
                        finish.voice(self.x,self.p,Effects(),SOFT,Rack()).std())

    def test_long(self):
        hz=440+3*np.sin(np.arange(100)*.14)
        self.assertLess(np.corrcoef(finish.stabilize(hz,60),hz)[0,1],-.8)
        self.assertFalse(finish.stabilize(hz[:20],60).any())

    def test_master(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'test.wav'
            sf.write(f,self.x*0,SR)
            self.assertEqual(finish.master(f,-14,ignore),f)
            a=np.tile(self.x,(4,1))
            a[SR*3]=.97
            sf.write(f,a,SR)
            out=finish.master(f,-11,ignore)
            self.assertEqual(sf.info(out).frames,len(a))
            self.assertLessEqual(abs(sf.read(out)[0]).max(),10**(-1/20))
            self.assertAlmostEqual(finish.measure(out,ignore),-11,delta=.6)

    def test_standalone_master_short_and_silent(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "short.wav"
            samples = np.zeros((SR // 5 + SR // 20, 2))
            sf.write(file, samples, SR, subtype="FLOAT")
            output = finish.master(file, -14, ignore, standalone=True)
            self.assertEqual(sf.info(output).subtype, "PCM_24")
            np.testing.assert_array_equal(sf.read(output)[0], samples)
            samples[-SR // 20:] = self.x[:SR // 20] * .1
            sf.write(file, samples, SR, subtype="FLOAT")
            output = finish.master(file, -14, ignore, standalone=True)
            self.assertEqual(sf.info(output).frames, len(samples))
            self.assertAlmostEqual(finish.measure(output, ignore), -14, delta=.3)

    def test_loud_reference_preserves_peak_ceiling_and_length(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "mix.wav"
            audio = np.tile(self.x, (4, 1))
            audio[::4410, 1] = .88
            sf.write(file, audio, SR)
            output = finish.master(file, -8, ignore)
            self.assertEqual(sf.info(output).frames, len(audio))
            self.assertLessEqual(abs(sf.read(output)[0]).max(), dsp.CEILING)
            self.assertGreater(finish.measure(output, ignore), finish.measure(file, ignore))

    def test_panel(self):
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from vocaldesk.gui import QApplication,MainWindow
        app=QApplication.instance() or QApplication([])
        w=MainWindow()
        p=w.parameters
        for i,k in enumerate(PRESETS):
            p.group.button(i).click()
            self.assertEqual(p.snapshot(),PRESETS[k])
            self.assertEqual(p.rack.snapshot(),RACK_PRESETS[k])
            p.rack.snapshot().validate()
            p.rack.bypass.setChecked(True)
            self.assertEqual(p.rack.snapshot(),Rack())
            p.restore()
            self.assertEqual(p.rack.snapshot(),RACK_PRESETS[k])
        w.close()
