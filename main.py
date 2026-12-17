"""VocalDesk 桌面程序入口。"""
from pathlib import Path
import sys


def hide_own_console():
    """双击打包后的 exe 时隐藏随程序创建的黑色控制台窗口。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        buffer = (ctypes.c_uint32 * 4)()
        # 只有一个进程附着在该控制台时，说明窗口是本次双击新建的，可以隐藏。
        if kernel32.GetConsoleProcessList(buffer, 4) == 1:
            window = kernel32.GetConsoleWindow()
            if window:
                ctypes.windll.user32.ShowWindow(window, 0)
    except Exception:
        pass


def self_test():
    """不打开窗口，用合成音频跑完整个修音流程，用于验证打包产物。"""
    import tempfile
    import numpy as np
    import soundfile as sf
    from vocaldesk import pipeline
    from vocaldesk.settings import PRESETS

    print("VocalDesk 自检：生成 3 秒合成音频并执行完整修音流程")
    with tempfile.TemporaryDirectory(prefix="VocalDesk-selftest-") as tmp:
        root = Path(tmp)
        source = root / "selftest.wav"
        t = np.arange(44100 * 3) / 44100
        tone = 0.2 * np.sin(2 * np.pi * 220 * t) * (1 + 0.5 * np.sin(2 * np.pi * 0.5 * t))
        sf.write(source, np.column_stack((tone, tone)).astype("float32"), 44100)
        job = pipeline.Job(source, root / "out", "流行通用", PRESETS["流行通用"])
        result = pipeline.run(job, lambda value, msg: print(f"{value:3d}% {msg}") if msg else None)
        if not result.path.is_file():
            raise RuntimeError("自检未生成成品文件")
        info = sf.info(result.path)
        import math
        peak_db = 20 * math.log10(max(result.peak, 1e-9))
        print(f"自检通过：{result.path.name} · {info.frames / info.samplerate:.2f} s · 峰值 {peak_db:.2f} dBFS")
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--infer-child":
        # 必须在导入 PyQt6 之前分发，子进程只加载推理引擎，不加载 Qt 和多媒体 DLL。
        from vocaldesk import infer_child
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        infer_child.main()
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        return self_test()
    hide_own_console()
    from PyQt6.QtWidgets import QApplication
    from vocaldesk.gui import MainWindow
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    if len(sys.argv) > 1:
        window.select(Path(sys.argv[1]).expanduser().absolute())
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
