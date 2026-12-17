"""只通过信号回到 GUI 线程。取消标记可在线程繁忙时直接设置。"""
from threading import Event
import traceback

from PyQt6.QtCore import QThread, pyqtSignal


class Worker(QThread):
    progress = pyqtSignal(int, str)
    success = pyqtSignal(object)
    problem = pyqtSignal(str, str)
    aborted = pyqtSignal()

    def __init__(self, job, parent=None, matching=False):
        super().__init__(parent)
        self.job = job
        self.matching = matching
        self.cancelled = Event()

    def run(self):
        # 将 SciPy 与推理库等重依赖留在工作线程按需加载。
        try:
            from .pipeline import Cancelled, Job, run
            try:
                if self.matching:
                    from .reference import compare
                    result = compare(**self.job, notify=self.progress.emit, cancelled=self.cancelled.is_set)
                else:
                    result = run(Job(**self.job), self.progress.emit, self.cancelled.is_set)
            except Cancelled:
                self.aborted.emit()
            else:
                self.success.emit(result)
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            if isinstance(exc, MemoryError) or "allocate memory" in message.lower():
                message = "内存不足，请关闭其他程序，使用较短文件重试。"
            self.problem.emit(message, traceback.format_exc())
