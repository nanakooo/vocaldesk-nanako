"""可视化人声编辑器。GUI 仅写入不可变操作快照，声音由 Worker 渲染。"""
from dataclasses import replace
from PyQt6.QtCore import Qt, QBuffer, QIODevice, QUrl, pyqtSlot
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtMultimedia import QMediaPlayer,QAudioOutput
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QCheckBox,QComboBox,QScrollBar,
                             QHBoxLayout,QApplication,QWidget,QScrollArea,QPushButton)
from .gui import button, label, row, card, StepSlider
from .score import Edits
from .roll import Roll, name
from .settings import GRAPHICAL_HINTS


class PitchEditor(QDialog):
    def __init__(self,score,worker,filename,parent=None, *, initial=None):
        super().__init__(parent)
        self.setWindowTitle("清唱  /  图形化修音    ·    "+filename)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)
        self.score=score
        self.worker=worker
        self.state=Edits(score.original) if initial is None else initial
        self.history=[]
        self.future=[]
        self.sliding=None
        self.token=0
        self.mode=''
        self.buffer=None
        self.audio=QAudioOutput(self)
        self.audio.setVolume(.8)
        self.player=QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.positionChanged.connect(self.position)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.errorOccurred.connect(self.play_error)
        worker.audition.connect(self.receive,Qt.ConnectionType.QueuedConnection)
        self.setStyleSheet(self.styleSheet()+"""
            QDialog, QWidget#workspace {background:#eff3f5;}
            QPushButton {padding:6px 11px;}
            QLabel#legend {color:#42636e; font-size:13px;}
            QCheckBox {font-weight:600; color:#00786b;}
            QScrollBar:horizontal {height:12px; background:#dae5e9; border-radius:5px;}
            QScrollBar::handle:horizontal {background:#76a3ae; min-width:24px; border-radius:5px;}
            QScrollBar::sub-line:horizontal,QScrollBar::add-line:horizontal {width:0;}
        """)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        desk=QWidget()
        desk.setObjectName('workspace')
        scroll.setWidget(desk)
        body=QVBoxLayout(desk)
        body.setContentsMargins(19,14,19,15)
        body.setSpacing(10)
        self.count=label(f'{len(score.phrases)} 句   /   {len(score.original)} 个音符','tag')
        self.undo_btn=button('撤销  Ctrl+Z',self.undo)
        self.redo_btn=button('重做',self.redo)
        self.snap=QCheckBox('半音吸附')
        self.snap.setChecked(True)
        self.snap.setToolTip(GRAPHICAL_HINTS[0][1])
        self.snap.setAccessibleDescription(GRAPHICAL_HINTS[0][1])
        body.addLayout(row(label('图形化修音','brand'),self.count,None,self.snap,
                           self.undo_btn,self.redo_btn))
        frame,plot=card()
        plot.setContentsMargins(15,10,15,11)
        plot.setSpacing(6)
        body.addWidget(frame,1)
        self.canvas=Roll(score)
        self.canvas.state=self.state
        self.snap.toggled.connect(lambda b:setattr(self.canvas,'magnet',b))
        self.combo=QComboBox()
        self.combo.setMaxVisibleItems(15)
        for j,q in enumerate(score.phrases):
            self.combo.addItem(f'第 {j+1} 句    {q.start/100:.1f} – {q.end/100:.1f} 秒')
        self.prev=button('上一句',lambda:self.go(-1))
        self.next=button('下一句',lambda:self.go(1))
        self.locate=button('定位疑似偏音',self.next_flag,'text')
        self.suspects=[i for i,n in enumerate(score.original) if n.severity==2]
        self.locate.setEnabled(bool(self.suspects))
        self.locate.setToolTip('按原唱音符与最近半音的距离标色。红色只提醒复听，不一定是唱错。')
        self.minus=button('−',lambda:self.zoom(-1))
        self.plus=button('＋',lambda:self.zoom(1))
        self.ratio=label('100%','sub')
        plot.addLayout(row(self.prev,self.combo,self.next,self.locate,None,
                           label("时间缩放","sub"),self.minus,self.ratio,self.plus))
        legend=QLabel('<span style="color:#00865e">● 较准</span>&nbsp;&nbsp;&nbsp;&nbsp;'
                      '<span style="color:#9a6b04">● 轻微偏音</span>&nbsp;&nbsp;&nbsp;&nbsp;'
                      '<span style="color:#c34624">● 疑似偏音</span>&nbsp;&nbsp;&nbsp;&nbsp;'
                      '白线为原唱音高，虚线为最近半音。颜色按原唱标记。')
        legend.setObjectName("legend")
        plot.addWidget(legend)
        plot.addWidget(self.canvas,1)
        self.bar=QScrollBar(Qt.Orientation.Horizontal)
        self.bar.setRange(0,0)
        self.bar.valueChanged.connect(self.pan)
        plot.addWidget(self.bar)
        self.detail=label('','val')
        plot.addLayout(row(self.detail,None,label('上下改音高  ·  左右移时间  ·  拖边缘改范围','sub')))
        self.canvas.changed.connect(self.describe)
        self.canvas.began.connect(self.stop)
        self.canvas.edited.connect(self.change)
        self.canvas.zoom.connect(self.zoom)
        self.combo.currentIndexChanged.connect(self.focus_phrase)
        panel,settings=card()
        settings.setContentsMargins(15,11,15,12)
        settings.setSpacing(8)
        body.addWidget(panel)
        self.full=button('全曲自动修音',lambda:self.action('all',True))
        self.fix=button('修准当前句',lambda:self.action('phrase',True))
        self.one=button('还原当前音符',lambda:self.action('one',False))
        self.region=button('还原当前句',lambda:self.action('phrase',False))
        self.clear=button('还原全曲音高',lambda:self.action('all',False))
        self.full.setToolTip("按当前力度处理全部音符，覆盖手动音高。可撤销。")
        self.fix.setToolTip("只自动修正当前句，其他句子保持不变。")
        settings.addLayout(row(self.full,self.fix,None,self.one,self.region,self.clear))
        self.align_button = button("智能对齐", self.align)
        self.align_button.setEnabled(bool(score.beats))
        self.align_button.setToolTip("对齐整首歌中靠近伴奏重音的起音，保留手动拖动的时间。")
        self.strength = StepSlider(Qt.Orientation.Horizontal)
        self.strength.setAccessibleName("节奏对齐力度")
        self.strength.setRange(0, 100)
        self.strength.setValue(60)
        self.strength.setMaximumWidth(140)
        self.strength.setToolTip("先调力度，再点击智能对齐。力度越大，起音越靠近蓝色虚线。")
        percent = label("60%", "val")
        self.strength.valueChanged.connect(lambda value: percent.setText(f"{value}%"))
        self.reset_time = button("还原全曲节奏", lambda: self.change(self.state.reset_timing()))
        self.mix_before = button("对齐前合听", lambda: self.listen('mix_before'))
        self.mix_after = button("对齐后合听", lambda: self.listen('mix'))
        beat_hint = "蓝色虚线为伴奏重音" if score.beats else "未检测到稳定节拍，可左右拖动"
        settings.addLayout(row(self.align_button, self.strength, percent, label(beat_hint, "sub"),
                               None, self.reset_time, self.mix_before, self.mix_after))
        self.controls={}
        strip=QHBoxLayout()
        strip.setSpacing(25)
        for field, (title, hint) in zip(('amount', 'vibrato', 'glide'), GRAPHICAL_HINTS[1:], strict=True):
            val=label('','val')
            slider=StepSlider(Qt.Orientation.Horizontal)
            slider.setRange(0,100)
            slider.setAccessibleName(title)
            slider.setToolTip(hint)
            slider.setAccessibleDescription(hint)
            self.controls[field]=(slider,val)
            group=QVBoxLayout()
            group.setSpacing(1)
            caption = label(title)
            caption.setToolTip(hint)
            group.addLayout(row(caption,None,val))
            group.addWidget(slider)
            strip.addLayout(group,1)
            slider.sliderPressed.connect(self.begin_slider)
            slider.sliderReleased.connect(self.end_slider)
            slider.valueChanged.connect(lambda v,key=field:self.slide(key,v))
        settings.addLayout(strip)
        self.help=label('拖音符中间，向左提前、向右推迟。合听会加入原伴奏，满意后点「应用修音并返回」。','sub')
        settings.addWidget(self.help)
        self.before=button('听修前',lambda:self.listen('before'))
        self.after=button('只听当前句',lambda:self.listen('after'))
        self.after.setToolTip('仅播放当前句修后的人声，不叠加其他 DSP 效果')
        self.ab=button('修前 / 修后对比',lambda:self.listen('ab'))
        self.halt=button('停止',self.stop)
        self.status=label('就绪','val')
        self.confirm=button('应用修音并返回',self.accept,'go')
        self.confirm.setToolTip("应用当前的音高编辑，返回主界面继续调音与试听。")
        self.discard=button('放弃本次编辑',self.reject)
        body.addLayout(row(self.before,self.after,self.ab,self.halt,self.status,None,
                           self.discard,self.confirm))
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        for key,callback in [('Ctrl+Z',self.undo),('Ctrl+Y',self.redo),('Ctrl+Shift+Z',self.redo)]:
            QShortcut(QKeySequence(key),self,activated=callback)
        if score.phrases:
            self.focus_phrase(0)
        else:
            for w in [self.before,self.after,self.ab,self.halt,self.combo,self.prev,self.next,self.minus,self.plus,panel,self.snap]:
                w.setEnabled(False)
            self.detail.setText('未识别到稳定人声')
        self.sync()
        rect=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1180,rect.width()-24),min(795,rect.height()-50))

    def describe(self):
        c=self.canvas
        self.one.setEnabled(c.current is not None)
        self.region.setText('还原选区' if len(c.selected)>1 else '还原当前句')
        if c.current is None:
            self.detail.setText('点击音符开始编辑')
            return
        n=c.state.notes[c.current]
        v=n.height(c.state.amount)
        desc={'auto':'自动修准','manual':'手动调整','raw':'原唱'}[n.mode]
        self.detail.setText(f'已选 {len(c.selected)} 个   ·   {desc}   ·   {name(v)}   ·   时间 {n.shift*10:+d} 毫秒')

    def align(self):
        updated = self.state.align(self.score, self.strength.value())
        changed = sum(a.shift != b.shift for a, b in zip(updated.notes, self.state.notes))
        self.change(updated)
        self.status.setText(f"已调整 {changed} 个起音" if changed else "没有新的调整")

    def go(self,step):
        self.combo.setCurrentIndex(max(0,min(len(self.score.phrases)-1,self.combo.currentIndex()+step)))

    def focus_phrase(self,index):
        if index<0:
            return
        self.stop()
        self.prev.setEnabled(index>0)
        self.next.setEnabled(index<len(self.score.phrases)-1)
        self.canvas.focus_phrase(index)
        self.zoom(0)

    def next_flag(self):
        if not self.suspects:
            return
        current=self.canvas.current
        start=current if current is not None else self.canvas.phrase.first-1
        i=next((j for j in self.suspects if j>start),self.suspects[0])
        self.combo.setCurrentIndex(self.score.original[i].phrase)
        self.canvas.select(i)
        self.center()

    def center(self):
        c=self.canvas
        if c.current is not None:
            n=self.state.notes[c.current]
            self.bar.setValue(round((n.start+n.end-self.bar.pageStep())/2-c.phrase.start))

    def zoom(self,step):
        if not self.score.phrases:
            return
        c=self.canvas
        c.scale=min(5.,max(1.,c.scale+step*.5)) if step else 1.
        width=c.phrase.end-c.phrase.start
        visible=round(width/c.scale)
        self.bar.setPageStep(visible)
        self.bar.setRange(0,width-visible)
        self.minus.setEnabled(c.scale>1)
        self.plus.setEnabled(c.scale<5)
        self.ratio.setText(f'{c.scale:.0%}')
        self.center()
        self.pan(self.bar.value())

    def pan(self,v):
        self.canvas.pan=v
        self.canvas.update()

    def sync(self):
        c=self.canvas
        c.state=self.state
        for key,(slider,label_) in self.controls.items():
            value=getattr(self.state,key)
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)
            label_.setText(f'{value}%')
        if self.score.phrases:
            for i in c.phrase.ids():
                m=self.state.notes[i].height(self.state.amount)
                c.high=max(c.high,round(m)+1)
                c.low=min(c.low,round(m)-1)
            self.describe()
        c.update()
        self.undo_btn.setEnabled(bool(self.history))
        self.redo_btn.setEnabled(bool(self.future))

    def change(self,new):
        if new==self.state:
            return
        self.stop()
        if self.sliding is None:
            self.history=(self.history+[(self.state,self.canvas.index)])[-80:]
            self.future.clear()
        self.state=new
        self.sync()

    def begin_slider(self):
        self.sliding=self.state

    def slide(self,key,value):
        self.change(replace(self.state,**{key:value}))

    def end_slider(self):
        if self.sliding is not None and self.state!=self.sliding:
            self.history=(self.history+[(self.sliding,self.canvas.index)])[-80:]
            self.future.clear()
        self.sliding=None
        self.sync()

    def undo(self):
        if self.history and not self.canvas.drag:
            self.stop()
            new,index=self.history.pop()
            self.future.append((self.state,index))
            self.state=new
            self.sync()
            self.combo.setCurrentIndex(index)

    def redo(self):
        if self.future and not self.canvas.drag:
            self.stop()
            new,index=self.future.pop()
            self.history.append((self.state,index))
            self.state=new
            self.sync()
            self.combo.setCurrentIndex(index)

    def action(self,scope,auto):
        if not self.score.phrases:
            return
        c=self.canvas
        if scope=='all':
            ids=range(len(self.state.notes))
        elif scope=='one':
            if c.current is None:
                return
            ids=[c.current]
        elif not auto and len(c.selected)>1:
            ids=c.selected
        else:
            ids=c.phrase.ids()
        self.change(self.state.apply(self.score,ids,auto))

    def stop(self):
        self.token+=1
        self.mode=''
        self.player.stop()
        self.canvas.cursor_frame=None
        self.canvas.update()
        self.status.setText('就绪')

    def listen(self,kind):
        self.stop()
        self.status.setText('正在合成当前句…')
        self.worker.commands.put(('preview',self.token,self.state,self.canvas.index,kind))

    @pyqtSlot(object)
    def receive(self,result):
        token,kind,data,ms,error=result
        if token!=self.token or not self.isVisible():
            return
        if error:
            self.status.setText('试听失败')
            self.help.setText(error[:70])
            return
        self.player.setSource(QUrl())
        old=self.buffer
        self.buffer=QBuffer(self)
        self.buffer.setData(data)
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.ms=ms
        self.mode=kind
        self.player.setSourceDevice(self.buffer,QUrl('memory.wav'))
        if old is not None:
            old.deleteLater()
        self.position(0)
        self.player.play()

    def position(self,ms):
        if not self.mode:
            return
        after=self.mode=='after' or (self.mode=='ab' and ms>=self.ms+220)
        if after and self.mode=='ab':
            ms-=self.ms+220
        if self.mode in ('mix', 'mix_before'):
            self.status.setText('对齐后合听' if self.mode == 'mix' else '对齐前合听')
        else:
            self.status.setText('B  修后人声' if after else 'A  修前人声')
        c=self.canvas
        c.cursor_frame=c.phrase.start+min(ms,self.ms)/10
        if c.scale>1 and not c.left<=c.x(c.cursor_frame)<c.width()-3:
            self.bar.setValue(int(c.cursor_frame-c.phrase.start))
        c.update()

    def media_status(self,status):
        if status==QMediaPlayer.MediaStatus.EndOfMedia:
            self.stop()

    def play_error(self,*args):
        self.status.setText('试听失败')
        self.help.setText('检查音频设备  ·  '+self.player.errorString()[:55])

    def done(self,code):
        self.stop()
        self.player.setSource(QUrl())
        super().done(code)
