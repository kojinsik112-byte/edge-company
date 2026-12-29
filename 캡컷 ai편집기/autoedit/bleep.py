"""비속어 삐 — 자막(단어 타임스탬프)에서 욕설·비속어를 찾아 그 구간의 소리를 '삐'(또는 묵음)로 바꾸고, 자막 글자는 'ㅅ*' 로 가린다.

- 찾기 규칙은 정규식(한국어·영어). 강한 욕(strong)은 항상, 가벼운 비속어(mild)는 '비속어까지' 설정일 때만.
- 되돌릴 수 있다: 원문 자막은 그대로 두고, 가릴 자리(hit) 목록만 만들어 렌더 때 적용한다. 사람이 자리별로 '그냥 두기' 가능.
- 소리: ffmpeg `volume=0:enable=` 로 그 구간만 끄고, 1kHz 사인파를 같은 구간에만 섞는다. 영상은 복사(재인코딩 없음).
- 자막: 가려진 글자로 SRT·번인·숏츠 모두 동일하게 나간다.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .config import OutputConfig
from .ffmpeg import has_audio, probe_duration, run
from .transcribe import Caption

logger = logging.getLogger("autoedit.bleep")

_H = r"(?<![가-힣])"   # 앞에 한글이 붙어 있지 않을 때 (출시발표·시발점 같은 말은 제외)

# 강한 욕설 — 항상 가린다
STRONG: List[str] = [
    r"[씨시쓰][\s]?[발빨팔바]{1}(?![점역])",   # 씨발·시발·씨팔·시팔 (시발점·시발역 제외)
    r"[씨시]\s?[이]?\s?바[알]",            # 씨바알
    r"ㅅㅂ|ㅆㅂ|ㅄ|ㅂㅅ",
    r"좆|좃",
    r"병\s?신|븅\s?신|빙\s?신",
    r"개\s?새\s?끼|개\s?새\s?키|새\s?끼(?!\s?손)|새\s?키|색\s?히|쌔\s?끼",
    r"지\s?랄|지\s?럴",
    r"염\s?병|옘\s?병",
    r"썅|쌍\s?놈|쌍\s?년|개\s?년|미친\s?년|미친\s?놈",
    r"니\s?미\s?럴|니\s?미|느\s?금\s?마|느\s?금",
    r"호로\s?새|호로\s?자식|후레\s?자식",
    r"창\s?녀|걸\s?레\s?년|걸레\s?같",
    r"\bf+u+c+k+\w*|\bsh[i1]+t+\w*|\bb[i1]+t+ch\w*|\bass\s?hole\w*|\bbastard\w*|\bmother\s?f\w+",
]
# 가벼운 비속어 — '비속어까지' 설정일 때만
MILD: List[str] = [
    r"존\s?나|존\s?내|졸\s?라|조\s?낸",
    r"미\s?친(?!\s?듯|\s?척)",
    r"꺼\s?져|닥\s?쳐|닥\s?치",
    r"개\s?같|개\s?소리|개\s?빡|개\s?짜증",
    r"또\s?라\s?이|돌\s?아\s?이|등\s?신|멍\s?청\s?이",
    r"엿\s?먹|엿\s?이나",
    r"빡\s?쳐|빡\s?치",
    r"\bdamn\w*|\bcrap\w*|\bdick\w*|\bpiss\w*|\bhell\b",
]
_RE_STRONG = re.compile(_H + "(?:" + "|".join(STRONG) + ")", re.IGNORECASE)
_RE_ALL = re.compile(_H + "(?:" + "|".join(STRONG + MILD) + ")", re.IGNORECASE)

PAD = 0.04          # 단어 앞뒤 여유(초)
BEEP_HZ = 1000
BEEP_AMP = 0.2      # 삐 소리 진폭 (0.2 = 피크 -14dBFS, 목소리보다 조금 아래)


@dataclass
class Hit:
    id: str
    cap: int          # 자막 번호
    word: str         # 원문 단어(매치된 글자)
    masked: str       # 가린 글자
    start: float
    end: float
    level: str        # strong / mild

    def public(self) -> Dict:
        return {"id": self.id, "cap": self.cap, "word": self.word, "masked": self.masked,
                "start": round(self.start, 2), "end": round(self.end, 2), "level": self.level}


_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def mask_word(word: str) -> str:
    """'씨발' → 'ㅆ*', 'fuck' → 'f***', 'ㅅㅂ' → 'ㅅ*'. 첫 글자의 초성만 남긴다 (방송 자막 관례)."""
    w = word.strip()
    if not w:
        return word
    first = w[0]
    if "가" <= first <= "힣":
        first = _CHO[(ord(first) - 0xAC00) // 588]
    rest = "".join("*" if not ch.isspace() else ch for ch in w[1:])
    return first + rest


def _compile(extra: Sequence[str], level: str) -> re.Pattern:
    base = _RE_ALL if level == "all" else _RE_STRONG
    extra = [re.escape(w.strip()) for w in extra if w and w.strip()]
    if not extra:
        return base
    return re.compile(base.pattern + "|" + _H + "(?:" + "|".join(extra) + ")", re.IGNORECASE)


def _token_spans(text: str) -> List[Tuple[int, int]]:
    """styles.tokens_of(text.split()) 와 같은 단어 순서로 (시작, 끝) 글자 위치."""
    return [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]


def plan_bleep(captions: Sequence[Caption], *, level: str = "strong", extra: Sequence[str] = (), skip: Sequence[str] = ()) -> List[Hit]:
    """자막에서 가릴 자리를 찾는다. 단어 타임스탬프(없으면 글자 비율 추정)로 소리 구간을 정한다."""
    from .styles import words_for

    pat = _compile(extra, level)
    hits: List[Hit] = []
    skipset = set(skip)
    for ci, cap in enumerate(captions):
        text = cap.text
        matches = list(pat.finditer(text))
        if not matches:
            continue
        spans = _token_spans(text)
        words = words_for(cap)
        for m in matches:
            idx = [k for k, (a, b) in enumerate(spans) if a < m.end() and b > m.start()]
            if idx and len(words) == len(spans):
                s = min(words[k].start for k in idx)
                e = max(words[k].end for k in idx)
            else:  # 토큰 매핑 실패 → 글자 위치 비율
                dur = max(0.05, cap.end - cap.start)
                s = cap.start + dur * m.start() / max(1, len(text))
                e = cap.start + dur * m.end() / max(1, len(text))
            s, e = max(cap.start, s - PAD), min(cap.end, e + PAD)
            if e - s < 0.12:
                mid = (s + e) / 2
                s, e = max(cap.start, mid - 0.08), min(cap.end, mid + 0.08)
            word = m.group(0)
            lv = "strong" if _RE_STRONG.fullmatch(word) or _RE_STRONG.match(word) else "mild"
            hid = f"b{int(round(s * 100)):07d}"
            if hid in skipset:
                continue
            hits.append(Hit(id=hid, cap=ci, word=word, masked=mask_word(word), start=s, end=e, level=lv))
    return hits


def mask_captions(captions: Sequence[Caption], hits: Sequence[Hit], *, level: str = "strong", extra: Sequence[str] = ()) -> List[Caption]:
    """자막 글자 가리기 — 원본은 건드리지 않고 복사본을 돌려준다. (hits 가 가리키는 자막만)"""
    pat = _compile(extra, level)
    caps_with_hits = {h.cap for h in hits}
    out: List[Caption] = []
    for ci, cap in enumerate(captions):
        if ci not in caps_with_hits:
            out.append(cap)
            continue
        text = pat.sub(lambda m: mask_word(m.group(0)), cap.text)
        out.append(replace(cap, text=text))
    return out


def mask_text(text: str, *, level: str = "strong", extra: Sequence[str] = ()) -> str:
    """글자열 하나에서 욕설(+직접 추가한 말)을 'ㅅ*' 식으로 가린다 — 번역 자막 줄에 쓴다 (영어 욕은 영어 규칙으로 잡힌다)."""
    if not text:
        return text
    return _compile(extra, level).sub(lambda m: mask_word(m.group(0)), text)


def _enable_expr(ranges: Sequence[Tuple[float, float]]) -> str:
    return "+".join(f"between(t,{s:.3f},{e:.3f})" for s, e in ranges)


def apply_bleep(video: Path, hits: Sequence[Hit], out_path: Path, out_cfg: OutputConfig, *, mode: str = "beep") -> Optional[Path]:
    """가릴 구간의 소리를 끄고(묵음) 삐 소리를 섞는다. 영상 스트림은 복사."""
    if not hits or not has_audio(video):
        return None
    ranges = sorted((h.start, h.end) for h in hits)
    merged: List[Tuple[float, float]] = []
    for s, e in ranges:
        if merged and s <= merged[-1][1] + 0.02:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    en = _enable_expr(merged)
    dur = probe_duration(video)
    if mode == "mute":
        filt = f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0:enable='{en}'[a]"
    else:
        filt = (
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0:enable='{en}'[v];"
            f"aevalsrc={BEEP_AMP:.3f}*sin({BEEP_HZ}*2*PI*t):s=48000:c=stereo:d={dur:.3f},"
            f"volume=0:enable='not({en})'[b];"
            f"[v][b]amix=inputs=2:duration=first:normalize=0:dropout_transition=0[a]"
        )
    run([
        "ffmpeg", "-y", "-i", str(video), "-filter_complex", filt, "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", out_cfg.audio_bitrate, "-movflags", "+faststart", str(out_path),
    ])
    logger.info("비속어 %d곳 %s", len(merged), "삐" if mode != "mute" else "묵음")
    return out_path


def summary(hits: Sequence[Hit], *, mode: str, level: str) -> Dict:
    return {
        "count": len(hits), "mode": mode, "level": level,
        "strong": sum(1 for h in hits if h.level == "strong"), "mild": sum(1 for h in hits if h.level == "mild"),
        "hits": [h.public() for h in hits],
    }
