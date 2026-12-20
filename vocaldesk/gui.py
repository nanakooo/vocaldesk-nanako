"""只在 Qt 主线程中读写控件，提交时冻结参数快照。"""
from dataclasses import astuple
from datetime import datetime
import math
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl, QTimer, pyqtSlot
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDoubleSpinBox, QFileDialog, QFrame,
                             QSpinBox, QTabWidget, QComboBox, QGridLayout, QHBoxLayout, QInputDialog,
                             QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                             QProgressBar, QPushButton, QScrollArea, QSlider, QVBoxLayout,
                             QWidget)

from .settings import Settings, PRESETS, SPECS, compressor_params
from .settings import PitchSettings, SCALES, ROOT_NOTES, RESOURCE
from .settings import EFFECT_LABELS, EFFECT_PRESETS, Effects, CUSTOM, DESCRIPTIONS, CLOSE, HALL, preset_tuning
from .settings import Rack, Band, RACK_LABELS, RACK_PRESETS, CRYSTAL, SOFT, MASTER_TARGET
from .worker import Worker
from .player import Player


def label(text, name=""):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text, slot, name=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.clicked.connect(slot)
    return b


def field(placeholder):
    edit = QLineEdit()
    edit.setReadOnly(True)
    edit.setPlaceholderText(placeholder)
    return edit


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(10)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def card():
    frame = QFrame()
    frame.setObjectName("paper")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 15, 20, 16)
    layout.setSpacing(10)
    return frame, layout


class StepSlider(QSlider):
    def wheelEvent(self, event):
        # 小屏幕下滚动窗口时，避免意外更改参数。
        event.ignore()


class PitchPanel(QFrame):
    """独立于音色预设的歌曲参数。切换音色时保留选定的调性。"""
    def __init__(self):
        super().__init__()
        self.setObjectName("pitch")
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 7, 12, 7)
        box.setSpacing(3)
        self.enabled = QCheckBox("自动纠正跑调")
        self.enabled.setToolTip("只修正稳定的单声部人声。关闭后保留原音高。")
        self.mode = QComboBox()
        self.mode.addItems(list(SCALES))
        self.mode.setAccessibleName("目标音阶")
        self.mode.setToolTip("不知道歌曲调性时，使用十二平均律，就近修正到半音。")
        self.root = QComboBox()
        self.root.addItems(list(ROOT_NOTES))
        self.root.setAccessibleName("歌曲主音")
        self.root.setToolTip("大调和自然小调可选主音。请按伴奏实际调性选择。")
        box.addLayout(row(self.enabled, None, self.mode, self.root))
        self.amount = StepSlider(Qt.Orientation.Horizontal)
        self.amount.setAccessibleName("音准修正力度")
        self.amount.setRange(0, 100)
        self.amount.setPageStep(5)
        self.amount.setToolTip("建议 50%～80%。0% 保留原音高，100% 更贴近目标音。")
        self.percent = label("", "val")
        self.percent.setFixedWidth(46)
        self.percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(row(label("修正力度"), self.amount, self.percent))
        self.amount.valueChanged.connect(lambda value: self.percent.setText(f"{value}%"))
        self.enabled.toggled.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.restore()

    def refresh(self):
        active = self.enabled.isChecked()
        self.mode.setEnabled(active)
        self.root.setEnabled(active and self.mode.currentText() != "十二平均律")
        self.amount.setEnabled(active)
        self.percent.setEnabled(active)

    def restore(self):
        self.apply(PitchSettings())

    def apply(self, opts):
        self.enabled.setChecked(opts.enabled)
        self.mode.setCurrentText(opts.scale)
        self.root.setCurrentIndex(opts.root)
        self.amount.setValue(opts.strength)
        self.refresh()

    def snapshot(self):
        return PitchSettings(self.enabled.isChecked(), self.amount.value(),
                             self.mode.currentText(), self.root.currentIndex())


