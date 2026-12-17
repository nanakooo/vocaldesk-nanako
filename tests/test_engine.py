"""推理隔离、自动回退、双后端对照和 MP4 合成。"""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from vocaldesk import engine, pipeline, media, separate
from vocaldesk.settings import PRESETS, CUSTOM

FULL = os.environ.get("VOCALDESK_FULL") == "1"
OV = importlib.util.find_spec("openvino") is not None
ERROR = "DLL load failed while importing onnxruntime_pybind11_state"


class EngineTests(unittest.TestCase):
    def test_double_failure(self):
        with patch.object(engine, "Process",side_effect=ImportErrorStub):
            with self.assertRaises(engine.EngineError) as error:
                engine.Engine(None,mode="auto")
        for needle in ["repair.bat","OpenVINO","ONNX Runtime",ERROR]:
            self.assertIn(needle,str(error.exception))

    def test_child_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            child = Path(tmp)/"故障进程.py"
            child.write_text('import sys\nraise ImportError("'+ERROR+'")\n')
            with patch.object(engine,"CHILD",child):
                with self.assertRaisesRegex(engine.EngineError,"onnxruntime_pybind11_state"):
                    engine.Engine(None,mode="auto")

    def test_probe(self):
        with engine.Engine(None,mode="ort") as e:
            child = e.current.child
            self.assertNotEqual(child.pid,os.getpid())
        self.assertIsNotNone(child.poll())

    @unittest.skipUnless(FULL and OV, "需要 OpenVINO 和真实模型")
    def test_providers(self):
        model=separate.ensure_model(lambda *_:None)
        data=np.random.default_rng(55).normal(size=engine.SHAPE).astype("f")
        with engine.Engine(model,mode="ort") as session:
            expected=session(data)
        with engine.Engine(model,mode="openvino") as session:
            actual=session(data)
        self.assertLess(np.linalg.norm(expected-actual)/np.linalg.norm(expected),.001)

    @unittest.skipUnless(FULL and OV, "需要 OpenVINO 和真实模型")
    def test_ort_failure_to_mp4(self):
        # 使用独立进程真实触发相同的 ImportError，备用进程用 OpenVINO 推理并合并。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrapper = root/"引擎测试.py"
            wrapper.write_text(
                'import sys,runpy\nif sys.argv[1]=="ort": raise ImportError("'+ERROR+'")\n'
                'runpy.run_path('+ascii(str(engine.CHILD))+',run_name="__main__")\n',encoding="utf8")
            src = root/"测试样片.mp4"
            subprocess.check_call([media.binary("ffmpeg"),"-loglevel","error","-f","lavfi",
                "-i","testsrc2=s=160x112:r=24:d=2","-f","lavfi","-i","sine=frequency=220:d=2",
                "-c:v","mpeg4","-c:a","aac",str(src)],creationflags=media.FLAGS)
            events=[]
            with patch.object(engine,"CHILD",wrapper),patch.dict(os.environ,VOCALDESK_ENGINE="auto"):
                result=pipeline.run(pipeline.Job(src,root/"out",CUSTOM,PRESETS[CUSTOM]),
                                    lambda p,m:events.append((p,m)))
            self.assertTrue(any("切换备用" in m for _,m in events))
            self.assertTrue(any("OpenVINO" in m for _,m in events))
            self.assertEqual(events[-1][0],100)
            self.assertTrue(media.probe(result.path).video)
            self.assertGreater(result.peak,.001)
            self.assertLess(result.peak,.892)
            self.assertAlmostEqual(media.probe(result.path).duration,2.,delta=.08)


def ImportErrorStub(*args):
    raise engine.EngineError(ERROR)
