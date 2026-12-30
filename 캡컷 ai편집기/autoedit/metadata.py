"""제목·설명·해시태그·챕터 자동 생성.

자막(전사)을 분석해 유튜브 업로드에 바로 쓸 수 있는 메타데이터 초안을 만든다.
외부 API 없이 빈도 기반 키워드 추출 + 타임스탬프로 동작한다(오프라인).
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import List, Optional, Tuple

from .config import MetadataConfig
from .transcribe import Caption

# 키워드에서 흔히 떨어지는 한국어 조사/어미 (간단 처리용)
_PARTICLES = (
    "으로서",
    "으로써",
    "에서는",
    "에게서",
    "이라고",
    "라고",
    "으로",
    "에서",
    "에게",
    "한테",
    "까지",
    "부터",
    "이랑",
    "하고",
    "처럼",
    "보다",
    "마다",
    "조차",
    "이나",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "에",
    "의",
    "도",
    "로",
    "와",
    "과",
    "랑",
    "만",
    "요",
    "고",
)

_STOPWORDS = {
    "그래서",
    "그리고", "그리",
    "그러면",
    "그런데",
    "하지만",
    "그러니까",
    "이제",
    "정말",
    "진짜",
    "약간",
    "조금",
    "되게",
    "엄청",
    "이거",
    "저거",
    "그거",
    "여기",
    "거기",
    "우리",
    "제가",
    "저는",
    "그게",
    "근데",
    "이렇게",
    "그렇게",
    "어떤",
    "무슨",
    "그냥",
    "많이",
    "사실",
}

_WORD_RE = re.compile(r"[가-힣A-Za-z0-9]+")
# 서술어(동사·형용사) 꼴은 키워드가 아니다 — '찍어', '했는데', '뭐라던데' 같은 토큰 제외
_VERB_END = ("어", "아", "해", "요", "죠", "네", "다", "까", "지", "고", "서", "면", "니", "데", "라", "자", "게", "든", "래", "세",
             "줘", "봐", "온", "냐", "나", "된", "한", "난", "본", "간", "을", "습니다", "는데", "하고", "하는", "되는", "있는", "없는", "같은", "해서", "라고", "던데", "잖아", "거든")
_SPOKEN_STOP = {"지금", "마지막", "잠시만", "거기", "여기", "어디", "얼마", "하나", "나한테", "우리", "저희", "제가", "오늘", "내일",
                "그거", "저거", "이것", "그것", "뒤에", "앞에", "위에", "안에", "밖에", "옆에", "사실", "다시", "계속", "먼저", "한번", "일단", "그냥", "많이", "되게", "너무", "진짜"}


def _noun_like(token: str, vocab) -> bool:
    if token in vocab:
        return True
    if token in _SPOKEN_STOP or len(token) < 2:
        return False
    if re.fullmatch(r"\d+", token):          # 숫자만 있는 건 제외 ('9억'처럼 단위가 붙으면 통과)
        return False
    return not any(token.endswith(e) for e in _VERB_END if len(token) > len(e))


# 체언에만 붙는 조사 — 이게 붙어 나온 말은 끝 글자가 어미와 닮아도 명사다 ('투자가' → 투자, '공간을' → 공간, '견적서를' → 견적서)
_NOUN_PARTICLES = ("으로", "에서", "에게", "을", "를", "이", "가", "은", "의", "에", "와", "과")
_NOT_NOUN = re.compile(r"(다|는지|은지|을지|던지|면서|해서|어서|아서|거든|잖아|는데)$")   # '하다가'·'있는지를' 은 명사가 아니다


def _proven_nouns(tokens) -> set:
    out = set()
    for raw in tokens:
        for p in _NOUN_PARTICLES:
            stem = raw[: -len(p)]
            if raw.endswith(p) and len(stem) >= 2:
                if stem not in _SPOKEN_STOP and not _NOT_NOUN.search(stem) and not stem.isdigit():
                    out.add(stem)
                break
    return out


def _strip_particle(token: str) -> str:
    for p in _PARTICLES:
        if token.endswith(p) and len(token) > len(p) + 1:
            return token[: -len(p)]
    return token


def extract_keywords(captions: List[Caption], top_n: int = 12) -> List[str]:
    """자막에서 빈도 높은 키워드를 뽑는다."""
    from .config import DEFAULT_VOCAB

    # 고유명사는 조사 떼기에서 보호 ("아크로"의 '로'를 조사로 착각해 "아크"가 되는 문제)
    vocab = sorted(DEFAULT_VOCAB, key=len, reverse=True)
    counter: Counter = Counter()
    proven = _proven_nouns(r for c in captions for r in _WORD_RE.findall(c.text))
    for cap in captions:
        for raw in _WORD_RE.findall(cap.text):
            if len(raw) < 2:
                continue
            token = next((v for v in vocab if raw.startswith(v)), None) or (raw if raw in proven else _strip_particle(raw))
            if len(token) < 2 or token in _STOPWORDS or not (token in proven or _noun_like(token, vocab)):
                continue
            counter[token] += 1
    return [w for w, _ in counter.most_common(top_n)]


def _fmt_ts(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def build_chapters(
    captions: List[Caption], min_gap: float = 40.0, max_title: int = 22
) -> List[Tuple[float, str]]:
    """타임스탬프 챕터 목록을 만든다. 첫 챕터는 항상 0:00."""
    if not captions:
        return []
    chapters: List[Tuple[float, str]] = []
    last = -1e9
    for cap in captions:
        if cap.start - last >= min_gap or not chapters:
            title = cap.text.strip().rstrip(".,!?").strip()
            if len(title) > max_title:
                title = title[:max_title] + "…"
            start = 0.0 if not chapters else cap.start
            chapters.append((start, title))
            last = cap.start
    # 유튜브 챕터는 첫 항목이 0:00 이어야 한다
    if chapters and chapters[0][0] != 0.0:
        chapters[0] = (0.0, chapters[0][1])
    return chapters


def suggest_titles(keywords: List[str], n: int = 5, hooks: Optional[List[str]] = None) -> List[str]:
    """제목 후보: 훅 문장(실제 대사의 질문·숫자) 기반 + 키워드 템플릿. 과장 표현은 쓰지 않는다."""
    kw = keywords + ["", "", ""]
    templates: List[str] = []
    for h in (hooks or [])[:2]:
        h = re.sub(r"\s+", " ", h).strip().rstrip(".,")
        if 4 <= len(h) <= 32:
            templates.append(f"{h} | {kw[0]}".strip(" |") if kw[0] and kw[0] not in h else h)
    templates += [
        # (표시광고법: '완벽·최고·이거 모르면 손해' 같은 과장·낚시 표현은 쓰지 않는다)
        f"{kw[0]} {kw[1]} 한눈에 정리".strip(),
        f"{kw[0]}, 핵심만 알려드립니다",
        f"{kw[0]} 핵심만 빠르게 정리",
        f"초보도 이해하는 {kw[0]} {kw[1]}".strip(),
        f"{kw[0]} 하는 법 | {kw[1]} 총정리".strip().strip("|").strip(),
        f"{kw[0]} 제대로 알려드립니다",
        f"{kw[0]}·{kw[1]} 5분 요약".strip("·"),
    ]
    seen, out = set(), []
    for t in templates:
        t = re.sub(r"\s+", " ", t).strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= n:
            break
    return out


def generate_metadata(
    captions: List[Caption], cfg: MetadataConfig, *, hooks: Optional[List[str]] = None, shorts: Optional[List[dict]] = None,
) -> Tuple[str, dict]:
    """메타데이터 텍스트와 구조(dict)를 반환한다. hooks = 숏츠 훅 문장(제목 후보에 씀)."""
    keywords = extract_keywords(captions, cfg.num_hashtags)
    titles = suggest_titles(keywords, cfg.num_titles, hooks)
    chapters = build_chapters(captions, cfg.min_chapter_gap)
    brand = [t for t in (cfg.brand_tags or []) if t]
    hashtags = [f"#{k}" for k in brand] + [f"#{k}" for k in keywords[: cfg.num_hashtags] if k not in brand]
    hashtags = hashtags[: cfg.num_hashtags + len(brand)]

    summary = " ".join(c.text for c in captions[:3]).strip()
    if len(summary) > 180:
        summary = summary[:180] + "…"

    lines: List[str] = []
    lines.append("=== 제목 후보 (마음에 드는 걸로 고르거나 다듬어 쓰세요) ===")
    for i, t in enumerate(titles, 1):
        lines.append(f"{i}. {t}")
    lines.append("")
    lines.append("=== 설명란 (복사해서 붙여넣기) ===")
    if summary:
        lines.append(summary)
        lines.append("")
    if chapters:
        lines.append("⏱️ 타임스탬프")
        for ts, title in chapters:
            lines.append(f"{_fmt_ts(ts)} {title}")
        lines.append("")
    if cfg.channel_name:
        lines.append(f"— {cfg.channel_name}")
        lines.append("")
    if hashtags:
        lines.append(" ".join(hashtags))
    lines.append("")
    lines.append("=== 태그 (쉼표로 구분) ===")
    tags = list(brand) + [k for k in keywords if k not in brand]
    lines.append(", ".join(tags))
    if shorts:
        lines.append("")
        lines.append("=== 숏츠 ===")
        for i, sh in enumerate(shorts, 1):
            lines.append(f"{i}. {_fmt_ts(sh.get('start', 0))}~{_fmt_ts(sh.get('end', 0))} ({sh.get('duration', 0):.0f}초) · {sh.get('hook', '')}")

    text = "\n".join(lines)
    desc_lines = ([summary, ""] if summary else []) + ([ "⏱️ 타임스탬프"] + [f"{_fmt_ts(ts)} {t}" for ts, t in chapters] + [""] if chapters else []) \
        + ([f"— {cfg.channel_name}", ""] if cfg.channel_name else []) + [" ".join(hashtags)]
    return text, {
        "titles": titles,
        "chapters": [[ts, t] for ts, t in chapters],
        "hashtags": hashtags,
        "keywords": keywords,
        "tags": tags,
        "description": "\n".join(desc_lines).strip(),
        "shorts": shorts or [],
    }


def write_metadata(captions: List[Caption], out_path: Path, cfg: MetadataConfig, *, hooks: Optional[List[str]] = None,
                   shorts: Optional[List[dict]] = None):
    """메타데이터를 텍스트 파일로 저장하고 (텍스트, 구조)를 반환한다."""
    text, data = generate_metadata(captions, cfg, hooks=hooks, shorts=shorts)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return text, data
