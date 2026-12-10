"""숏츠 하이라이트 선정 (엣지 스튜디오 2.0 · Phase 5).

점수 = 훅 강도(첫 문장의 질문·숫자·반전) + 말 밀도(초당 글자) + 완결성(문장 끝에서 끝나고 뒤에 숨이 있음).
15~45초 창을 문장 경계로만 만들고, 서로 너무 겹치지 않게 N개 고른다. 짧은 영상이면 되는 만큼만 (가짜로 늘리지 않음).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .transcribe import Caption

MIN_LEN, MAX_LEN = 15.0, 45.0
_Q = re.compile(r"\?$|(요|죠|까|나|지|니)\?|어떻게|왜|뭐|무엇|어디|얼마|몇|진짜|정말")
_NUM = re.compile(r"\d|만원|천원|억|퍼센트|배\b|개\b|년\b|분\b")
_TWIST = re.compile(r"(근데|그런데|하지만|알고 보니|사실은|놀랍|반전|충격|심지어|무려|대박|헐)")
_END = re.compile(r"[.!?…]$|(요|다|죠|까|네|지|군|구나)$")


@dataclass
class Highlight:
    start: float
    end: float
    score: float
    hook: str = ""                 # 첫 문장 (숏츠 제목 후보)
    why: List[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def hook_score(text: str) -> float:
    t = text.strip()
    s = 0.0
    if _Q.search(t):
        s += 0.4
    if _NUM.search(t):
        s += 0.35
    if _TWIST.search(t):
        s += 0.35
    if 6 <= len(t) <= 30:
        s += 0.1
    return min(1.0, s)


def _complete(caps: Sequence[Caption], j: int, total: float) -> float:
    """j번째 문장에서 끝났을 때 완결성: 문장부호/종결어미로 끝 + 뒤에 숨(틈)이 있으면 높다."""
    c = caps[j]
    s = 0.5 if _END.search(c.text.strip()) else 0.2
    gap = (caps[j + 1].start - c.end) if j + 1 < len(caps) else (total - c.end)
    s += min(0.5, gap / 0.8 * 0.5)
    return s


def how_many_fit(captions: Sequence[Caption], count: int, min_len: float = MIN_LEN) -> int:
    """말이 있는 구간 길이로 '겹치지 않게 몇 개까지 되는지' — 짧은 영상에서 가짜로 늘리지 않는다."""
    caps = [c for c in captions if (c.text or "").strip()]
    if not caps:
        return count
    span = caps[-1].end - caps[0].start
    return max(1, min(count, int(span // min_len)))


def pick(captions: Sequence[Caption], total: float, count: int = 3, *, min_len: float = MIN_LEN, max_len: float = MAX_LEN,
         max_overlap: float = 0.5) -> List[Highlight]:
    """문장 경계 창을 점수화해 N개 고른다. 영상이 짧으면 min_len 을 영상 길이의 60% 까지 내려서라도 1개는 만든다."""
    caps = [c for c in captions if (c.text or "").strip()]
    if not caps or count <= 0:
        return []
    min_len = min(min_len, max(5.0, total * 0.6))
    cands: List[Highlight] = []
    n = len(caps)
    for i in range(n):
        start = max(0.0, caps[i].start - 0.25)
        hk = hook_score(caps[i].text)
        chars = 0
        for j in range(i, n):
            chars += len(caps[j].text.replace(" ", ""))
            # 문장 끝 + 숨 한 번(0.35초). 다음 문장까지 틈이 길면 최대 4초까지 꼬리(걷는 장면 등)를 붙인다
            nxt = caps[j + 1].start if j + 1 < n else total
            end = min(total, caps[j].end + min(max(0.35, (nxt - caps[j].end) * 0.5), 4.0))
            dur = end - start
            if dur < min_len:
                continue
            if dur > max_len:
                break
            density = min(1.0, (chars / dur) / 6.0)       # 초당 6자면 꽉 찬 말
            comp = _complete(caps, j, total)
            # 길이 선호: 20~35초가 가장 좋다
            length_pref = 1.0 - min(1.0, abs(dur - 27.0) / 27.0) * 0.4
            score = (0.45 * hk + 0.3 * density + 0.25 * comp) * length_pref
            why = []
            if hk >= 0.35:
                why.append("훅")
            if density >= 0.6:
                why.append("말 밀도")
            if comp >= 0.7:
                why.append("완결")
            cands.append(Highlight(round(start, 2), round(end, 2), round(score, 3), caps[i].text.strip(), why))
    chosen: List[Highlight] = []
    for h in sorted(cands, key=lambda h: -h.score):
        ok = True
        for c in chosen:
            ov = max(0.0, min(h.end, c.end) - max(h.start, c.start))
            if ov / min(h.duration, c.duration) > max_overlap or abs(h.start - c.start) < 3.0:
                ok = False
                break
        if ok:
            chosen.append(h)
        if len(chosen) >= count:
            break
    return sorted(chosen, key=lambda h: h.start)
