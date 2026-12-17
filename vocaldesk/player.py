"""内嵌音视频播放器。音频波形取自最终输出的真实采样峰值。"""
import math
from PyQt6.QtCore import Qt, QUrl, QPointF
from PyQt6.QtGui import QColor, QPainter, QPen, QLinearGradient, QImage
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimedia import QVideoSink
from PyQt6.QtWidgets import (QLabel, QPushButton, QSlider, QHBoxLayout, QVBoxLayout,
                             QStackedWidget, QWidget)


class Wave(QWidget):
    def __init__(self):
        super().__init__()
        self.peaks = []
        self.fraction = 0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor("#152c3f"))
        g.setColorAt(1, QColor("#0a4044"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(self.rect(), 11, 11)
        count = max(1, int((w-48)/4))
        maximum = max(max(self.peaks, default=1.), .0001)
        for i in range(count):
            u = i/count
            if self.peaks:
                start = int(u*len(self.peaks))
                end = max(start+1, int((i+1)/count*len(self.peaks)))
                amp = max(self.peaks[start:end])/maximum * h*.37
                color = "#63eed1" if u <= self.fraction else "#6b959f"
            else:
                amp = h*.19 * math.sin(u*math.pi)**2 * (.12+abs(math.sin(i*.13)*math.cos(i*.64)))
                color = "#4eb6ae"
            x = 24 + 4*i
            pen = QPen(QColor(color), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            y = h/2 if self.peaks else h*.4
            p.drawLine(QPointF(x, y-amp), QPointF(x, y+amp+1))
        if not self.peaks:
            p.setPen(QColor("#d1e9ed"))
            p.drawText(0, int(h*.64), w, int(h*.23), Qt.AlignmentFlag.AlignCenter,
                       "修音完成后，在这里试听或观看视频")
        p.end()


def clock(ms):
    seconds = max(0, ms//1000)
    return f"{seconds//60:02d}:{seconds%60:02d}"


class Video(QWidget):
    """保留最新解码帧，用 Qt 绘制，窗口缩放时保持宽高比。"""
    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.show_frame, Qt.ConnectionType.QueuedConnection)

    def show_frame(self, frame):
        if frame.isValid() and self.isVisible():
            self.image = frame.toImage()
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#102434"))
        if not self.image.isNull():
            size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            rect = self.rect()
            rect.setSize(size)
            rect.moveCenter(self.rect().center())
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(rect, self.image)
        else:
            p.setPen(QColor("#d1e9ed"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "点击播放，预览修音后的视频")
        p.end()


class Player(QWidget):
    def __init__(self, on_error):
        super().__init__()
        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.output.setVolume(.75)
        self.player.setAudioOutput(self.output)
        self.screen = QStackedWidget()
        self.wave = Wave()
        self.video = Video()
        self.screen.addWidget(self.wave)
        self.screen.addWidget(self.video)
        self.screen.setMinimumHeight(145)
        self.player.setVideoSink(self.video.sink)
        self.button = QPushButton("播放")
        self.button.setEnabled(False)
        self.button.clicked.connect(self.toggle)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setAccessibleName("播放位置")
        self.seek.setRange(0, 0)
        self.seek.setEnabled(False)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.seek.sliderReleased.connect(lambda: self.player.setPosition(self.seek.value()))
        self.seek.actionTriggered.connect(self.seek_action)
        self.time = QLabel("00:00 / 00:00")
        self.time.setObjectName("sub")
        row = QHBoxLayout()
        for widget in (self.button, self.seek, self.time):
            row.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.screen, 1)
        layout.addLayout(row)
        self.player.durationChanged.connect(self.duration)
        self.player.positionChanged.connect(self.position)
        self.player.playbackStateChanged.connect(
            lambda state: self.button.setText("暂停" if state == QMediaPlayer.PlaybackState.PlayingState else "播放"))
        self.player.errorOccurred.connect(lambda err, msg: on_error("内嵌播放失败，可用系统播放器打开。"+msg))

    def seek_action(self, action):
        if not self.seek.isSliderDown():
            self.player.setPosition(self.seek.sliderPosition())

    def reset(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.video.image = QImage()
        self.wave.peaks = []
        self.screen.setCurrentWidget(self.wave)
        self.button.setEnabled(False)
        self.duration(0)

    def load(self, result):
        self.wave.peaks = result.wave
        self.screen.setCurrentWidget(self.video if result.video else self.wave)
        self.button.setEnabled(True)
        self.player.setSource(QUrl.fromLocalFile(str(result.path)))
        self.position(0)

    def duration(self, value):
        self.seek.setRange(0, value)
        self.seek.setEnabled(value > 0)
        self.position(self.player.position())

    def position(self, value):
        if not self.seek.isSliderDown():
            self.seek.setValue(value)
        length = self.seek.maximum()
        self.time.setText(f"{clock(value)} / {clock(length)}")
        self.wave.fraction = value/max(1, length)
        self.wave.update()

    def toggle(self):
        if self.player.isPlaying():
            self.player.pause()
        else:
            if self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
                self.player.setPosition(0)
            self.player.play()
