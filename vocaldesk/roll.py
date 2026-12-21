"""按乐句绘制固定大小的音高画布，视图坐标与音频帧互相独立。"""
from PyQt6.QtCore import Qt,QPointF,QRectF,pyqtSignal
from PyQt6.QtGui import QColor,QPainter,QPen,QPainterPath
from PyQt6.QtWidgets import QWidget
from bisect import bisect_left
import numpy as np

C = QColor
ALIGN = Qt.AlignmentFlag.AlignCenter
DASH = Qt.PenStyle.DashLine
COLORS = ('#57d9ae','#ffce69','#ff8867')
NAMES = ('C','C♯','D','D♯','E','F','F♯','G','G♯','A','A♯','B')


def name(value):
    n = round(value)
    return NAMES[n%12]+str(n//12-1)


class Roll(QWidget):
    changed = pyqtSignal()
    began = pyqtSignal()
    edited = pyqtSignal(object)
    zoom = pyqtSignal(int)
    left = 61
    top = 39

    def __init__(self, score):
        super().__init__()
        self.score = score
        self.setMinimumSize(620,245)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("音高编辑画布")
        self.index = 0
        self.state = None
        self.selected = set()
        self.current = None
        self.drag = None
        self.cursor_frame = None
        self.magnet = True
        self.scale = 1.
        self.pan = 0
        self.rubber = None
        self.high = 72
        self.low = 58

    @property
    def phrase(self):
        return self.score.phrases[self.index]

    def focus_phrase(self,index,initial=None):
        self.index = index
        self.drag = self.rubber = None
        self.selected = set()
        self.current = None
        self.pan = 0
        q = self.phrase
        pitches = [self.state.notes[i].height(self.state.amount) for i in q.ids()]
        self.high = round(max(pitches))+3
        self.low = round(min(pitches))-3
        if self.high-self.low < 13:
            self.high += (14-self.high+self.low)//2
            self.low = self.high-13
        self.select(initial if initial is not None else q.first)

    def select(self,i):
        self.selected = {i} if i is not None else set()
        self.current = i
        self.changed.emit()
        self.update()

    @property
    def unit(self):
        return (self.height()-self.top-12)/(self.high-self.low+1)
    @property
    def step(self):
        q = self.phrase
        return (self.width()-self.left-12)*self.scale/(q.end-q.start)
    def x(self,tick):
        return self.left+(tick-self.phrase.start-self.pan)*self.step
    def y(self,key):
        return self.top+(self.high-key+.5)*self.unit
    def rect_for(self,i,state=None):
        st = state or self.state
        n = st.notes[i]
        height = max(7,min(29,self.unit*.83))
        start, end = np.interp([n.start, n.end], *st.timing(self.score, self.phrase))
        return QRectF(self.x(start)+.55,self.y(n.height(st.amount))-height*.5,
                      max(3,(end-start)*self.step-1.1),height)
    def hit(self,point):
        if point.x()<self.left or point.y()<self.top:
            return None,None
        for i in self.phrase.ids():
            r = self.rect_for(i)
            if r.adjusted(-.5,-1,.5,1).contains(point):
                grip = min(7.,r.width()*.22)
                if point.x()-r.left()<grip:
                    return i,'left'
                if r.right()-point.x()<grip:
                    return i,'right'
                return i,'move'
        return None,None

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C('#102331'))
        p.drawRoundedRect(QRectF(self.rect()),10,10)
        if not self.score.phrases:
            p.setPen(C('#f7fbff'))
            p.drawText(self.rect(),ALIGN,'未找到稳定的单声部人声，可以直接导出音色处理结果')
            p.end()
            return
        q=self.phrase
        f=p.font()
        f.setPixelSize(max(9,min(13,int(self.unit*.8))))
        p.setFont(f)
        for m in range(self.low,self.high+1):
            yy = self.y(m)
            if m%12 in (1,3,6,8,10):
                p.fillRect(QRectF(0,yy-self.unit/2,self.width(),self.unit),C('#162c3a'))
            p.setPen(QPen(C('#315262' if m%12==0 else '#233e4e'),.8))
            p.drawLine(QPointF(self.left,yy),QPointF(self.width(),yy))
            if self.unit>=12 or m%(2 if self.unit>=6 else 3)==0:
                p.setPen(C('#a7d9da' if m%12==0 else '#9aafbe'))
                p.drawText(QRectF(0,yy-9,self.left-4,18),ALIGN,name(m))
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(C('#a7bdcc'))
        p.drawText(QRectF(0,0,self.left,31),ALIGN,'音高')
        p.save()
        p.setClipRect(QRectF(self.left,0,self.width()-self.left,self.height()))
        interval=100 if self.step<1.7 else 50 if self.step<4 else 20
        for t in range(q.start//interval*interval,q.end+1,interval):
            xx=self.x(t)
            p.setPen(QPen(C('#284757'),1))
            p.drawLine(QPointF(xx,29),QPointF(xx,self.height()))
            p.setPen(C('#b7ced6'))
            p.drawText(QRectF(xx-32,4,64,23),ALIGN,f'{t//6000:02}:{t/100%60:04.1f}')
        beats = self.score.beats
        for tick in beats[bisect_left(beats, q.start):bisect_left(beats, q.end)]:
            p.setPen(QPen(C('#56c7df'), 1.2, DASH))
            p.drawLine(QPointF(self.x(tick), 29), QPointF(self.x(tick), self.height()))
        for i in q.ids():
            n=self.state.notes[i]
            r=self.rect_for(i)
            color=C(COLORS[n.severity])
            if n.severity==2:
                p.fillRect(QRectF(r.left(),30,r.width(),4),color)
            if i in self.selected:
                p.setPen(QPen(C('#ffffff'),1.8))
                color.setAlpha(240)
            else:
                p.setPen(QPen(color,1))
                color.setAlpha(142 if n.mode=='raw' else 187)
            p.setBrush(color)
            p.drawRoundedRect(r,3.5,3.5)
            if r.width()>19 and r.height()>10:
                p.setPen(QPen(C('#143740'),1.3))
                for x in (r.left()+4,r.right()-4):
                    p.drawLine(QPointF(x,r.top()+3),QPointF(x,r.bottom()-3))
            if r.width()>85 and r.height()>23:
                p.setPen(C('#0d2b34'))
                p.drawText(r.adjusted(8,0,0,0),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,name(n.height(self.state.amount)))
        if self.current is not None:
            i=self.current
            n=self.state.notes[i]
            key=round(n.height(self.state.amount))
            yy=self.y(key)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(C('#fff8c7'),1.5,DASH))
            p.drawLine(QPointF(self.left,yy),QPointF(self.width(),yy))
            r=self.rect_for(i)
            r.moveCenter(QPointF(r.center().x(),yy))
            p.drawRoundedRect(r.adjusted(-1,-2,1,2),4,4)
        p.setClipRect(QRectF(self.left,self.top,self.width()-self.left,self.height()-self.top))
        path=QPainterPath()
        prev=0.
        ticks = np.interp(np.arange(q.start, q.end), *self.state.timing(self.score, q))
        for t, moved in enumerate(ticks, q.start):
            m=self.score.midi[t]
            if m>0:
                if prev and abs(prev-m)<3:
                    path.lineTo(self.x(moved),self.y(m))
                else:
                    path.moveTo(self.x(moved),self.y(m))
            prev=m
        p.setPen(QPen(C('#e6faff'),1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self.rubber is not None:
            p.setPen(QPen(C('#b4ebff'),1,DASH))
            p.setBrush(C(94,190,246,46))
            p.drawRect(self.rubber)
        if self.cursor_frame is not None:
            xx=self.x(self.cursor_frame)
            p.setPen(QPen(C('#ffffff'),2))
            p.drawLine(QPointF(xx,self.top),QPointF(xx,self.height()))
        p.restore()
        p.end()

    def wheelEvent(self,event):
        if self.score.phrases:
            self.zoom.emit(1 if event.angleDelta().y()>0 else -1)
        event.accept()

    def mousePressEvent(self,event):
        if not self.score.phrases or event.button()!=Qt.MouseButton.LeftButton:
            return
        pt=event.position()
        if pt.x()<self.left or pt.y()<self.top:
            return
        self.began.emit()
        i,kind=self.hit(pt)
        ctrl=bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier))
        if i is None:
            if not ctrl:
                self.selected=set()
            self.current=next(iter(self.selected),None)
        elif ctrl and i in self.selected:
            self.selected.remove(i)
            self.current=next(iter(self.selected),None)
            self.changed.emit()
            self.update()
            return
        else:
            if ctrl:
                self.selected.add(i)
            elif i not in self.selected:
                self.selected={i}
            self.current=i
        self.drag=(pt,i,kind,self.state,self.selected.copy())
        self.changed.emit()
        self.update()

    def mouseMoveEvent(self,event):
        if not self.score.phrases:
            return
        pt=event.position()
        if not self.drag:
            i,kind=self.hit(pt)
            self.setCursor(Qt.CursorShape.SizeAllCursor if kind=='move' else
                           Qt.CursorShape.SizeHorCursor if kind else Qt.CursorShape.CrossCursor)
            return
        origin,i,kind,old,initial=self.drag
        if i is None:
            self.rubber=QRectF(origin,pt).normalized()
            self.selected=initial | {j for j in self.phrase.ids() if self.rubber.intersects(self.rect_for(j))}
            self.current=min(self.selected,default=None)
        elif kind=='move':
            dy=origin.y()-pt.y()
            dx=pt.x()-origin.x()
            if abs(dx) > abs(dy) and abs(dx) >= 3:
                self.state = old.move_time(self.score, initial, round(dx/self.step))
            else:
                self.state=old.transpose(initial,dy/self.unit,self.magnet) if abs(dy)>=2 else old
        else:
            n=old.notes[i]
            ticks, moved = old.timing(self.score, self.phrase)
            edge = np.interp(n.start if kind == 'left' else n.end, ticks, moved)
            tick = round(np.interp(edge + (pt.x()-origin.x())/self.step, moved, ticks))
            self.state=old.trim(self.score,i,kind=='left',tick)
        self.changed.emit()
        self.update()

    def mouseReleaseEvent(self,event):
        if not self.drag:
            return
        self.mouseMoveEvent(event)
        old=self.drag[3]
        self.drag=self.rubber=None
        if old!=self.state:
            self.edited.emit(self.state)
        self.update()
