"""可复现的集成测试。用 FFmpeg 生成合成素材，无需提供个人录音。"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

from vocaldesk.settings import PRESETS, SR, CUSTOM
from vocaldesk import dsp, media, pipeline, blocks


def command(*args):
    return subprocess.check_output([media.binary("ffmpeg"),"-nostdin","-v","error","-y",
                                    *map(str,args)],creationflags=media.FLAGS)


def video_hashes(path):
    data=command("-i",path,"-map","0:v:0","-c:v","copy","-f","framehash","-")
    return [line.split(b",")[-1].strip() for line in data.splitlines() if not line.startswith(b"#")]


def nothing(*args):
    pass


class Files(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.source=self.folder/"测试 音频.wav"
        t=np.arange(int(1.4*48000))/48000
        sf.write(self.source,.45*np.sin(2*np.pi*330*t),48000)
        self.job=pipeline.Job(self.source,self.folder/"out","流行通用",PRESETS["流行通用"])

    def create_video(self,ext):
        path=self.folder/("演唱 测试"+ext)
        command("-f","lavfi","-i","testsrc2=s=160x112:r=24:d=2","-itsoffset","0.25",
                "-i",self.source,"-c:v","mpeg4","-bf","2","-c:a","aac",path)
        return path

    def test_audio_formats(self):
        for ext in [".wav",".m4a",".mp3"]:
            with self.subTest(ext=ext):
                path=self.source.with_suffix(ext)
                if ext!=".wav":
                    command("-i",self.source,path)
                meta=media.probe(path)
                self.assertIsNone(meta.video)
                wav=media.extract(path,meta,self.folder,nothing)
                info=sf.info(wav)
                self.assertEqual((info.samplerate,info.channels),(SR,2))
                self.assertAlmostEqual(info.duration,1.4,delta=.035)

    def test_video_copy_sync_and_peak(self):
        for ext in [".mp4",".mkv",".mov"]:
            with self.subTest(ext=ext):
                path=self.create_video(ext)
                meta=media.probe(path)
                wav=media.extract(path,meta,self.folder,nothing)
                rng=np.random.default_rng(123)
                x=np.clip(rng.normal(0,.7,(sf.info(wav).frames,2)),-.89124,.89124)
                master=self.folder/"master.wav"
                sf.write(master,x,SR,subtype="PCM_24")
                stage=self.folder/("result"+ext)
                peak,wave=media.mux(path,meta,master,stage,self.folder,nothing)
                self.assertLessEqual(peak,dsp.CEILING)
                self.assertGreater(peak,.1)
                self.assertTrue(wave)
                self.assertEqual(video_hashes(path),video_hashes(stage))
                self.assertAlmostEqual(meta.difference,media.probe(stage).difference,delta=.060)

    def test_no_audio(self):
        silent=self.folder/"silent.mp4"
        command("-f","lavfi","-i","color=s=64x64:d=1","-c:v","mpeg4",silent)
        with self.assertRaisesRegex(ValueError,"音轨"):
            media.probe(silent)

    def test_cleanup_after_error(self):
        with patch("vocaldesk.separate.ensure_model",side_effect=RuntimeError("model error")):
            with self.assertRaisesRegex(RuntimeError,"model error"):
                pipeline.run(self.job,nothing)
        self.assertEqual(list(self.job.destination.iterdir()),[])

    @unittest.skipUnless(os.environ.get("VOCALDESK_FULL")=="1","设置 VOCALDESK_FULL=1 测试真实模型")
    def test_real_model(self):
        # 一个跨过分离和 DSP 边界的长样本，再验证带偏移的视频。
        video=self.create_video(".mp4")
        t=np.arange(int(10.5*SR))/SR
        x=.28*np.sin(2*np.pi*330*t+3*np.sin(24*t))
        sf.write(self.source,np.c_[x,.9*x],SR)
        for source,keep in [(self.source, True),(video,False)]:
            job=pipeline.Job(source,self.job.destination,CUSTOM,PRESETS[CUSTOM],keep)
            events=[]
            result=pipeline.run(job,lambda pct,msg:events.append(pct))
            self.assertTrue(result.path.is_file())
            self.assertGreater(result.peak,.01)
            self.assertLessEqual(result.peak,dsp.CEILING)
            self.assertEqual(events,sorted(events))
            self.assertEqual(events[-1],100)
            if keep:
                self.assertTrue((result.cache/"04b-tuned.wav").exists())
                self.assertEqual(sf.info(result.cache/"04b-tuned.wav").frames,len(t))
                self.assertTrue((result.cache/"06b-ducked.wav").exists())
                tracks=[sf.read(result.cache/file)[0] for file in
                        ["01-source.wav","02-vocal.wav","03-instrumental.wav"]]
                np.testing.assert_allclose(tracks[1]+tracks[2],tracks[0],atol=1e-6)
                self.assertEqual(sf.info(result.path).frames,len(tracks[0]))
                self.assertEqual(sf.info(result.path).subtype,"PCM_24")
            else:
                self.assertIsNone(result.cache)
                self.assertEqual(video_hashes(source),video_hashes(result.path))
                self.assertEqual(len(list(job.destination.glob("VocalDesk-*"))),1)
