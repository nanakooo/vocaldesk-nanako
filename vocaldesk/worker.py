"""只通过信号回到 GUI 线程。取消标记可在线程繁忙时直接设置。"""
from threading import Event
import traceback
from queue import Queue, Empty

from PyQt6.QtCore import QThread, pyqtSignal


class Worker(QThread):
    progress = pyqtSignal(int, str)
    success = pyqtSignal(object)
    problem = pyqtSignal(str, str)
    aborted = pyqtSignal()
    ready = pyqtSignal(object)
    audition = pyqtSignal(object)

    def __init__(self, job, parent=None, matching=False, *, mastering=False, preview=False):
        super().__init__(parent)
        self.job = job
        self.matching = matching
        self.mastering = mastering
        self.preview = preview
        self.cancelled = Event()
        self.graphical = False
        self.commands = Queue()

    def edit(self,folder,score,initial):
        """等待用户编辑时只有后台线程在等待，Qt 主线程持续接收事件。"""
        from .visual_audio import preview
        from .pipeline import Cancelled
        self.ready.emit((score, initial))
        cache = {}
        while not self.cancelled.is_set():
            try:
                cmd = self.commands.get(timeout=.1)
            except Empty:
                continue
            if cmd[0]=='commit':
                return cmd[1]
            _,token,edits,index,kind = cmd
            if not self.commands.empty():
                continue
            try:
                q = score.phrases[index]
                key = (index,kind,edits.notes[q.first:q.stop],edits.amount,edits.vibrato,edits.glide)
                if key not in cache:
                    if len(cache)>=4:
                        cache.pop(next(iter(cache)))
                    cache[key] = preview(folder,score,edits,index,kind)
                self.audition.emit((token,kind,*cache[key],None))
            except Exception as error:
                self.audition.emit((token,kind,b"",0,str(error)))
        raise Cancelled()

    def run(self):
        # 将 SciPy 与推理库等重依赖留在工作线程按需加载。
        try:
            from .pipeline import Cancelled, Job, MasterJob, run, run_edit, run_preview
            try:
                if self.matching:
                    from .reference import compare
                    result = compare(**self.job, notify=self.progress.emit, cancelled=self.cancelled.is_set)
                elif self.mastering:
                    result = run(MasterJob(**self.job), self.progress.emit, self.cancelled.is_set)
                elif self.preview:
                    result = run_preview(Job(**self.job), self.progress.emit, self.cancelled.is_set)
                elif self.graphical:
                    result = run_edit(Job(**self.job), self.progress.emit, self.cancelled.is_set, self.edit)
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
