"""숫자 인포카드 · 챕터 소제목 카드 (엣지 스튜디오 2.2 · 판매 기능 2단계).

말 속의 숫자("소음 24dB", "7만 원", "30%")가 나오는 순간 화면 구석에 작은 카드를, 주제가 바뀌는 지점에 챕터 소제목 카드를 띄운다.
그림은 전부 ASS 드로잉 → 자막과 **같은 libass** 로 한 번에 굽는다 (ffmpeg drawtext 안 씀). 편집실 미리보기도 같은 ASS.

  plan_numbers(captions)                  숫자 카드 후보 (단어 타이밍 기준)
  plan_chapters(captions, total, titles)  챕터 카드 (metadata.build_chapters 경계 + 제목)
  plan_cards(captions, total, cfg)        둘을 합치고 skip·간격 규칙 적용 → 완성본·미리보기 공통
  cards_ass_parts(cards, W, H, …)         (Style 줄들, Dialogue 줄들) → 자막 ASS 에 merge_ass 로 끼움
  ai_chapter_titles(...)                  API 키가 있으면 Claude 가 챕터 제목(≤12자) — 분석 단계에서 1회
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .metadata import _strip_particle, build_chapters, extract_keywords
from .styles import ass_color, words_for
from .transcribe import Caption
from .utils import logger

_UNIT = (r"(?:만\s?원|천\s?원|억\s?원|원|억|만|%|퍼센트|cm|mm|km/h|km|㎡|m|평|세대|dB|데시벨|kg|kWh|W|와트|K|켈빈|시간|분|초|개|명|배"
         r"|도|℃|인치|층|단계|lm|루멘|포인트|점|Hz|mAh|V|GB|TB|rpm|위|가구|평형|톤|리터|L|ml|mg)")
_NUM = re.compile(rf"(?<![\w.])(\d{{1,3}}(?:,\d{{3}})+|\d+(?:\.\d+)?)\s*({_UNIT})?(?![A-Za-z0-9가-힣])")
_UNIT_ONLY = re.compile(rf"^{_UNIT}[은는이가을를의도로에와과까지부터만]*$")
_HANGUL = re.compile(r"^[가-힣]{2,8}$")
_STOP = {"그리고", "그래서", "그러니까", "그런데", "근데", "그냥", "지금", "여기", "거기", "저기", "이거", "저거", "그거", "이게", "그게", "이제",
         "진짜", "정말", "약간", "조금", "다시", "바로", "아까", "오늘", "내일", "어제", "대략", "거의", "정도", "보통", "이렇게", "그렇게",
         "저렇게", "여러분", "여러분들", "우리", "저희", "제가", "그리", "가장", "요즘", "오늘은", "사실", "일단", "먼저", "다음", "번째",
         "하나", "둘", "경우", "때문", "부분", "자체", "얘기", "이야기", "말씀", "생각", "느낌", "것", "거", "수", "때", "중", "및"}
_VERB_END = ("요", "다", "서", "고", "면", "니까", "세요", "습니다", "는데", "죠", "지만", "거든", "네", "래", "자", "게", "며", "든지", "라고", "하면")
_PARTICLES = ("께서는", "에서는", "으로는", "까지는", "부터는", "에서도", "에게", "께서", "에서", "으로", "까지", "부터", "처럼", "보다", "마다",
              "에는", "는", "은", "이", "가", "을", "를", "의", "에", "도", "로", "와", "과", "만", "랑")


def _noun(tok: str) -> str:
    """토큰을 명사 후보로: 조사 떼고 2~6자 한글, 불용어·용언 어미 제외. 아니면 ''."""
    t = tok.strip(".,!?\"'()[]~…·")
    for p in _PARTICLES:
        if t.endswith(p) and len(t) > len(p) + 1:
            t = t[: -len(p)]
            break
    if not _HANGUL.match(t) or len(t) > 6 or t in _STOP or _NUM.search(t):
        return ""
    if len(t) >= 3 and t.endswith(_VERB_END) and not t.endswith(("조명", "제품", "세대", "박람회")):
        return ""
    return t


@dataclass
class Card:
    id: str
    kind: str          # number / chapter
    at: float
    dur: float
    title: str         # 큰 글자 (숫자+단위 / 챕터 제목)
    sub: str = ""      # 작은 글자 (라벨 / '챕터 02')
    text: str = ""     # 근거 문장
    unit: str = ""     # 숫자 카드의 단위 (색을 다르게)

    @property
    def end(self) -> float:
        return self.at + self.dur

    def public(self) -> Dict:
        return {"id": self.id, "kind": self.kind, "at": round(self.at, 2), "dur": round(self.dur, 2),
                "title": self.title, "sub": self.sub, "text": self.text, "unit": self.unit}


# ───────────────────────────── 숫자 카드 ─────────────────────────────


def _label_before(tokens: List[str], k: int) -> str:
    """숫자 앞의 명사 하나. '소음은 24dB' → '소음', '대략 10만원' → ''."""
    for j in range(k - 1, max(-1, k - 3), -1):
        w = _noun(tokens[j])
        if w:
            return w
    return ""


def plan_numbers(captions: Sequence[Caption], *, min_gap: float = 5.0, dur: float = 2.8) -> List[Card]:
    out: List[Card] = []
    seen: List[Tuple[float, str]] = []
    for cap in captions:
        words = words_for(cap)
        toks = [w.text for w in words]
        k = 0
        while k < len(words):
            w = words[k]
            m = _NUM.search(w.text)
            if not m:
                k += 1
                continue
            num, unit = m.group(1), (m.group(2) or "")
            nxt = k + 1
            if not unit and nxt < len(words) and _UNIT_ONLY.match(words[nxt].text):
                unit = re.match(_UNIT, words[nxt].text).group(0)  # type: ignore[union-attr]
                nxt += 1
            # 단위 없는 작은 수("3", "12")는 카드로 만들 가치가 낮다 — 1,000 이상·소수·콤마가 있을 때만
            if not unit and not ("," in num or "." in num or len(num) >= 4):
                k += 1
                continue
            unit = unit.replace(" ", "")
            title = f"{num}{unit}"
            at = max(0.0, w.start - 0.1)
            if any(abs(at - t) < min_gap or (tt == title and abs(at - t) < 25) for t, tt in seen):
                k = nxt
                continue
            label = _label_before(toks, k)
            d = max(1.8, min(dur, cap.end + 1.0 - at))
            out.append(Card(id=f"n{int(round(at * 10)):05d}", kind="number", at=at, dur=d, title=title, sub=label,
                            text=cap.text.replace("\n", " "), unit=unit))
            seen.append((at, title))
            k = nxt
    return out


# ───────────────────────────── 챕터 카드 ─────────────────────────────


def _heuristic_title(window: Sequence[Caption], fallback: str, max_len: int = 14) -> str:
    """AI 없이 짓는 제목: 챕터 첫 두 문장의 명사 2~3개 ('전동커튼 셀프 시공')."""
    nouns: List[str] = []
    for c in list(window)[:2]:
        for tok in c.text.replace("\n", " ").split():
            n = _noun(tok)
            if n and n not in nouns:
                nouns.append(n)
    title = ""
    for n in nouns:
        if len(title) + len(n) + (1 if title else 0) > max_len:
            break
        title = f"{title} {n}".strip()
        if len(title.split()) >= 3:
            break
    if len(title) >= 2:
        return title
    t = fallback.strip().rstrip(".,!?").replace("\n", " ")
    return t if len(t) <= max_len else t[:max_len] + "…"


def chapter_windows(captions: Sequence[Caption], total: float, *, min_gap: float = 40.0) -> List[Tuple[str, float, List[Caption]]]:
    """(챕터 id, 시작, 그 챕터의 자막들). 60초 미만이거나 챕터가 1개면 빈 목록."""
    if total < 60 or len(captions) < 4:
        return []
    chs = build_chapters(list(captions), min_gap)
    if len(chs) < 2:
        return []
    out = []
    for i, (ts, _title) in enumerate(chs):
        nxt = chs[i + 1][0] if i + 1 < len(chs) else 1e9
        win = [c for c in captions if ts <= c.start < nxt] or [c for c in captions if c.start >= ts][:3]
        out.append((f"c{i + 1}", ts, win))
    return out


def plan_chapters(captions: Sequence[Caption], total: float, titles: Optional[Dict[str, str]] = None, *,
                  min_gap: float = 40.0, dur: float = 3.2) -> List[Card]:
    titles = titles or {}
    out: List[Card] = []
    wins = chapter_windows(captions, total, min_gap=min_gap)
    for i, (cid, ts, win) in enumerate(wins):
        title = (titles.get(cid) or "").strip() or _heuristic_title(win, win[0].text if win else "")
        at = ts + (0.6 if i == 0 else 0.25)
        out.append(Card(id=cid, kind="chapter", at=at, dur=dur, title=title, sub=f"챕터 {i + 1:02d}",
                        text=win[0].text.replace("\n", " ") if win else ""))
    return out


def plan_cards(captions: Sequence[Caption], total: float, cfg) -> List[Card]:
    """완성본과 미리보기가 같은 함수를 쓴다. cfg = InfoCardsConfig."""
    cards: List[Card] = []
    if getattr(cfg, "chapters", True):
        cards += plan_chapters(captions, total, getattr(cfg, "titles", None), min_gap=getattr(cfg, "chapter_gap", 40.0))
    if getattr(cfg, "numbers", True):
        nums = plan_numbers(captions, min_gap=getattr(cfg, "min_gap", 5.0))
        # 챕터 카드와 겹치는 숫자 카드는 뺀다
        nums = [n for n in nums if not any(c.kind == "chapter" and c.at - 1.0 < n.at < c.end + 0.8 for c in cards)]
        cards += nums
    skip = set(getattr(cfg, "skip", []) or [])
    cards = [c for c in cards if c.id not in skip]
    cards.sort(key=lambda c: c.at)
    return cards


# ───────────────────────────── AI 챕터 제목 ─────────────────────────────


def ai_chapter_titles(captions: Sequence[Caption], total: float, cfg, *, min_gap: float = 40.0) -> Dict[str, str]:
    """Claude 에게 챕터마다 12자 이내 소제목을 받는다. 실패하면 빈 dict (휴리스틱 제목 사용)."""
    wins = chapter_windows(captions, total, min_gap=min_gap)
    if not wins:
        return {}
    from .smart_edit import SmartEditUnavailable, _resolve_api_key

    key = _resolve_api_key(cfg)
    if not key:
        return {}
    try:
        import anthropic  # type: ignore
        from pydantic import BaseModel  # type: ignore
    except Exception:  # noqa: BLE001
        return {}

    class Item(BaseModel):
        id: str
        title: str

    class Out(BaseModel):
        chapters: List[Item]

    body = []
    for cid, ts, win in wins:
        txt = " ".join(c.text.replace("\n", " ") for c in win)[:600]
        body.append(f"[{cid}] ({int(ts // 60)}:{int(ts % 60):02d}) {txt}")
    try:
        client = anthropic.Anthropic(api_key=key)
        r = client.messages.parse(
            model=cfg.model, max_tokens=1500,
            system=("당신은 한국어 유튜브 영상 편집자입니다. 각 챕터의 말 내용을 읽고 화면에 띄울 챕터 소제목을 짓습니다. "
                    "규칙: 12자 이내, 명사형(…하는 법/…이유/…비교 등), 과장 표현(최고·유일·100%·완벽) 금지, 숫자가 핵심이면 숫자 포함, 따옴표·마침표 없이."),
            messages=[{"role": "user", "content": "챕터별 소제목을 지어주세요. id 는 그대로 돌려주세요.\n\n" + "\n".join(body)}],
            output_format=Out,
        )
        out = r.parsed_output
        if not out:
            return {}
        titles = {it.id: it.title.strip().strip("\"'.。") for it in out.chapters if it.title.strip()}
        titles = {k: (v if len(v) <= 14 else v[:14]) for k, v in titles.items() if k in {w[0] for w in wins}}
        logger.info("AI 챕터 제목 %d개: %s", len(titles), " / ".join(titles.values()))
        return titles
    except (SmartEditUnavailable, Exception) as exc:  # noqa: BLE001
        logger.info("AI 챕터 제목 건너뜀(규칙 제목 사용): %s", exc)
        return {}


# ───────────────────────────── ASS 그리기 ─────────────────────────────


def _t(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600); m = int(sec % 3600 // 60); s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _c(hex_color: str) -> str:
    """'#RRGGBB' → '&HBBGGRR&' (인라인 색)."""
    h = hex_color.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _tw(text: str, fs: float) -> float:
    """글자 폭 추정 (Pretendard 기준): 한글 0.96 · 숫자 0.58 · 영문 0.6 · 기호 0.4."""
    w = 0.0
    for ch in text:
        if "가" <= ch <= "힣":
            w += 0.96
        elif ch.isdigit():
            w += 0.58
        elif ch in " .,·":
            w += 0.32
        elif ch.isalpha():
            w += 0.62
        else:
            w += 0.5
    return w * fs


def _rbox(w: int, h: int, r: int) -> str:
    """둥근 모서리 사각형 ASS 드로잉 (베지어, 정수 좌표)."""
    r = max(1, min(r, w // 2, h // 2))
    k = int(round(0.5523 * r))
    return (f"m {r} 0 l {w - r} 0 b {w - r + k} 0 {w} {r - k} {w} {r} l {w} {h - r} b {w} {h - r + k} {w - r + k} {h} {w - r} {h} "
            f"l {r} {h} b {r - k} {h} 0 {h - r + k} 0 {h - r} l 0 {r} b 0 {r - k} {r - k} 0 {r} 0")


def _mv(x: int, y: int, slide: int) -> str:
    return f"\\move({x - slide},{y},{x},{y},0,220)\\fad(170,240)"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def cards_ass_parts(cards: Sequence[Card], width: int, height: int, *, accent: str = "#F28C28", sub_pos: str = "bottom",
                    font: str = "Pretendard", navy: str = "#13254A") -> Tuple[List[str], List[str]]:
    """(Style 줄, Dialogue 줄). 가로 영상은 왼쪽 위(워터마크는 오른쪽 위), 자막이 위에 있으면 왼쪽 아래."""
    if not cards:
        return [], []
    vertical = height > width
    base = width if vertical else height
    fs_big = int(round(base * (0.072 if vertical else 0.056)))
    fs_sub = int(round(base * (0.031 if vertical else 0.025)))
    pad = int(round(base * 0.022))
    bar = max(4, int(round(base * 0.008)))
    radius = int(round(base * 0.016))
    mx = int(round(width * 0.045))
    top = sub_pos != "top"
    my = int(round(height * (0.10 if vertical else 0.07))) if top else None
    styles = [f"Style: Card,{font},{fs_big},{ass_color('#FFFFFF')},{ass_color('#FFFFFF')},{ass_color('#000000', 0xFF)},"
              f"{ass_color('#000000', 0xFF)},1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1"]
    events: List[str] = []
    gray, white = "#6B7280", "#FFFFFF"
    for cd in cards:
        chapter = cd.kind == "chapter"
        title = _esc(cd.title)
        sub = _esc(cd.sub)
        if chapter:
            big_fs, sub_fs = int(fs_big * 0.86), fs_sub
        else:
            big_fs, sub_fs = fs_big, fs_sub
        # 숫자 카드: 숫자(네이비) + 단위(포인트색) / 챕터: '챕터 02'(포인트색) + 제목(네이비)
        if chapter:
            tw = max(_tw(title, big_fs), _tw(sub, sub_fs))
        else:
            tw = max(_tw(title, big_fs) + big_fs * 0.1, _tw(sub, sub_fs))
        bw = int(tw + pad * 2 + bar + pad * 0.8)
        bw = min(bw, int(width * (0.86 if vertical else 0.46)))
        bh = int(big_fs * 1.22 + (sub_fs * 1.35 if sub else 0) + pad * 1.6)
        x = mx
        y = my if top else int(height * (0.70 if vertical else 0.74)) - bh
        s, e = _t(cd.at), _t(cd.end)
        slide = int(base * 0.03)
        # 그림자 → 카드 → 포인트 바 (모두 같은 슬라이드 인)
        sh = int(base * 0.006)
        events.append(f"Dialogue: 0,{s},{e},Card,,0,0,0,,{{\\an7{_mv(x, y + sh, slide)}\\1c{_c('#000000')}\\1a&HB4&\\blur{max(2, base * 0.01):.1f}\\bord0\\shad0\\p1}}{_rbox(bw, bh, radius)}{{\\p0}}")
        events.append(f"Dialogue: 1,{s},{e},Card,,0,0,0,,{{\\an7{_mv(x, y, slide)}\\1c{_c(white)}\\1a&H0C&\\bord0\\shad0\\p1}}{_rbox(bw, bh, radius)}{{\\p0}}")
        barh = bh - pad
        events.append(f"Dialogue: 2,{s},{e},Card,,0,0,0,,{{\\an7{_mv(x + pad // 2, y + pad // 2, slide)}\\1c{_c(accent)}\\bord0\\shad0\\p1}}{_rbox(bar, barh, bar // 2)}{{\\p0}}")
        tx = x + pad // 2 + bar + int(pad * 0.9)
        txs = tx - slide
        ty = y + int(pad * 0.75)
        if chapter:
            if sub:
                events.append(f"Dialogue: 3,{s},{e},Card,,0,0,0,,{{\\an7\\move({txs},{ty},{tx},{ty},0,220)\\fad(170,240)\\fs{sub_fs}\\1c{_c(accent)}\\bord0\\shad0\\fsp1}}{sub}")
                ty += int(sub_fs * 1.3)
            events.append(f"Dialogue: 3,{s},{e},Card,,0,0,0,,{{\\an7\\move({txs},{ty},{tx},{ty},0,220)\\fad(170,240)\\fs{big_fs}\\1c{_c(navy)}\\bord0\\shad0}}{title}")
        else:
            if sub:
                events.append(f"Dialogue: 3,{s},{e},Card,,0,0,0,,{{\\an7\\move({txs},{ty},{tx},{ty},0,220)\\fad(170,240)\\fs{sub_fs}\\1c{_c(gray)}\\bord0\\shad0}}{sub}")
                ty += int(sub_fs * 1.3)
            num = title[: len(title) - len(cd.unit)] if cd.unit and title.endswith(cd.unit) else title
            unit = cd.unit if cd.unit and title.endswith(cd.unit) else ""
            body = f"{{\\1c{_c(navy)}}}{_esc(num)}" + (f"{{\\1c{_c(accent)}\\fs{int(big_fs * 0.78)}}}{_esc(unit)}" if unit else "")
            events.append(f"Dialogue: 3,{s},{e},Card,,0,0,0,,{{\\an7\\move({txs},{ty},{tx},{ty},0,220)\\fad(170,240)\\fs{big_fs}\\bord0\\shad0}}{body}")
    return styles, events


def merge_ass(base: str, styles: Sequence[str], events: Sequence[str]) -> str:
    """자막 ASS 문서에 카드 Style/Dialogue 를 끼워 넣는다 (한 번의 libass 패스)."""
    if not events:
        return base
    out: List[str] = []
    in_styles = False
    for line in base.splitlines():
        out.append(line)
        if line.strip() == "[V4+ Styles]":
            in_styles = True
            continue
        if in_styles and line.startswith("Format:"):
            out.extend(styles)
            in_styles = False
    if not base.rstrip().endswith("]") and "[Events]" not in base:
        out.append("")
        out.append("[Events]")
        out.append("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")
    out.extend(events)
    return "\n".join(out) + "\n"


def cards_ass_document(cards: Sequence[Card], width: int, height: int, **kw) -> str:
    """자막을 안 굽는 경우를 위한 카드 전용 ASS 문서."""
    styles, events = cards_ass_parts(cards, width, height, **kw)
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n")
    return head + "\n".join(styles) + "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + "\n".join(events) + "\n"
