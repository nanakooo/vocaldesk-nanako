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
    shift: int = 0  # 时间偏移，以 10 ms 为单位
    timing_locked: bool = False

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
    beats: tuple = ()


@dataclass(frozen=True)
class Edits:
    notes: tuple
    amount: int = 55
    vibrato: int = 75
    glide: int = 60

    def timing(self, score, phrase):
        """原始起音作为时间锚点，音高编辑的边界仍以原始录音为准。"""
        ticks = [phrase.start]
        moved = [phrase.start]
        for i in phrase.ids():
            start = score.original[i].start
            if start > phrase.start:
                ticks.append(start)
                moved.append(start + self.notes[i].shift)
            elif start == 0:
                moved[0] = self.notes[i].shift
        return ticks + [phrase.end], moved + [phrase.end]

    def move_time(self, score, ids, delta):
        ids = set(ids)
        if not ids or not delta:
            return self
        phrase = score.phrases[score.original[min(ids)].phrase]
        # 每段至少保留一半的时间，避免相邻音符重叠或被挤成瞬间。
        lower, upper = -60, 60
        for i in ids:
            start = score.original[i].start
            now = start + self.notes[i].shift
            lower = max(lower, -30 - self.notes[i].shift)
            upper = min(upper, 30 - self.notes[i].shift)
            if i-1 not in ids:
                prev = score.original[i-1].start if i > phrase.first else phrase.start
                shift = self.notes[i-1].shift if i > phrase.first else 0
                lower = max(lower, prev + shift + (start-prev+1)//2 - now)
            if i+1 not in ids:
                nxt = score.original[i+1].start if i+1 < phrase.stop else phrase.end
                shift = self.notes[i+1].shift if i+1 < phrase.stop else 0
                upper = min(upper, nxt + shift - (nxt-start+1)//2 - now)
            if start == phrase.start and start != 0:
                upper = min(upper, 0)
        delta = min(upper, max(lower, delta))
        if not delta:
            return self
        notes = list(self.notes)
        for i in ids:
            notes[i] = replace(notes[i], shift=notes[i].shift + delta, timing_locked=True)
        return replace(self, notes=tuple(notes))

    def reset_timing(self):
        return replace(self, notes=tuple(replace(n, shift=0, timing_locked=False) for n in self.notes))

    def align(self, score, strength):
        from bisect import bisect_left
        notes = list(self.notes)
        for phrase in score.phrases:
            for i in phrase.ids():
                if notes[i].timing_locked:
                    continue
                start = score.original[i].start
                pos = bisect_left(score.beats, start)
                nearby = score.beats[max(0, pos-1):pos+1]
                beat = min(nearby, key=lambda b: abs(b-start), default=start)
                shift = round((beat-start)*strength/100) if abs(beat-start) <= 10 else 0
                # 优先保留手动位置，同时保证连续两次对齐不会叠加偏移。
                notes[i] = replace(notes[i], shift=0 if start == phrase.start else shift)
            # 从两端向内约束，给已锁定的起音和句子边缘留足空间。
            limit = 0
            for i in phrase.ids():
                start = score.original[i].start
                left = score.original[i-1].start if i > phrase.first else phrase.start
                limit -= (start-left)//2
                if not notes[i].timing_locked:
                    notes[i] = replace(notes[i], shift=max(limit, notes[i].shift))
                limit = notes[i].shift
            limit = 0
            for i in reversed(phrase.ids()):
                start = score.original[i].start
                right = score.original[i+1].start if i+1 < phrase.stop else phrase.end
                limit += (right-start)//2
                if not notes[i].timing_locked:
                    notes[i] = replace(notes[i], shift=min(limit, notes[i].shift))
                limit = notes[i].shift
        return replace(self, notes=tuple(notes))

    def apply(self, score, ids, auto):
        notes = list(self.notes)
        ids = set(ids)
        for i in ids:
            n = notes[i]
            notes[i] = (replace(n, mode='auto', offset=0.) if auto else
                        replace(score.original[i], shift=n.shift, timing_locked=n.timing_locked))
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