class EffectPanel(QWidget):
    def __init__(self, invalidate):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(2,6,2,0)
        box.setSpacing(4)
        self.effects = []
        self.values = []
        box.addLayout(row(label("效果强度 · 0% 关闭该项", "sub"), None,
                          button("全部关闭",lambda: self.fill(Effects()),"text")))
        for title,hint in EFFECT_LABELS:
            slider = StepSlider(Qt.Orientation.Horizontal)
            slider.setRange(0,100)
            slider.setPageStep(5)
            slider.setAccessibleName(title)
            slider.setToolTip(hint)
            value = label("0%","val")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setFixedWidth(50)
            caption = label(title)
            caption.setFixedWidth(124)
            slider.valueChanged.connect(lambda n, widget=value: widget.setText(f"{n}%"))
            slider.valueChanged.connect(invalidate)
            self.effects.append(slider)
            self.values.append(value)
            box.addLayout(row(caption,slider,value))
            box.addWidget(label(hint,"sub"))
            box.addStretch(1)

    def fill(self, params):
        for slider,value in zip(self.effects,astuple(params)):
            slider.setValue(value)

    def snapshot(self):
        return Effects(*(s.value() for s in self.effects))


class RackPanel(QWidget):
    """同一份参数快照供两个修音入口使用，插件关闭时完整旁通。"""
    def __init__(self, invalidate):
        super().__init__()
        self.knobs = {}
        self.eq = []
        box = QVBoxLayout(self)
        box.setContentsMargins(1, 4, 1, 0)
        box.setSpacing(4)
        self.bypass = QCheckBox("旁通本页")
        self.bypass.toggled.connect(invalidate)
        self.bypass.setToolTip("暂时关闭录音室所有效果，不清空设置。原有基础与进阶效果继续生效。")
        self.master = QComboBox()
        self.master.addItem("关闭", 0)
        for n in range(-20, -9):
            self.master.addItem(f"{n} LUFS", n)
        self.master.setToolTip("整首 K 加权测量，最多提升 8 dB，限制采样间峰值，实际响度可能低于目标。")
        self.master.currentIndexChanged.connect(invalidate)
        box.addLayout(row(self.bypass, None, label("智能母带", "val"), self.master))
        self.pages = QTabWidget()
        self.pages.setDocumentMode(True)
        self.bypass.toggled.connect(self.pages.setDisabled)
        self.bypass.toggled.connect(self.master.setDisabled)
        box.addWidget(self.pages, 1)
        for title, keys in [("净化与音色", list(RACK_LABELS)[:6]), ("多段压缩", list(RACK_LABELS)[6:])]:
            page = QWidget()
            self.pages.addTab(page, title)
            section = QVBoxLayout(page)
            section.setSpacing(4)
            section.setContentsMargins(3, 8, 3, 0)
            for key in keys:
                caption, hint = RACK_LABELS[key]
                slider = StepSlider(Qt.Orientation.Horizontal)
                slider.setRange(0, 100)
                slider.setToolTip(hint)
                slider.setAccessibleName(caption)
                val = label("0%", "val")
                val.setFixedWidth(48)
                val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                slider.valueChanged.connect(lambda v, w=val: w.setText(f"{v}%"))
                slider.valueChanged.connect(invalidate)
                self.knobs[key] = slider
                name = label(caption)
                name.setFixedWidth(88)
                section.addLayout(row(name, slider, val))
                tip = label(hint, "sub")
                tip.setWordWrap(True)
                section.addWidget(tip)
                section.addStretch(1)
        eq = QWidget()
        self.pages.addTab(eq, "参数均衡器")
        stack = QVBoxLayout(eq)
        grid = QGridLayout()
        for j, s in enumerate(["频段", "频率 Hz", "增益 dB", "宽度 Q"]):
            grid.addWidget(label(s, "val"), 0, j)
        for k in range(4):
            grid.addWidget(label(str(k + 1)), k + 1, 0)
            widgets = []
            for j, (lo, hi, inc) in enumerate([(60, 16000, 10), (-9, 9, .5), (.3, 5, .1)]):
                w = QDoubleSpinBox() if j else QSpinBox()
                if j:
                    w.setDecimals(1)
                w.setRange(lo, hi)
                w.setSingleStep(inc)
                w.setMinimumWidth(82)
                w.setAccessibleName(f"频段 {k + 1} " + ["频率", "增益", "Q 值"][j])
                w.valueChanged.connect(invalidate)
                grid.addWidget(w, k + 1, j + 1)
                widgets.append(w)
            self.eq.append(widgets)
        stack.addLayout(grid)
        stack.addWidget(label("增益为 0 时关闭该段。Q 越大，调整的频率范围越窄。", "sub"))
        stack.addStretch()
        box.addLayout(row(label("吸气抑制控制换气声，气声增强只提亮演唱细节。", "sub"),
                          None, button("本页归零", lambda: self.fill(Rack()), "text")))

    def fill(self, r):
        self.bypass.setChecked(False)
        self.master.setCurrentIndex(self.master.findData(r.target))
        for k, w in self.knobs.items():
            w.setValue(getattr(r, k))
        for band, widgets in zip(r.bands, self.eq):
            for v, w in zip(astuple(band), widgets):
                w.setValue(v)

    def snapshot(self):
        if self.bypass.isChecked():
            return Rack()
        bands = tuple(Band(*(w.value() for w in widgets)) for widgets in self.eq)
        return Rack(**{k: w.value() for k, w in self.knobs.items()}, bands=bands, target=self.master.currentData())


