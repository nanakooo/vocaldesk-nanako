"""不可变音符与句子。时间以 10 毫秒帧为单位，音高用连续 MIDI 音高表示。"""
from dataclasses import dataclass, replace
import math


@dataclass(frozen=True)
class Note:
    start: int
    end: int
    center: float
    phrase: int
    mode: str = 'raw'             # raw / auto / manual
    offset: float = 0.

    def height(self, amount):
        if self.mode == 'manual':
            return self.center + self.offset
        if self.mode == 'auto':
            return self.center + (round(self.center)-self.center)*amount/100
        return self.center

    @property
    def severity(self):
        error = abs(self.center-round(self.center))
        return 2 if error >= .35 else 1 if error >= .16 else 0


@dataclass(frozen=True)
class Phrase:
    start: int
    end: int
    first: int
    stop: int

    def ids(self):
        return range(self.first, self.stop)


@dataclass(frozen=True)
class Score:
    midi: object
    original: tuple
    phrases: tuple
    samples: int
    stable: int = 0


@dataclass(frozen=True)
class Edits:
    notes: tuple
    amount: int = 55
    vibrato: int = 75
    glide: int = 60

    def apply(self, score, ids, auto):
        notes = list(self.notes)
        ids = set(ids)
        for i in ids:
            n = notes[i]
            notes[i] = replace(n, mode='auto', offset=0.) if auto else score.original[i]
        if not auto:
            # 恢复边界时只收回相邻音符借用的区间，不覆盖邻居的音高。
            for i in ids:
                n = notes[i]
                if i and notes[i-1].end > n.start:
                    notes[i-1] = replace(notes[i-1], end=n.start)
                if i+1 < len(notes) and notes[i+1].start < n.end:
                    notes[i+1] = replace(notes[i+1], start=n.end)
        return replace(self, notes=tuple(notes))

    def transpose(self, ids, delta, snap):
        notes = list(self.notes)
        for i in ids:
            n = notes[i]
            value = n.height(self.amount) + delta
            if snap:
                value = round(value)
            # 限制大幅移调，保护人声。吸附时限制到可达的整数格。
            lo, hi = n.center-5, n.center+5
            if snap:
                lo, hi = math.ceil(lo), math.floor(hi)
            value = min(hi, max(lo, value))
            notes[i] = replace(n, mode='manual', offset=value-n.center)
        return replace(self, notes=tuple(notes))

    def trim(self, score, i, left, tick):
        """相邻块共用边时移动分界。始终保留原块中点，局部还原不产生交叉。"""
        notes = list(self.notes)
        n, orig = notes[i], score.original[i]
        q = score.phrases[n.phrase]
        anchor = (orig.start+orig.end)//2
        minimum = 6
        if left:
            lo = q.start
            if i > q.first:
                prev, ref = notes[i-1], score.original[i-1]
                lo = max(prev.start+minimum, (ref.start+ref.end)//2+3)
            hi = min(anchor-3, n.end-minimum)
            value = min(hi, max(lo, int(tick)))
            if i > q.first and (prev.end == n.start or value < prev.end):
                notes[i-1] = replace(prev, end=value)
            notes[i] = replace(n, start=value)
        else:
            hi = q.end
            if i+1 < q.stop:
                other, ref = notes[i+1], score.original[i+1]
                hi = min(other.end-minimum, (ref.start+ref.end)//2-3)
            lo = max(anchor+3, n.start+minimum)
            value = min(hi, max(lo, int(tick)))
            if i+1 < q.stop and (other.start == n.end or value > other.start):
                notes[i+1] = replace(other, start=value)
            notes[i] = replace(n, end=value)
        return replace(self, notes=tuple(notes))
