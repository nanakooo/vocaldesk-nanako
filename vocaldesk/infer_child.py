"""独立 Python 子进程入口。避免继承 GUI 中已经加载的 Qt 和多媒体 DLL。"""
import os
import sys

SHAPE = (1, 4, 3072, 256)
BYTES = 4*3072*256*4


def backend(name, path):
    threads = min(4, max(1,(os.cpu_count() or 2)-1))
    if name == "ort":
        import onnxruntime as ort
        if "CPUExecutionProvider" not in ort.get_available_providers():
            raise RuntimeError("ONNX Runtime CPU provider unavailable")
        if not path:
            return None
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = threads
        opt.enable_cpu_mem_arena = False
        sess = ort.InferenceSession(path, sess_options=opt, providers=["CPUExecutionProvider"])
        key = sess.get_inputs()[0].name
        return lambda x: sess.run(None, {key:x})[0]
    if name == "openvino":
        # 本地推理无需发送使用统计，仅在此子进程内关闭遥测。
        os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
        import openvino as ov
        core = ov.Core()
        if "CPU" not in core.available_devices:
            raise RuntimeError("OpenVINO CPU plugin unavailable")
        if not path:
            return None
        # read_model 接收内存中的字节，兼容 Windows 含中文的模型路径。
        with open(path,"rb") as f:
            model = core.read_model(f.read(), b"")
        model.reshape(list(SHAPE))
        compiled = core.compile_model(model, "CPU", {
            "INFERENCE_NUM_THREADS": threads, "INFERENCE_PRECISION_HINT":"f32"})
        return lambda x: compiled([x])[0]
    raise ValueError("Unknown engine")


def main():
    if os.name == "nt":
        # 缺失依赖时将错误返回给主程序，避免 Windows 弹出阻塞子进程的系统对话框。
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    run = backend(sys.argv[1], sys.argv[2] if len(sys.argv)>2 else None)
    import numpy as np
    pipe = sys.stdout.buffer
    pipe.write(b"VD_READY\n")
    pipe.flush()
    if run is None:
        return
    while True:
        data = sys.stdin.buffer.read(BYTES)
        if not data:
            return
        if len(data) != BYTES:
            raise RuntimeError("Incomplete input block")
        x = np.frombuffer(data, dtype=np.float32).reshape(SHAPE)
        y = np.asarray(run(x),dtype=np.float32,order="C")
        if y.shape != SHAPE or not np.isfinite(y).all():
            raise RuntimeError("Invalid model result")
        pipe.write(y.tobytes())
        pipe.flush()


if __name__ == "__main__":
    main()