class ReferencePanel(QWidget):
    def __init__(self, parameters):
        super().__init__()
        self.params = parameters
        self.path = None
        self.match = None
        box = QVBoxLayout(self)
        box.setContentsMargins(2,10,2,0)
        self.file = field("")
        self.file.setAcceptDrops(False)
        box.addLayout(row(label("目标音色","head"),None,button("使用内置参考", self.use_builtin, "text")))
        box.addLayout(row(self.file, button("选择参考文件",self.choose)))
        hint = label("比较当前设置下的主唱与参考人声，试听前可先检查建议。","sub")
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.analyze = QPushButton("分析并生成建议")
        self.analyze.setEnabled(False)
        box.addWidget(self.analyze)
        self.table = QGridLayout()
        self.table.setHorizontalSpacing(14)
        self.table.setVerticalSpacing(7)
        for column,heading in enumerate(["调整项目","分析时","建议值"]):
            self.table.addWidget(label(heading,"sub"),0,column)
        self.cells = []
        for i,k in enumerate((3,4,5,6),1):
            a,b = label("—"),label("—","val")
            self.table.addWidget(label(SPECS[k].label),i,0)
            self.table.addWidget(a,i,1)
            self.table.addWidget(b,i,2)
            self.cells.append((a,b))
        box.addLayout(self.table,1)
        self.note = label("","sub")
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.apply = button("应用建议",self.accept)
        self.undo = button("撤销应用",self.revert)
        box.addLayout(row(self.apply,self.undo))
        self.use_builtin()

    def use_builtin(self):
        self.path = None
        self.file.setText("内置 · 元气夏天")
        self.file.setToolTip("已提取参考人声的频谱与动态统计，无需原曲文件")
        self.invalidate()

    def choose(self):
        path,_ = QFileDialog.getOpenFileName(self,"选择另一首人声清晰的参考曲", "",
                 "音视频 (*.mp4 *.mkv *.mov *.wav *.mp3 *.m4a *.flac *.aac *.ogg *.webm *.avi);;全部文件 (*)")
        if path:
            self.path = Path(path)
            self.file.setText(self.path.name)
            self.file.setToolTip(str(self.path))
            self.invalidate()

    def invalidate(self):
        self.match = None
        self.apply.setEnabled(False)
        self.undo.setEnabled(False)
        for a,b in self.cells:
            a.setText("—")
            b.setText("—")
        self.note.setText("先在顶部选择你的录音，再点击分析。参考文件不会写入成品。")

    def show_result(self,result):
        self.match = result
        old,new = astuple(result.before),astuple(result.suggested)
        for (a,b),idx in zip(self.cells,(3,4,5,6)):
            a.setText(SPECS[idx].display(old[idx]))
            b.setText(SPECS[idx].display(new[idx]))
        changed = old != new
        note = "可应用建议，之后点击「开始修音」。" if changed else "当前参数已接近目标，或已到可调边界。"
        self.note.setText(f"有效片段 · 录音 {result.source.seconds:.1f} 秒 / 参考 {result.reference.seconds:.1f} 秒。"+note)
        self.apply.setEnabled(changed)
        self.undo.setEnabled(False)

    def accept(self):
        if self.match and self.params.snapshot() == self.match.before:
            self.params.set_basic(self.match.suggested)
            self.note.setText("已应用建议。点击「开始修音」生成成品，也可撤销。")
            self.apply.setEnabled(False)
            self.undo.setEnabled(True)

    def revert(self):
        if self.match and self.params.snapshot() == self.match.suggested:
            self.params.set_basic(self.match.before)
            self.show_result(self.match)


