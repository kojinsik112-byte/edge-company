"""자동 강조 — 자막 글을 읽고 '중요한 말'을 골라 띠링 소리·글자 강조·화면 확대를 한 번에 넣는다 (엣지 스튜디오 2.5).

1) 문장마다 중요도 점수: 돈·혜택 > 핵심·경고·반전 > 숫자 > 행동 유도 > 자주 나오는 핵심어 > 질문
2) 점수가 높은 문장부터, 정해진 간격(세기별)보다 붙지 않게 고른다 — 다 강조하면 아무것도 강조되지 않는다
3) 고른 문장: 그 단어를 '크게'(경고는 빨강), 짧은 문장이면 문장째 확대, 단어가 나오는 순간 소리 + 확대

결과는 전부 평범한 꾸미기 항목(fx item)·자막 값이라 편집실에서 하나씩 고치거나 지울 수 있다. 항목 id 는 'hl_' 로 시작한다.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .transcribe import Caption

PREFIX = "hl_"
SIZE = 118.0                       # 자동으로 키운 문장의 크기(%) — 사람이 고른 값과 구분되는 표시이기도 하다
SHORT_CHARS = 13                   # 이보다 짧은 문장은 문장째 키운다
# 세기 → (최소 간격 초, 최소 점수, 확대 %)
ZOOM_GAP, ZOOM_FLOOR = 12.0, 4.4     # 화면 확대를 켰을 때도 이 간격보다 자주 움직이지 않는다 — 자주 당겼다 놓으면 어지럽다
LEVELS: Dict[int, Tuple[float, float, float]] = {1: (12.0, 4.4, 108), 2: (6.0, 3.4, 110), 3: (3.0, 2.0, 114)}


@dataclass(frozen=True)
class Rule:
    key: str
    why: str
    score: float
    pat: "re.Pattern[str]"
    emph: str
    sfx: Tuple[str, ...]           # 앞에서부터, 바로 앞과 같은 소리는 피한다
    zoom: str = "punch"


_UNIT = r"(?:만원|천원|억원|억|원|퍼센트|프로|%|평|세대|배|개월|년|명|가지|곳|위|시간|dB|와트|W)"
RULES: Tuple[Rule, ...] = (
    Rule("money", "가격·혜택", 6.0, re.compile(r"(무료|공짜|할인|특가|반값|최저가|사은품|증정|경품|지원금|환급|혜택|이벤트|프로모션|\d[\d,.]*\s?(?:만원|천원|억원|억|원|%|퍼센트|프로)(?!그램|젝트|모션|필))"), "big", ("tiring", "cash", "coin")),
    Rule("warn", "주의·경고", 5.5, re.compile(r"(절대|주의|위험|금지|조심|손해|후회|사기|불량|하자(?!고|면|는)|망하|큰일|잘못)"), "red", ("impact", "boom", "wrong")),
    Rule("twist", "놀람·반전", 5.5, re.compile(r"(반전|충격|대박|무려|심지어|깜짝|세상에|말도 안|알고 보니|놀라|미쳤|역대급|헐\b)"), "big", ("surprise", "impact"), "surprise"),
    Rule("key", "핵심", 5.0, re.compile(r"(핵심|중요|꼭\b|반드시|결론|비결|비밀|꿀팁|포인트|정답|명심|기억하)"), "big", ("chime", "tiring", "magic")),
    Rule("number", "숫자", 4.5, re.compile(r"\d[\d,.]*\s?" + _UNIT), "big", ("tiring", "ding", "chime")),
    Rule("cta", "행동 유도", 4.0, re.compile(r"(신청|문의|전화|예약|상담|방문|구독|좋아요|댓글|링크|오세요|놀러|만나)"), "big", ("notify", "tiring")),
    Rule("good", "자랑·추천", 4.0, re.compile(r"(추천|인기|신상|신제품|새로운|최신|드디어|공개|완성|성공|해결|최초|선물|특별|엄청|강력)"), "big", ("sparkle", "chime", "tada")),
    Rule("scale", "규모 강조", 3.6, re.compile(r"(대규모|초대형|어마어마|(?<![가-힣])전부|한꺼번에|한 번에|모든\s\S+)"), "big", ("chime", "ding")),
    Rule("ask", "질문", 2.2, re.compile(r"(\?|궁금|아시나요|아세요|어떨까|왜\b|얼마)"), "color", ("question", "pop"), ""),
)
_COMMON_NUM = re.compile(r"^(한|두|세|\d{1,2})\s?(번|시|분|초|일|월|개|명)")   # '두 번', '3시' 는 숫자라도 흔한 말


def _hits(text: str, toks: Sequence[str]) -> List[Tuple[Rule, List[int]]]:
    """(규칙, 걸린 단어 번호들). 규칙은 붙여 쓴 글이 아니라 띄어쓰기를 살린 문장 전체에서 찾는다."""
    line = " ".join(toks)
    spans, k = [], 0
    for t in toks:
        spans.append((k, k + len(t)))
        k += len(t) + 1
    out = []
    for r in RULES:
        for m in r.pat.finditer(line):
            idx = [i for i, (a, b) in enumerate(spans) if a < m.end() and b > m.start()]
            if m.end() > m.start() and idx:
                out.append((r, idx[:3]))
    return out


def plan_highlights(captions: Sequence[Caption], *, level: int = 2, vocab: Sequence[str] = (),
                    busy: Sequence[Tuple[float, float]] = (), move: bool = False) -> List[Dict[str, Any]]:
    """자동 강조 계획. move=True 일 때만 화면도 (드물게, 천천히) 확대한다. busy = 사람이 직접 줌을 놓은 구간(그 자리엔 확대를 겹치지 않는다)."""
    from .metadata import extract_keywords
    from .styles import tokens_of, words_for

    gap, floor, zoom = LEVELS.get(int(level), LEVELS[2])
    kws = [k for k in extract_keywords(list(captions), 10) if len(set(k)) > 1 and not k.endswith(("요", "다", "죠"))]        # '응응' 같은 맞장구 제외
    freq = Counter(k for c in captions for k in kws if k in c.text)
    main = [k for k in kws if freq[k] >= 2 and len(k) >= 2] + [v for v in vocab if len(v) >= 2 and any(v in c.text for c in captions)]
    seen: Counter = Counter()
    cands: List[Tuple[float, int, Rule, List[int]]] = []
    for i, c in enumerate(captions):
        toks = tokens_of(c.text)
        if not toks:
            continue
        hits = _hits(c.text, toks)
        for k in main:
            n = next((n for n, t in enumerate(toks) if k in t), None)
            if n is not None:
                hits.append((Rule("word", "핵심어", 3.0 + 0.2 * min(3, freq[k] - 1), re.compile(re.escape(k)), "big", ("ding", "tiring", "pop"), "push"), [n]))
        count = Counter(n for _, idx in hits for n in set(idx))
        for r, idx in hits:
            word = re.sub(r"[^\w]", "", "".join(toks[n] for n in idx))[:4]
            s = r.score + 0.6 * (max(count[n] for n in idx) > 1) - 1.4 * seen[word]
            if r.key == "number" and _COMMON_NUM.match(" ".join(toks[n] for n in idx)):
                s -= 2.5
            if i == 0 and r.key in ("word", "ask"):
                s -= 0.8        # 첫인사는 조용히
            seen[word] += 1
            cands.append((s, i, r, idx))

    def when(i: int, idx: List[int]) -> float:
        ws = words_for(captions[i])
        return float(ws[idx[0]].start) if idx[0] < len(ws) else float(captions[i].start)

    picked: List[Tuple[float, float, int, Rule, List[int]]] = []
    for s, i, r, idx in sorted(cands, key=lambda x: (-x[0], x[1])):
        t = when(i, idx)
        if s >= floor and all(abs(t - p[0]) >= gap for p in picked):
            picked.append((t, s, i, r, idx))
    picked.sort()

    out: List[Dict[str, Any]] = []
    last, moved = "", -1e9
    for n, (t, s, i, r, idx) in enumerate(picked):
        c = captions[i]
        toks = tokens_of(c.text)
        name = next((x for x in r.sfx if x != last), r.sfx[0])
        if c.sfx:                      # 사람이 고른 소리가 있으면 그대로 둔다
            name = ""
        last = name or last
        ztype = "push" if move and r.zoom and s >= ZOOM_FLOOR and t - moved >= ZOOM_GAP else ""
        if any(a < t + 1.2 and b > t for a, b in busy):
            ztype = ""
        end = max(t + 1.6, min(float(c.end), t + 3.0))
        base = {"id": f"{PREFIX}{int(t * 1000)}", "at": max(0.0, t - 0.04), "x": 50.0, "y": 60.0, "sfx_db": 4.0}
        item = None
        if ztype:
            moved = t
            item = {**base, "kind": "zoom", "type": ztype, "dur": round(end - t, 2), "strength": zoom, "sfx": name or None}
        elif name:
            item = {**base, "kind": "sfx", "name": name, "dur": 0.5}
        short = len(re.sub(r"\s", "", c.text)) <= SHORT_CHARS
        out.append({
            "i": i, "at": round(t, 3), "why": r.why, "word": " ".join(toks[x] for x in idx), "score": round(s, 2),
            "emph": {str(x): r.emph for x in idx}, "size": SIZE if short and not c.size and r.key != "ask" else None, "item": item,
        })
    return out