class Parameters(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("paper")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(21, 15, 21, 15)
        layout.setSpacing(6)
        self.reset = button("恢复默认", self.restore_all, "text")
        layout.addLayout(row(label("人声调校", "head"), None, self.reset))
        # 每个预设各自保存一份当前调校（基础参数 + 进阶效果 + 录音室），切换菜单时先存后取。
        self.states = {name: (PRESETS[name], EFFECT_PRESETS[name], RACK_PRESETS.get(name, Rack()))
                       for name in PRESETS}
        self.defaults = dict(self.states)
        self.descriptions = dict(DESCRIPTIONS)
        self.custom_names = []
        self.buttons = {}
        self.next_id = len(PRESETS)
        self.group = QButtonGroup(self)
        self.preset_bar = QGridLayout()
        self.preset_bar.setSpacing(6)
        for i, name in enumerate(PRESETS):
            b = QPushButton(name)
            b.setCheckable(True)
            self.group.addButton(b, i)
            self.buttons[name] = b
            self.preset_bar.addWidget(b, i // 3, i % 3)
        for column in range(3):
            self.preset_bar.setColumnStretch(column, 1)
        self.add_button = button("新建", self.prompt_add, "text")
        self.add_button.setToolTip("把当前基础参数和进阶效果保存为新的自定义参数项")
        self.remove_button = button("删除", self.prompt_delete, "text")
        self.remove_button.setToolTip("删除当前自定义参数项，内置预设不可删除")
        self.remove_button.setEnabled(False)
        options = QVBoxLayout()
        options.setSpacing(4)
        options.addLayout(self.preset_bar)
        tools = QHBoxLayout()
        tools.setSpacing(6)
        tools.addStretch(1)
        tools.addWidget(self.add_button)
        tools.addWidget(self.remove_button)
        options.addLayout(tools)
        self.group.button(0).setChecked(True)
        self.group.buttonClicked.connect(self.restore)
        layout.addLayout(options)
        self.description = label("", "sub")
        self.description.setFixedHeight(24)
        layout.addWidget(self.description)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs,1)
        base = QWidget()
        basics = QVBoxLayout(base)
        basics.setContentsMargins(1,7,1,0)
        basics.setSpacing(4)
        self.reference = ReferencePanel(self)
        self.advanced = EffectPanel(self.reference.invalidate)
        self.rack = RackPanel(self.reference.invalidate)
        self.tabs.addTab(base,"基础调音")
        self.tabs.addTab(self.advanced,"进阶效果")
        self.tabs.addTab(self.rack,"录音室")
        self.tabs.addTab(self.reference,"参考匹配")
        self.pitch = PitchPanel()
        basics.addWidget(self.pitch)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        self.sliders = []
        self.readouts = []
        self.values = [0]*len(SPECS)
        line = 0
        for i, spec in enumerate(SPECS):
            if i in (3, 6):
                divider = label("", "divider")
                divider.setFixedHeight(1)
                grid.addWidget(divider, line, 0, 1, 3)
                line += 1
            caption = label(spec.label)
            slider = StepSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(spec.label)
            slider.setRange(0, spec.ticks)
            slider.setSingleStep(1)
            slider.setPageStep(1)
            slider.setMinimumWidth(125)
            slider.valueChanged.connect(self.reference.invalidate)
            slider.valueChanged.connect(lambda tick, idx=i: self.update_value(idx, SPECS[idx].from_tick(tick)))
            # 若预设值落在两个刻度之间，首次手动拖动就采用标准刻度。
            slider.sliderPressed.connect(lambda idx=i: self.snap(idx))
            slider.actionTriggered.connect(lambda action, idx=i: self.snap(idx))
            readout = label("", "val")
            readout.setFixedWidth(78)
            readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.sliders.append(slider)
            self.readouts.append(readout)
            for col, item in enumerate((caption, slider, readout)):
                item.setToolTip(f"{spec.hint}\n范围 {spec.low} 至 {spec.high}，步长 {spec.step}")
                grid.addWidget(item, line, col)
            grid.setRowMinimumHeight(line, 26)
            grid.setRowStretch(line, 1)
            grid.setAlignment(slider, Qt.AlignmentFlag.AlignVCenter)
            line += 1
        basics.addLayout(grid, 1)
        self.detail = label("", "sub")
        self.detail.setFixedHeight(26)
        basics.addWidget(self.detail)
        self.previous_preset = None
        self.restore()

    def restore_all(self):
        """恢复当前预设的出厂参数，并清除本次会话中对该预设的临时调整。"""
        self.pitch.restore()
        name = self.preset
        self.states[name] = self.defaults[name]
        self.reference.invalidate()
        self.apply_state(self.states[name])
        if name in (CUSTOM, CLOSE, HALL, SOFT, CRYSTAL):
            self.pitch.apply(preset_tuning(name))
        self.description.setText(self.descriptions[name])
        self.previous_preset = name
        self.remove_button.setEnabled(name in self.custom_names)
        self.update_hints()

    def capture(self):
        return self.snapshot(), self.advanced.snapshot(), self.rack.snapshot()

    def apply_state(self, state):
        self.set_basic(state[0])
        self.advanced.fill(state[1])
        self.rack.fill(state[2])

    def snap(self, index):
        self.reference.invalidate()
        self.update_value(index, SPECS[index].from_tick(self.sliders[index].sliderPosition()))

    @property
    def preset(self):
        return self.group.checkedButton().text()

    def update_value(self, index, value):
        self.values[index] = value
        self.readouts[index].setText(SPECS[index].display(value))
        if index == 6:
            threshold, ratio, _, _, makeup = compressor_params(value)
            self.detail.setText(f"压缩阈值 {threshold:.1f} dB   ·   比例 {ratio:.2f}∶1   ·   补偿 +{makeup:.2f} dB")

    def restore(self):
        current = self.preset
        # 离开一个预设前，把刚刚调整的基础参数和进阶效果存回该预设。
        if self.previous_preset and self.previous_preset != current and self.previous_preset in self.states:
            self.states[self.previous_preset] = self.capture()
        self.description.setText(self.descriptions[current])
        self.reference.invalidate()
        self.apply_state(self.states[current])
        if current in (CUSTOM, CLOSE, HALL, SOFT, CRYSTAL):
            self.pitch.apply(preset_tuning(current))
        elif self.previous_preset in (CUSTOM, CLOSE, HALL, SOFT, CRYSTAL) and self.pitch.snapshot() == preset_tuning(self.previous_preset):
            self.pitch.restore()
        self.previous_preset = current
        self.remove_button.setEnabled(current in self.custom_names)
        self.update_hints()

    def update_hints(self):
        spec = SPECS[7]
        note = ("立体声长混响 · 预延迟 60 ms / 衰减 2.6 秒" if self.preset == HALL else spec.hint)
        self.sliders[7].setToolTip(f"{note}\n范围 {spec.low} 至 {spec.high}，步长 {spec.step}")

    def unique_name(self):
        index = 1
        while f"自定义 {index}" in self.states:
            index += 1
        return f"自定义 {index}"

    def add_custom(self, name):
        """把当前参数保存为一个新的自定义参数项，并选中它。"""
        name = (name or "").strip()
        if not name or len(name) > 12 or name in self.states:
            return False
        state = self.capture()
        self.states[name] = state
        self.defaults[name] = state
        self.descriptions[name] = "自定义参数项，切换预设时会自动保存调整"
        self.custom_names.append(name)
        b = QPushButton(name)
        b.setCheckable(True)
        slot = self.next_id
        self.group.addButton(b, slot)
        self.next_id += 1
        self.buttons[name] = b
        self.preset_bar.addWidget(b, slot // 3, slot % 3)
        b.setChecked(True)
        # 新预设的初始值就是当前界面状态，无需重新填值，也不会改动当前音准设置。
        self.previous_preset = name
        self.description.setText(self.descriptions[name])
        self.reference.invalidate()
        self.remove_button.setEnabled(True)
        return True

    def prompt_add(self):
        text, ok = QInputDialog.getText(self, "新建自定义参数项", "名称（最多 12 个字符）：",
                                        text=self.unique_name())
        if not ok:
            return
        if not self.add_custom(text):
            QMessageBox.information(self, "无法添加", "名称为空、超过 12 个字符或与现有预设重名。")

    def remove_custom(self, name=None):
        """删除自定义参数项；内置预设返回 False。"""
        name = name or self.preset
        if name not in self.custom_names:
            return False
        if name == self.preset:
            fallback = self.group.button(0)
            fallback.setChecked(True)
            self.restore()
        b = self.buttons.pop(name)
        self.group.removeButton(b)
        self.preset_bar.removeWidget(b)
        b.deleteLater()
        self.custom_names.remove(name)
        self.states.pop(name, None)
        self.defaults.pop(name, None)
        self.descriptions.pop(name, None)
        if self.previous_preset == name:
            self.previous_preset = self.preset
        self.remove_button.setEnabled(self.preset in self.custom_names)
        return True

    def prompt_delete(self):
        name = self.preset
        if name not in self.custom_names:
            return
        answer = QMessageBox.question(self, "删除自定义参数项", f"确定删除「{name}」吗？")
        if answer == QMessageBox.StandardButton.Yes:
            self.remove_custom(name)

    def set_basic(self, values):
        for i, (value, spec, slider) in enumerate(zip(astuple(values), SPECS, self.sliders)):
            slider.blockSignals(True)
            slider.setValue(round((value-spec.low)/spec.step))
            slider.blockSignals(False)
            self.update_value(i, value)

    def snapshot(self):
        return Settings(*self.values)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("清唱 · VocalDesk  |  本地人声修音")
        self.setStyleSheet((RESOURCE / "vocaldesk" / "style.qss").read_text(encoding="utf8"))
        self.worker = None
        self.editor = None
        self.closing = False
        self.source = self.destination = self.result = None
        self.last_message = ""
        self.setAcceptDrops(True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.setCentralWidget(scroll)
        desk = QWidget()
        desk.setObjectName("desk")
        scroll.setWidget(desk)
        body = QVBoxLayout(desk)
        body.setContentsMargins(24, 14, 24, 18)
        body.setSpacing(14)
        body.addLayout(row(label("清唱  /  VocalDesk", "brand"), label("本地人声修音", "sub"),
                           None, label("CPU  ·  44.1 kHz  ·  立体声", "tag")))
        self.files, paths = card()
        self.filetype = label("待选", "tag")
        self.source_edit = field("选择或拖入音视频文件，支持 MP4、MOV、MKV、WAV、MP3、M4A 等")
        self.source_edit.setAcceptDrops(False)
        self.dest_edit = field("默认在原文件旁创建「修音输出」文件夹")
        self.dest_edit.setAcceptDrops(False)
        self.keep = QCheckBox("保留中间缓存")
        self.keep.setToolTip("不勾选时，成功、失败或取消后均清理本次临时音轨。模型缓存独立保留。")
        paths.addLayout(row(label("原始文件"), self.source_edit, self.filetype,
                            button("选择文件", self.choose)))
        paths.addLayout(row(label("输出目录"), self.dest_edit, self.keep,
                            button("更改目录", self.choose_dest)))
        body.addWidget(self.files)
        panes = QHBoxLayout()
        panes.setSpacing(14)
        self.parameters = Parameters()
        self.parameters.reference.analyze.clicked.connect(self.analyze_reference)
        panes.addWidget(self.parameters, 10)
        right, box = card()
        self.external = button("系统播放器", self.open_file, "text")
        self.external.setEnabled(False)
        box.addLayout(row(label("成品试听", "head"), None, self.external))
        self.player = Player(self.append)
        box.addWidget(self.player, 1)
        self.path = field("成品路径将在处理完成后显示")
        self.folder = button("打开输出文件夹", self.open_folder)
        self.folder.setEnabled(False)
        box.addLayout(row(self.path, self.folder))
        self.status = label("等待选择文件", "head")
        self.percentage = label("0%", "val")
        box.addLayout(row(self.status, None, self.percentage))
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setValue(0)
        box.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setFixedHeight(86)
        self.log.setPlaceholderText("处理日志 · 首次运行需下载约 64 MiB 人声模型")
        box.addWidget(self.log)
        actions = QHBoxLayout()
        self.start = button("开始修音", self.begin, "go")
        self.start.setEnabled(False)
        self.graph = button("图形化修音", self.graphical)
        self.graph.setEnabled(False)
        self.graph.setToolTip("分离人声后进入音高画布，确认后按当前音色预设导出。不会重复应用左侧自动纠音。")
        self.master = button("一键母带", self.mastering)
        self.master.setEnabled(False)
        self.master.setToolTip(f"直接对所选文件的音轨进行响度标准化与限幅，目标 {MASTER_TARGET} LUFS。")
        self.cancel = button("取消任务", self.stop)
        self.cancel.setEnabled(False)
        actions.addWidget(self.start, 1)
        actions.addWidget(self.graph)
        actions.addWidget(self.master)
        actions.addWidget(self.cancel)
        box.addLayout(actions)
        panes.addWidget(right, 11)
        body.addLayout(panes, 1)
        rect = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1140, rect.width()-30), min(820, rect.height()-45))

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if self.worker is None and len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.worker is None:
            self.select(Path(event.mimeData().urls()[0].toLocalFile()))
            event.acceptProposedAction()

    def append(self, text):
        self.log.appendPlainText(datetime.now().strftime("%H:%M:%S  ") + text)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择唱歌音视频", "",
            "音视频 (*.mp4 *.mkv *.mov *.wav *.mp3 *.m4a *.flac *.aac *.ogg *.webm *.avi);;全部文件 (*)")
        if path:
            self.select(Path(path))

    def select(self, path):
        if self.worker is not None or not path.is_file():
            return
        self.source = path
        self.parameters.reference.invalidate()
        self.parameters.reference.analyze.setEnabled(True)
        self.source_edit.setText(str(path))
        self.source_edit.setToolTip(str(path))
        self.filetype.setText(path.suffix[1:].upper()[:8] or "媒体")
        self.update_dest()
        self.clear_output()
        self.start.setEnabled(True)
        self.graph.setEnabled(True)
        self.master.setEnabled(True)
        self.status.setText("准备就绪")

    def choose_dest(self):
        folder = QFileDialog.getExistingDirectory(self, "选择输出目录")
        if folder:
            self.destination = Path(folder)
            self.update_dest()

    def update_dest(self):
        self.dest = self.destination or (self.source.parent / "修音输出" if self.source else Path.home() / "修音输出")
        self.dest_edit.setText(str(self.dest))
        self.dest_edit.setToolTip(str(self.dest))

    def clear_output(self):
        self.player.reset()
        self.result = None
        self.external.setEnabled(False)
        self.folder.setEnabled(False)
        self.path.clear()
        self.path.setToolTip("")
        self.log.clear()
        self.progress.setValue(0)
        self.percentage.setText("0%")
        self.last_message = ""

    def begin(self):
        if self.worker is not None or not self.source:
            return
        self.clear_output()
        self.launch(False)

    def analyze_reference(self):
        if self.worker is not None or not self.source:
            return
        self.parameters.reference.invalidate()
        self.progress.setValue(0)
        self.percentage.setText("0%")
        self.last_message = ""
        self.launch(True)

    def graphical(self):
        if self.worker is not None or not self.source:
            return
        self.clear_output()
        self.launch(False, graphical=True)

    def mastering(self):
        if self.worker is not None or not self.source:
            return
        self.clear_output()
        self.launch(False, mastering=True)

    @pyqtSlot(object)
    def open_editor(self, score):
        if not self.worker or self.closing or self.worker.cancelled.is_set():
            return
        try:
            from .editor import PitchEditor
            editor = PitchEditor(score, self.worker, self.source.name, self)
            self.editor = editor
            editor.finished.connect(self.editor_done)
            editor.open()
        except Exception:
            import traceback
            self.stop()
            self.failed("无法启动音高画布", traceback.format_exc())

    @pyqtSlot(int)
    def editor_done(self, code):
        editor, self.editor = self.editor, None
        if editor:
            if self.worker and not self.worker.cancelled.is_set():
                if code:
                    self.worker.commands.put(("commit", editor.state))
                else:
                    self.stop()
            editor.deleteLater()

    def launch(self, matching, graphical=False, *, mastering=False):
        self.graph.setEnabled(False)
        self.master.setEnabled(False)
        self.files.setEnabled(False)
        self.parameters.setEnabled(False)
        self.start.setEnabled(False)
        if mastering:
            self.master.setText("正在母带处理…")
        else:
            self.start.setText("正在分析…" if matching else "正在修音…")
        self.cancel.setEnabled(True)
        self.status.setText("正在加载处理模块")
        if mastering:
            job = dict(source=self.source, destination=self.dest, keep=self.keep.isChecked())
        else:
            job = dict(source=self.source, params=self.parameters.snapshot(), preset=self.parameters.preset,
                       effects=self.parameters.advanced.snapshot(), rack=self.parameters.rack.snapshot())
            if matching:
                job.update(reference=self.parameters.reference.path)
            else:
                job.update(destination=self.dest, keep=self.keep.isChecked(), tuning=self.parameters.pitch.snapshot())
        worker = Worker(job, self, matching=matching, mastering=mastering)
        self.worker = worker
        queued = Qt.ConnectionType.QueuedConnection
        if graphical:
            worker.graphical = True
            worker.ready.connect(self.open_editor, queued)
        worker.progress.connect(self.on_progress, queued)
        worker.success.connect(self.matched if matching else self.completed, queued)
        worker.problem.connect(self.failed, queued)
        worker.aborted.connect(self.aborted, queued)
        worker.finished.connect(self.unlock, queued)
        worker.start()

    @pyqtSlot(int, str)
    def on_progress(self, pct, message):
        self.progress.setValue(pct)
        self.percentage.setText(f"{pct}%")
        if not self.worker or not self.worker.cancelled.is_set():
            self.status.setText(message if len(message) < 26 else message[:23]+"…")
        if message != self.last_message:
            self.append(message)
            self.last_message = message

    @pyqtSlot(object)
    def matched(self,result):
        self.parameters.tabs.setCurrentWidget(self.parameters.reference)
        self.parameters.reference.show_result(result)
        self.status.setText("分析完成 · 请检查推荐值")

    @pyqtSlot(object)
    def completed(self, result):
        self.result = result
        self.status.setText("母带完成" if self.worker and self.worker.mastering else "修音完成")
        self.path.setText(str(result.path))
        self.path.setToolTip(str(result.path))
        self.folder.setEnabled(True)
        self.external.setEnabled(True)
        peak = f"{20*math.log10(result.peak):.2f} dBFS" if result.peak else "静音"
        self.append("成品峰值 " + peak)
        if not self.closing:
            self.player.load(result)

    @pyqtSlot(str, str)
    def failed(self, message, details):
        self.status.setText("处理失败")
        self.append(details)
        if not self.closing:
            dlg = QMessageBox(QMessageBox.Icon.Warning, "处理失败", message[:600], parent=self)
            dlg.setDetailedText(details)
            dlg.exec()

    def stop(self):
        if self.worker:
            self.worker.cancelled.set()
            self.status.setText("正在取消，等待当前处理块结束")
            self.cancel.setEnabled(False)

    @pyqtSlot()
    def aborted(self):
        self.status.setText("已取消")
        self.append("已取消任务")

    @pyqtSlot()
    def unlock(self):
        if self.editor:
            self.editor.reject()
        self.worker.deleteLater()
        self.worker = None
        self.graph.setEnabled(self.source is not None)
        self.master.setEnabled(self.source is not None)
        self.master.setText("一键母带")
        self.files.setEnabled(True)
        self.parameters.setEnabled(True)
        self.start.setEnabled(True)
        self.start.setText("开始修音")
        self.cancel.setEnabled(False)
        if self.closing:
            QTimer.singleShot(0, self.close)

    def open_folder(self):
        if self.result:
            self.open_path(self.result.path.parent)

    def open_file(self):
        if self.result:
            self.player.player.stop()
            self.open_path(self.result.path)

    def open_path(self, path):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.append("系统无法打开：" + str(path))

    def closeEvent(self, event):
        if self.worker is not None:
            event.ignore()
            if not self.closing and QMessageBox.question(self, "退出", "取消当前任务并退出？") == QMessageBox.StandardButton.Yes:
                self.closing = True
                self.stop()
                if not self.worker:
                    QTimer.singleShot(0, self.close)
            return
        self.player.player.stop()
        event.accept()
