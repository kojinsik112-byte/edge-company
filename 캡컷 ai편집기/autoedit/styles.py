"""프리미엄 자막 스타일 엔진.

캡컷/브루 같은 유료 편집기 수준의 '움직이는 자막'을 ASS로 만든다.
- 말을 짧은 구절(한 줄)로 쪼개서 보여주고, 지금 말하는 단어를 색·크기로 강조
- 숫자·핵심 단어는 포인트 색으로 고정 강조 (AI 키워드 선정 가능)
- 구절이 바뀔 때 살짝 떠오르며 나타나는 애니메이션, 네온 글로우, 박스 배경 등

스타일은 STYLES 에 프리셋으로 정의한다. 글꼴이 PC에 없으면 맑은 고딕으로 대체한다.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

from .transcribe import Caption, Word


# ───────────────────────────── 스타일 프리셋 ─────────────────────────────


@dataclass(frozen=True)
class SubStyle:
    key: str
    label: str
    desc: str
    font: str = "Malgun Gothic"
    bold: bool = True
    size: float = 0.066          # 가로 영상: 화면 높이 대비 글자 크기
    size_v: float = 0.082        # 세로 영상: 화면 폭 대비 글자 크기
    max_chars: int = 18          # 가로 영상 한 구절 최대 글자수
    max_chars_v: int = 10        # 세로 영상 한 구절 최대 글자수
    text: str = "#FFFFFF"        # 기본 글자색
    outline_color: str = "#000000"
    outline: float = 0.10        # 외곽선 두께 (글자 크기 대비)
    shadow: float = 0.0          # 그림자 거리 (글자 크기 대비)
    shadow_color: str = "#000000"
    shadow_alpha: int = 0x60     # 0=불투명, 255=투명
    box: bool = False            # 글자 뒤 박스 배경
    box_color: str = "#000000"
    box_alpha: int = 0x50
    active: Optional[str] = None  # 지금 말하는 단어 색 (None=강조 안 함)
    active_scale: int = 100      # 지금 말하는 단어 확대(%)
    keyword: Optional[str] = None  # 핵심 단어/숫자 강조색
    glow: Optional[str] = None   # 네온 글로우 색
    pop_in: bool = True          # 구절 등장 시 살짝 떠오르기
    fade_ms: int = 0             # 구절 페이드 인/아웃(ms)
    pos: float = 0.085           # 가로 영상: 아래에서부터 위치 (화면 높이 대비)
    pos_v: float = 0.13          # 세로 영상: 아래에서부터 위치 (편집실 '높이'로 더 올리고 내린다)
    spacing: float = 0.0         # 자간 (글자 크기 대비)
    strip_punct: bool = True     # 마침표·쉼표 숨기기 (캡컷식 깔끔한 자막)
    preview_bg: str = "#2B3440"  # 미리보기 카드 배경
    anim: str = "pop"            # 단어 애니메이션 pop(팝업)/bounce(바운스)/typing(타이핑)/sweep(하이라이트 스윕)/none
    outline_alpha: int = 0       # 외곽선 투명도 (0=불투명, 255=투명) — 고급 스타일은 반투명 얇은 선으로 '테두리 티'를 없앤다
    blur: float = 0.0            # 외곽선·그림자 가장자리 번짐 (글자 크기 대비) — 딱딱한 선 대신 부드러운 후광
    fallback: Optional[str] = None  # 동봉 글꼴이 없을 때 쓸 시스템 글꼴 (없으면 맑은 고딕)


STYLES: Dict[str, SubStyle] = {
    s.key: s
    for s in [
        SubStyle(
            key="pop",
            label="팝",
            desc="지금 말하는 단어가 노랗게 톡 튀어나와요. 숏츠·릴스 1순위",
            font="Black Han Sans",
            bold=False,
            active="#FFE14D",
            active_scale=114,
            keyword="#FFE14D",
            outline=0.11,
            shadow=0.05,
            anim="pop",
        ),
        SubStyle(
            key="clean",
            label="클린",
            desc="흰 글씨 + 은은한 그림자. 강의·인터뷰·브이로그",
            font="Pretendard",
            size=0.058,
            size_v=0.072,
            max_chars=22,
            max_chars_v=12,
            outline=0.035,
            outline_color="#1A1A1A",
            shadow=0.04,
            shadow_alpha=0x70,
            keyword="#8FE3FF",
            pop_in=False,
            fade_ms=120,
            anim="none",
        ),
        SubStyle(
            key="box",
            label="박스",
            desc="반투명 검정 박스 위 흰 글씨. 어떤 배경에서도 또렷",
            font="Pretendard",
            size=0.056,
            size_v=0.070,
            max_chars=22,
            max_chars_v=12,
            box=True,
            box_alpha=0x40,
            outline=0.28,           # 박스 모드에선 외곽선 = 박스 여백
            active="#5CF2C2",
            keyword="#5CF2C2",
            anim="typing",
        ),
        SubStyle(
            key="variety",
            label="예능",
            desc="노란 굵은 글씨 + 두꺼운 테두리. 예능 자막 느낌",
            font="Black Han Sans",
            bold=False,
            size=0.078,
            size_v=0.095,
            max_chars=14,
            max_chars_v=8,
            text="#FFE600",
            outline_color="#3B1F00",
            outline=0.13,
            shadow=0.09,
            shadow_color="#3B1F00",
            shadow_alpha=0x00,
            active="#FFFFFF",
            active_scale=118,
            keyword="#FF6B3D",
            anim="bounce",
        ),
        SubStyle(
            key="neon",
            label="네온",
            desc="민트빛으로 빛나는 글자. 제품·조명·밤 분위기",
            font="Do Hyeon",
            bold=False,
            outline=0.06,
            outline_color="#04121A",
            glow="#22E3FF",
            active="#B6FFF6",
            active_scale=110,
            keyword="#FF5CF0",
            preview_bg="#0E1726",
            anim="sweep",
        ),
        SubStyle(
            key="edge",
            label="엣지 브랜드",
            desc="엣지 네이비 박스 + 오렌지 포인트. 회사 공식 영상용",
            font="Pretendard",
            size=0.058,
            size_v=0.072,
            max_chars=20,
            max_chars_v=11,
            box=True,
            box_color="#13254A",
            box_alpha=0x10,
            outline=0.30,
            active="#FFA43B",
            active_scale=108,
            keyword="#FFA43B",
            anim="pop",
        ),
        SubStyle(
            key="cinema",
            label="시네마",
            desc="작고 넓은 자간, 천천히 페이드. 감성·제품 무드",
            font="Pretendard",
            bold=False,
            size=0.046,
            size_v=0.058,
            max_chars=26,
            max_chars_v=14,
            outline=0.0,
            shadow=0.05,
            shadow_alpha=0x40,
            spacing=0.08,
            pop_in=False,
            fade_ms=300,
            pos=0.07,
            anim="none",
        ),
        # ── 고급·미니멀 계열 (회장 요청 2026-12-17: "깔끔하고 고급스러운") ──
        SubStyle(
            key="premium",
            label="프리미엄",
            desc="가는 흰 글씨, 넓은 자간, 금빛 포인트. 테두리 없이 부드러운 후광만 — 브랜드 필름·고급 제품",
            font="Pretendard",
            bold=False,
            size=0.052,
            size_v=0.066,
            max_chars=24,
            max_chars_v=13,
            text="#F7F4EC",
            outline=0.05,
            outline_color="#000000",
            outline_alpha=0x70,
            blur=0.06,
            shadow=0.0,
            spacing=0.05,
            keyword="#E3C27A",
            pop_in=False,
            fade_ms=220,
            pos=0.09,
            preview_bg="#1C1A17",
            anim="none",
        ),
        SubStyle(
            key="editorial",
            label="에디토리얼",
            desc="명조(바탕)체, 잡지 캡션처럼 차분하게. 금빛 포인트 — 인터뷰·공간·스토리",
            font="Gowun Batang",
            fallback="Batang",
            bold=False,
            size=0.052,
            size_v=0.066,
            max_chars=22,
            max_chars_v=12,
            text="#FFFFFF",
            outline=0.045,
            outline_color="#000000",
            outline_alpha=0x60,
            blur=0.05,
            shadow=0.0,
            spacing=0.035,
            keyword="#E3C27A",
            pop_in=False,
            fade_ms=280,
            pos=0.09,
            preview_bg="#1F1D1B",
            anim="none",
        ),
        SubStyle(
            key="glass",
            label="글래스",
            desc="아주 옅은 검정 유리판 위 가는 흰 글씨. 말하는 단어가 은은하게 밝아져요 — 설명·강의·프레젠테이션",
            font="Pretendard",
            bold=False,
            size=0.050,
            size_v=0.064,
            max_chars=24,
            max_chars_v=13,
            box=True,
            box_color="#0B0D12",
            box_alpha=0x78,
            outline=0.38,           # 박스 여백
            spacing=0.03,
            active="#DDEBFF",
            keyword="#9ED8FF",
            pop_in=False,
            fade_ms=150,
            preview_bg="#2A2F3A",
            anim="sweep",
        ),
        SubStyle(
            key="white",
            label="화이트",
            desc="반투명 흰 판 위 짙은 글씨. 밝고 정돈된 느낌 — 아파트·인테리어·상담 영상",
            font="Pretendard",
            bold=True,
            size=0.050,
            size_v=0.064,
            max_chars=24,
            max_chars_v=13,
            box=True,
            box_color="#FFFFFF",
            box_alpha=0x38,
            outline=0.36,           # 박스 여백
            text="#15181E",
            spacing=0.02,
            keyword="#B8862B",
            pop_in=False,
            fade_ms=150,
            preview_bg="#C9CDD4",
            anim="none",
        ),
        # ── 2.4 추가 ──
        SubStyle(
            key="tv", label="방송 노랑", desc="노란 굵은 글씨에 두꺼운 검정 테두리. 어떤 화면에서도 읽혀요 — 정보·뉴스형",
            font="Pretendard", text="#FFE23F", outline=0.13, shadow=0.04, keyword="#FFFFFF", anim="none", size=0.062, size_v=0.078,
        ),
        SubStyle(
            key="shout", label="외침", desc="흰 굵은 글씨에 빨간 테두리. 놀람·경고·반전에 강해요",
            font="Black Han Sans", bold=False, outline_color="#D3121E", outline=0.14, shadow=0.06, active="#FFF06A", active_scale=118,
            keyword="#FFF06A", size=0.072, size_v=0.092, max_chars_v=9, preview_bg="#3A2224", anim="bounce",
        ),
        SubStyle(
            key="cobalt", label="코발트", desc="흰 굵은 글씨에 파란 테두리. 시원하고 또렷한 회사 영상용",
            font="Black Han Sans", bold=False, outline_color="#0B57C9", outline=0.13, shadow=0.03, active="#BFE3FF", active_scale=110,
            keyword="#FFE14D", preview_bg="#22344F",
        ),
        SubStyle(
            key="mint", label="민트 라벨", desc="민트색 판 위 짙은 글씨. 생활 꿀팁·후기·브이로그",
            font="Do Hyeon", bold=False, box=True, box_color="#8FF0D0", box_alpha=0x0C, outline=0.30, text="#0D3B33", keyword="#C2255C",
            size=0.060, size_v=0.076, strip_punct=True, preview_bg="#33433F", anim="none", fade_ms=100, pop_in=False,
        ),
        SubStyle(
            key="note", label="메모지", desc="노란 메모지 위 동글동글한 글씨. 귀엽고 친근한 설명",
            font="Jua", bold=False, box=True, box_color="#FFF1A8", box_alpha=0x06, outline=0.32, text="#3A2C12", keyword="#D9480F",
            size=0.060, size_v=0.076, preview_bg="#4A4334", anim="none",
        ),
        SubStyle(
            key="red", label="속보", desc="빨간 판 위 흰 굵은 글씨. 할인·마감·중요 공지",
            font="Pretendard", box=True, box_color="#D3121E", box_alpha=0x08, outline=0.30, text="#FFFFFF", keyword="#FFE14D",
            size=0.056, size_v=0.072, preview_bg="#3A2A2C", anim="none", pop_in=False,
        ),
        SubStyle(
            key="candy", label="캔디", desc="분홍 테두리의 통통한 글씨. 말하는 단어가 통통 튀어요",
            font="Jua", bold=False, outline_color="#E64980", outline=0.15, active="#FFF3BF", active_scale=116, keyword="#FFF3BF",
            size=0.068, size_v=0.086, preview_bg="#4A2F3B", anim="bounce",
        ),
        SubStyle(
            key="thin", label="얇은 흰색", desc="가늘고 넓은 흰 글씨에 옅은 그림자. 인테리어·풍경 영상에 조용히",
            font="Pretendard", bold=False, outline=0.03, outline_alpha=0x90, shadow=0.03, shadow_alpha=0x70, blur=0.03, spacing=0.05,
            size=0.046, size_v=0.058, max_chars=24, max_chars_v=14, keyword="#FFE9A8", pop_in=False, fade_ms=200, anim="none",
        ),
        SubStyle(
            key="novel", label="감성 명조", desc="따뜻한 크림색 명조에 부드러운 그림자. 사연·감사·엔딩 멘트",
            font="Gowun Batang", fallback="Batang", text="#FFF6E3", outline=0.05, outline_alpha=0x60, shadow=0.05, shadow_alpha=0x50, blur=0.04,
            size=0.056, size_v=0.070, max_chars=22, max_chars_v=12, keyword="#FFC9A3", pop_in=False, fade_ms=240, anim="none", preview_bg="#3B332B",
        ),
    ]
}

DEFAULT_STYLE = "pop"
ANIMS = {
    "auto": "프리셋 기본",
    "pop": "팝업 — 말하는 단어가 톡 커져요",
    "bounce": "바운스 — 커졌다 돌아와요",
    "typing": "타이핑 — 말하는 순서대로 나타나요",
    "sweep": "스윕 — 말한 단어가 차례로 물들어요",
    "none": "없음 — 문장만 또렷하게",
}
MAX_LINE_CHARS = 14   # 한 줄 최대 글자 수 (스펙)
MAX_LINES = 2         # 한 화면 최대 줄 수 (스펙)


def get_style(key: Optional[str]) -> SubStyle:
    return STYLES.get(key or DEFAULT_STYLE, STYLES[DEFAULT_STYLE])


# ───────────────────────────── 글꼴 ─────────────────────────────

# 글꼴 이름 → 파일명(들). assets/fonts 또는 윈도우 글꼴 폴더에 있으면 사용.
FONT_FILES: Dict[str, Sequence[str]] = {
    "Black Han Sans": ("BlackHanSans-Regular.ttf",),
    "Do Hyeon": ("DoHyeon-Regular.ttf",),
    "Jua": ("Jua-Regular.ttf",),
    "Pretendard": ("Pretendard-Bold.otf", "Pretendard-Regular.otf", "PretendardVariable.ttf"),
    "Malgun Gothic": ("malgun.ttf", "malgunbd.ttf"),
    "Gowun Batang": ("GowunBatang-Regular.ttf", "GowunBatang-Bold.ttf"),
    "Batang": ("batang.ttc",),
}
FALLBACK_FONT = "Malgun Gothic"


def fonts_dir() -> Path:
    """동봉 글꼴 폴더 (캡컷 ai편집기/assets/fonts)."""
    return Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _font_dirs() -> List[Path]:
    dirs = [fonts_dir()]
    windir = os.environ.get("WINDIR")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    return dirs


def font_available(name: str) -> bool:
    files = FONT_FILES.get(name)
    if not files:
        return True  # 모르는 글꼴은 시스템에 맡김
    return any((d / f).exists() for d in _font_dirs() for f in files)


def resolve_font(style: SubStyle) -> SubStyle:
    """원하는 글꼴이 없으면 맑은 고딕(굵게)으로 바꾼다."""
    if font_available(style.font):
        return style
    if style.fallback and font_available(style.fallback):
        return replace(style, font=style.fallback)
    return replace(style, font=FALLBACK_FONT, bold=True)


# ───────────────────────────── 색/시간 유틸 ─────────────────────────────


def ass_color(hex_color: str, alpha: int = 0) -> str:
    """'#RRGGBB' → ASS '&HAABBGGRR'."""
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper().replace("&H", "&H", 1)


def _c(hex_color: str) -> str:
    """인라인 색 태그용 '&HBBGGRR&'."""
    h = hex_color.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _t(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(text: str) -> str:
    return text.replace("\\", "＼").replace("{", "(").replace("}", ")").replace("\n", " ")


# ───────────────────────────── 단어·구절 ─────────────────────────────

_PUNCT_TAIL = re.compile(r"[.,…·]+$")
_SENT_END = re.compile(r"[.?!…]$")
_NUMERIC = re.compile(r"\d")
_PRICE_WORD = re.compile(r"(원|억|만원|천원|할인|무료|공짜|특가|세일|혜택|가격)$|^(가격|무료|할인|특가)")
_EMOTION = re.compile(r"^(진짜|완전|대박|미쳤|엄청|놀라|감동|행복|좋아|최고|신기|소름|역대급|강력|핵심|중요|꼭|반드시|확실)")
_NEGATIVE = re.compile(r"^(안\s?돼|절대|주의|위험|금지|문제|실패|조심|경고|하지\s?마|불량|고장|사고|손해|후회|망)")

EMPHASIS = {
    "color": "포인트색",
    "big": "크게",
    "marker": "형광펜",
    "red": "빨강",
}
MARKER_COLOR = "#FFE14D"
BIG_SCALE = 145     # '크게' 강조한 단어 크기(%)
RED_COLOR = "#FF4B4B"
POSITIONS = ("bottom", "middle", "top")
ALIGNS = ("left", "center", "right")


def tokens_of(text: str) -> List[str]:
    """자막 글자를 단어(띄어쓰기 단위)로 나눈다. 줄바꿈도 단어 경계."""
    return text.split()


def wrap_balanced(text: str, max_line: int) -> str:
    """한 문장을 끊지 않고, 줄 길이가 고르게 여러 줄로 나눈다 (방송 자막식)."""
    flat = " ".join(text.split())
    toks = flat.split()
    n_lines = max(1, -(-len(flat) // max_line))  # 올림
    if n_lines == 1 or len(toks) < 2:
        return flat
    n_lines = min(n_lines, len(toks))
    target = len(flat) / n_lines
    lines, cur = [], []
    for tk in toks:
        cand = " ".join(cur + [tk])
        if cur and len(cand) > target + 2 and len(lines) < n_lines - 1:
            lines.append(" ".join(cur))
            cur = [tk]
        else:
            cur.append(tk)
    lines.append(" ".join(cur))
    return "\n".join(lines)


# 줄 머리에 혼자 오면 어색한 의존명사·보조 어절 — 앞 줄에 붙인다 (조사·의존명사에서 끊기지 않게)
_DEP_TOKENS = {"게", "거", "건", "걸", "것", "수", "중", "등", "때", "뿐", "및", "데", "지", "줄", "척", "만", "도", "는", "은", "이", "가", "를", "을", "에", "의", "와", "과", "로"}
# 줄 끝에 혼자 남으면 어색한 어절(부정 부사·관형사·수관형사) — 다음 줄로 내린다
_LEAD_TOKENS = {"안", "못", "잘", "더", "덜", "그", "이", "저", "한", "두", "세", "네", "몇", "새", "헌", "온", "각", "매", "약", "총"}


def wrap_ko(text: str, max_line: int = MAX_LINE_CHARS) -> List[str]:
    """한 문장을 어절(띄어쓰기) 경계에서만 끊어 줄 길이가 고른 줄들로 나눈다.

    · 한 줄 max_line 자 이내(공백 포함) · 조사·의존명사 어절이 줄 머리에 오지 않게 · 줄 길이를 고르게.
    어절 하나가 max_line 보다 길면 그 어절은 혼자 한 줄.
    """
    toks = " ".join(text.split()).split()
    if not toks:
        return []
    flat = " ".join(toks)
    if len(flat) <= max_line or len(toks) == 1:
        return [flat]
    n_lines = max(1, -(-len(flat) // max_line))
    best: Optional[List[str]] = None
    # 줄 수를 늘려 가며 '모든 줄이 max_line 이내'가 되는 가장 고른 분할을 찾는다
    for n in range(n_lines, len(toks) + 1):
        target = len(flat) / n
        lines: List[List[str]] = []
        cur: List[str] = []
        for tk in toks:
            cand = " ".join(cur + [tk])
            if cur and len(cand) > max_line:
                lines.append(cur); cur = [tk]
            elif cur and len(cand) > target + 1 and len(lines) < n - 1:
                lines.append(cur); cur = [tk]
            else:
                cur.append(tk)
        if cur:
            lines.append(cur)
        # 조사·의존명사가 줄 머리에 왔으면 앞 줄 끝으로 올린다 (앞 줄이 넘치지 않을 때만)
        for i in range(1, len(lines)):
            if lines[i] and _PUNCT_TAIL.sub("", lines[i][0]) in _DEP_TOKENS and lines[i - 1]:
                if len(" ".join(lines[i - 1] + [lines[i][0]])) <= max_line:
                    lines[i - 1].append(lines[i].pop(0))
        # '안/못/그/한' 같은 어절이 줄 끝에 남았으면 다음 줄 머리로 내린다 (뒷말과 붙어야 뜻이 산다)
        for i in range(len(lines) - 1):
            if len(lines[i]) > 1 and lines[i][-1] in _LEAD_TOKENS and lines[i + 1]:
                if len(" ".join([lines[i][-1]] + lines[i + 1])) <= max_line:
                    lines[i + 1].insert(0, lines[i].pop())
        lines = [ln for ln in lines if ln]
        if all(len(" ".join(ln)) <= max_line for ln in lines):
            best = [" ".join(ln) for ln in lines]
            break
    if best is None:
        best = [" ".join(ln) for ln in lines]
    return best


def line_breaks_of(text: str) -> Set[int]:
    """사람이 Enter로 넣은 줄바꿈 위치 = '이 번호 단어 뒤에서 줄바꿈'."""
    breaks: Set[int] = set()
    count = 0
    lines = [ln for ln in text.split("\n") if ln.strip()]
    for ln in lines[:-1]:
        count += len(ln.split())
        breaks.add(count - 1)
    return breaks


def estimate_words(cap: Caption) -> List[Word]:
    """단어 타임스탬프가 없으면 글자 수 비율로 나눠 추정한다."""
    tokens = tokens_of(cap.text)
    if not tokens:
        return []
    dur = max(0.05, cap.end - cap.start)
    weights = [max(1, len(t)) for t in tokens]
    total = sum(weights)
    out: List[Word] = []
    t = cap.start
    for tok, w in zip(tokens, weights):
        d = dur * w / total
        out.append(Word(start=t, end=t + d, text=tok))
        t += d
    return out


def words_for(cap: Caption) -> List[Word]:
    """자막 글자와 1:1로 맞는 단어 목록 (사람이 글자를 고쳐도 타이밍 유지).

    - 단어 수가 같으면(오타·띄어쓰기 일부 수정) 원래 타이밍에 새 글자를 얹는다.
    - 단어 수가 달라졌으면 글자 수 비율로 다시 나눈다.
    """
    tokens = tokens_of(cap.text)
    if cap.words and len(cap.words) == len(tokens):
        # 사람이 자막 시작/끝 시간을 조절했으면 단어 타이밍도 그 범위 안으로 맞춘다
        out = []
        for w, tok in zip(cap.words, tokens):
            s = min(max(w.start, cap.start), cap.end)
            e = min(max(w.end, s), cap.end)
            out.append(Word(s, e, tok, w.prob))
        return out
    return estimate_words(cap)


def auto_emphasis(captions: List[Caption], keywords: Optional[Set[str]] = None) -> None:
    """숫자·핵심 단어에 '포인트색' 강조를 자동으로 붙인다 (사람이 나중에 바꿀 수 있음).

    이미 강조가 지정된 자막(emph 가 None 이 아님)은 건드리지 않는다 — {} 는 "사람이 전부 끔"이다.
    """
    kw = {k.strip() for k in (keywords or set()) if len(k.strip()) >= 2}
    for cap in captions:
        if cap.emph is not None:
            continue
        toks = tokens_of(cap.text)
        # 우선순위: 빨강(부정·경고) > 숫자 > 가격말 > 제품명·핵심어 > 감정어(크게). 문장당 최대 2개.
        scored: List[tuple] = []
        for i, tok in enumerate(toks):
            bare = _PUNCT_TAIL.sub("", tok)
            if _NEGATIVE.search(bare):
                scored.append((0, i, "red"))
            elif _NUMERIC.search(bare):
                scored.append((1, i, "color"))
            elif _PRICE_WORD.search(bare):
                scored.append((2, i, "color"))
            elif any(k in bare for k in kw):
                scored.append((3, i, "color"))
            elif _EMOTION.search(bare):
                scored.append((4, i, "big"))
        emph: Dict[int, str] = {i: kind for _, i, kind in sorted(scored)[:2]}
        cap.emph = emph


@dataclass
class Phrase:
    words: List[Word]
    start: float
    end: float
    emph: Dict[int, str]
    breaks: Set[int]
    pos: Optional[str]
    align: Optional[str]
    scale: float = 1.0   # 이 문장만의 글자 크기 배율 (확대 자막)
    dy: float = 0.0      # 이 문장만의 높이 조절 (화면 높이 %, +면 위로)


def make_phrases(captions: List[Caption], max_chars: int, max_lines: int = MAX_LINES) -> List[Phrase]:
    """자막을 화면에 띄울 단위로 만든다 — 한 줄 max_chars(≤14)자, 한 화면 max_lines(2)줄.

    - 사람이 줄바꿈(Enter)을 넣은 자막 → 그 모양 그대로 (줄이 길어도 사람 뜻을 존중)
    - 그 밖엔 wrap_ko: 어절 경계·조사 보호·고른 줄 길이
    - 2줄을 넘으면 글자를 줄이지 않고 줄 단위로 다음 화면으로 넘긴다 (단어 타이밍 그대로)
    """
    line_len = min(max_chars, MAX_LINE_CHARS)
    phrases: List[Phrase] = []
    for cap in captions:
        words = words_for(cap)
        if not words:
            continue
        emph = dict(cap.emph or {})
        text = cap.text.strip()
        shrink = min(4.0, max(0.4, float(cap.size) / 100)) if cap.size else 1.0
        if "\n" not in text:
            text = "\n".join(wrap_ko(text, line_len if shrink == 1.0 else max(3, int(line_len / shrink))))
        lines = [ln.split() for ln in text.split("\n") if ln.strip()]
        # 줄 → 단어 번호 범위
        groups: List[List[int]] = []
        k = 0
        for ln in lines:
            groups.append(list(range(k, min(k + len(ln), len(words)))))
            k += len(ln)
        groups = [g for g in groups if g]
        # max_lines 줄씩 한 화면 (보통은 한 화면에 다 들어감)
        for si in range(0, len(groups), max_lines):
            screen = groups[si:si + max_lines]
            idx = [i for g in screen for i in g]
            ws = [words[i] for i in idx]
            local = {i - idx[0]: v for i, v in emph.items() if i in idx}
            br, acc = set(), 0
            for g in screen[:-1]:
                acc += len(g)
                br.add(acc - 1)
            phrases.append(Phrase(ws, ws[0].start, ws[-1].end, local, br, cap.pos, cap.align, shrink, float(cap.dy or 0)))

    # 표시 시간: 다음 구절 시작 전까지(최대 0.6초 여유), 너무 짧으면 늘림
    for i, ph in enumerate(phrases):
        nxt = phrases[i + 1].start if i + 1 < len(phrases) else ph.end + 0.6
        ph.end = max(ph.end, min(nxt, ph.end + 0.6))
        if ph.end - ph.start < 0.35:
            ph.end = ph.start + 0.35 if nxt <= ph.start + 0.35 else ph.start + 0.35
    return phrases


# ───────────────────────────── ASS 생성 ─────────────────────────────


@dataclass
class Layout:
    """화면 전체 자막 배치 기본값 (자막마다 따로 지정하면 그게 우선)."""

    pos: str = "bottom"       # bottom / middle / top
    align: str = "center"     # left / center / right
    scale: int = 100          # 글자 크기 (%)
    offset: float = 0.0       # 위아래 미세조정 (화면 높이 %, +면 위로)
    anim: str = "auto"        # 단어 애니메이션 (auto = 프리셋 기본)

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "Layout":
        d = d or {}
        return cls(
            pos=d.get("pos") if d.get("pos") in POSITIONS else "bottom",
            align=d.get("align") if d.get("align") in ALIGNS else "center",
            scale=int(d.get("scale") or 100),
            offset=float(d.get("offset") or 0.0),
            anim=d.get("anim") if d.get("anim") in ANIMS else "auto",
        )


def _render_text(
    ph: Phrase,
    st: SubStyle,
    active: Optional[int],
    *,
    mode: str = "main",  # main / glow / marker
    outline: float = 0.0,
    anim: str = "pop",
) -> str:
    """구절 → ASS 텍스트. 지금 말하는 단어·강조 단어에 태그를 붙인다.

    anim: pop(말하는 단어 톡 커짐) / bounce(커졌다 돌아옴) / typing(아직 안 말한 단어는 숨김)
          / sweep(말한 단어들이 차례로 물듦) / none(단어 애니메이션 없음)
    """
    base = _c(st.text)
    accent = st.keyword or MARKER_COLOR
    parts: List[str] = []
    for i, w in enumerate(ph.words):
        text = w.text
        if st.strip_punct:
            text = _PUNCT_TAIL.sub("", text) or text
        text = _esc(text)
        kind = ph.emph.get(i)
        is_active = active is not None and i == active and bool(st.active) and anim != "none"
        swept = anim == "sweep" and active is not None and i < active and bool(st.active)
        hidden = anim == "typing" and active is not None and i > active

        # 크기 태그는 모든 레이어가 똑같이 써야 형광펜 박스와 글자가 정확히 겹친다.
        scale = BIG_SCALE if kind == "big" else 100
        target = scale
        if is_active and anim in ("pop", "bounce", "typing", "sweep") and st.active_scale != 100:
            target = int(scale * st.active_scale / 100)
        size_tag = f"\\fscx{scale}\\fscy{scale}"
        if target != scale:
            if anim == "bounce":
                size_tag += f"\\t(0,70,\\fscx{target}\\fscy{target})\\t(70,170,\\fscx{scale}\\fscy{scale})"
            else:
                size_tag += f"\\t(0,90,\\fscx{target}\\fscy{target})"
        if hidden:
            size_tag += "\\alpha&HFF&" + ("\\1a&H98&" if st.box and mode == "main" else "")   # 상자형은 빈 상자로 보이지 않게 흐리게 미리 보인다
        reset = "\\fscx100\\fscy100" + ("\\alpha&H00&" if hidden else "")

        if mode == "glow":
            parts.append(f"{{{size_tag}}}{text}{{{reset}}}")
            continue
        if mode == "marker":
            if kind == "marker" and not st.box:
                parts.append(f"{{{size_tag}\\3a&H00&}}{text}{{{reset}\\3a&HFF&}}")
            else:
                parts.append(f"{{{size_tag}}}{text}{{{reset}}}")
            continue

        color = None
        extra = ""
        undo = ""
        if kind == "color" or kind == "big":
            color = accent
        elif kind == "red":
            color = RED_COLOR
        elif kind == "marker":
            if st.box:
                color = MARKER_COLOR
            else:
                color = "#111111"
                extra, undo = "\\bord0\\shad0", f"\\bord{outline:.1f}\\shad{st.shadow:.2f}"
        if is_active or swept:
            color = "#111111" if kind == "marker" and not st.box else st.active
        tags = size_tag + (f"\\c{_c(color)}" if color else "") + extra
        parts.append(f"{{{tags}}}{text}{{{reset}\\c{base}{undo}}}")

    out = ""
    for i, p in enumerate(parts):
        out += p
        if i < len(parts) - 1:
            out += "\\N" if i in ph.breaks else " "
    return out


def _an(pos: str, align: str) -> int:
    row = {"bottom": 0, "middle": 3, "top": 6}[pos]
    col = {"left": 1, "center": 2, "right": 3}[align]
    return row + col


def build_ass(
    captions: List[Caption],
    style_key: Optional[str],
    width: int,
    height: int,
    *,
    keywords: Optional[Set[str]] = None,
    layout: Optional[Layout] = None,
    auto_emph: bool = False,
) -> str:
    """자막 → 완성된 ASS 문서 문자열."""
    lay = layout or Layout()
    st = resolve_font(get_style(style_key))
    anim = lay.anim if lay.anim in ANIMS and lay.anim != "auto" else st.anim
    if anim != "none" and not st.active:
        # 프리셋엔 말하는 단어 색이 없지만 애니메이션을 켰다 → 포인트색으로
        st = replace(st, active=st.keyword or MARKER_COLOR)
    if anim in ("pop", "bounce") and st.active_scale == 100:
        st = replace(st, active_scale=108)  # 팝업·바운스는 크기 변화가 본체
    if anim == "typing":
        st = replace(st, pop_in=False)  # 줄 전체 알파 애니메이션과 단어 숨김이 겹치지 않게
    vertical = height > width
    fs = int(round((width * st.size_v) if vertical else (height * st.size)) * lay.scale / 100)
    max_chars = st.max_chars_v if vertical else st.max_chars
    if lay.scale != 100:
        max_chars = max(5, int(max_chars * 100 / lay.scale))
    margin_v = int(round(height * (st.pos_v if vertical else st.pos)))
    margin_lr = max(20, int(width * 0.06))
    outline = max(0.0, fs * st.outline)
    shadow = max(0.0, fs * st.shadow)
    st = replace(st, shadow=shadow)  # _render_text 가 복원할 때 쓰는 실제 픽셀값
    spacing = fs * st.spacing

    # 자동 강조(숫자·AI 키워드)는 사람이 아무 강조도 안 건드린 자막에만
    caps = [replace(c) for c in captions]
    if auto_emph:
        auto_emphasis(caps, keywords)

    if st.box:
        # BorderStyle 4 = 줄 전체를 하나의 박스로 (단어별 색 바꿔도 박스가 안 끊김)
        border_style = 4
        outline_col = ass_color(st.box_color, 0xFF)  # 글자 테두리는 숨기고 박스만
        back_col = ass_color(st.box_color, st.box_alpha)
    else:
        border_style = 1
        outline_col = ass_color(st.outline_color, st.outline_alpha)
        back_col = ass_color(st.shadow_color, st.shadow_alpha)

    bold = -1 if st.bold else 0
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: TV.709\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
        "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Main,{st.font},{fs},{ass_color(st.text)},{ass_color(st.text)},{outline_col},"
        f"{back_col},{bold},0,0,0,100,100,{spacing:.1f},0,{border_style},"
        f"{outline:.1f},{shadow:.1f},2,{margin_lr},{margin_lr},{margin_v},1\n"
        # 형광펜: 글자는 투명, 단어 뒤 박스만 노랗게 (강조 단어만 \3a 로 보이게)
        f"Style: Marker,{st.font},{fs},{ass_color('#000000', 0xFF)},{ass_color('#000000', 0xFF)},"
        f"{ass_color(MARKER_COLOR, 0xFF)},{ass_color('#000000', 0xFF)},{bold},0,0,0,100,100,"
        f"{spacing:.1f},0,3,{fs * 0.14:.1f},0,2,{margin_lr},{margin_lr},{margin_v},1\n"
    )
    if st.glow:
        header += (
            f"Style: Glow,{st.font},{fs},{ass_color(st.glow, 0xFF)},{ass_color(st.glow, 0xFF)},"
            f"{ass_color(st.glow, 0x30)},{ass_color(st.glow, 0xFF)},{bold},0,0,0,"
            f"100,100,{spacing:.1f},0,1,{fs * 0.16:.1f},0,2,{margin_lr},{margin_lr},{margin_v},1\n"
        )
    header += (
        "\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    rise = max(6, int(fs * 0.18))
    off = int(height * lay.offset / 100)
    lines: List[str] = [header]
    # 한 줄 글자 수 = 화면 폭(여백 제외) ÷ 글자 크기 → 4:3·세로 영상에서도 글자가 화면 밖으로 안 넘침
    fit_chars = max(6, int(width * 0.86 / (fs * 1.0)))
    for ph in make_phrases(caps, min(max_chars, fit_chars), MAX_LINES):
        pos = ph.pos if ph.pos in POSITIONS else lay.pos
        align = ph.align if ph.align in ALIGNS else lay.align
        an = _an(pos, align)
        x = {"left": margin_lr, "center": width // 2, "right": width - margin_lr}[align]
        y = {
            "bottom": height - margin_v,
            "middle": height // 2,
            "top": int(height * 0.08) if not vertical else int(height * 0.16),
        }[pos] - off - int(height * ph.dy / 100)
        # 글자가 화면 밖으로 나가지 않게 가둔다
        k = ph.scale
        pfs, ol = fs * k, outline * k
        th, edge = (len(ph.breaks) + 1) * pfs * 1.15, int(height * 0.012)
        lo = {"bottom": th, "middle": th / 2, "top": 0}[pos] + edge
        hi = height - {"bottom": 0, "middle": th / 2, "top": th}[pos] - edge
        y = int(min(max(y, lo), hi)) if lo < hi else int((lo + hi) / 2)

        if st.active and anim != "none":
            segs = []
            for i, w in enumerate(ph.words):
                s = ph.start if i == 0 else w.start
                e = ph.words[i + 1].start if i + 1 < len(ph.words) else ph.end
                if e - s >= 0.02:
                    segs.append((s, e, i))
            if not segs:
                segs = [(ph.start, ph.end, None)]
        else:
            segs = [(ph.start, ph.end, None)]

        has_marker = any(v == "marker" for v in ph.emph.values()) and not st.box
        for si, (s, e, active) in enumerate(segs):
            first = si == 0
            last = si == len(segs) - 1
            lead = f"\\an{an}"
            if k != 1.0:
                lead += f"\\fs{int(pfs)}\\bord{ol:.1f}"
            if st.pop_in and first:
                lead += f"\\move({x},{y + rise},{x},{y},0,120)\\alpha&HFF&\\t(0,90,\\alpha&H00&)"
            else:
                lead += f"\\pos({x},{y})"
            if st.fade_ms and (first or last):
                lead += f"\\fad({st.fade_ms if first else 0},{st.fade_ms if last else 0})"
            if st.blur:
                lead += f"\\blur{max(1.0, fs * st.blur):.1f}"
            body = _render_text(ph, st, active, outline=ol, anim=anim)
            lines.append(f"Dialogue: 2,{_t(s)},{_t(e)},Main,,0,0,0,,{{{lead}}}{body}\n")
            if has_marker:
                mlead = lead.replace(f"\\bord{ol:.1f}", f"\\bord{pfs * 0.14:.1f}").replace("\\alpha&HFF&\\t(0,90,\\alpha&H00&)", "")
                mbody = _render_text(ph, st, active, mode="marker", anim=anim)
                lines.append(
                    f"Dialogue: 1,{_t(s)},{_t(e)},Marker,,0,0,0,,{{{mlead}\\3a&HFF&}}{mbody}\n"
                )
            if st.glow:
                glead = lead.replace(f"\\bord{ol:.1f}", f"\\bord{pfs * 0.16:.1f}")
                gbody = _render_text(ph, st, active, mode="glow", anim=anim)
                lines.append(
                    f"Dialogue: 0,{_t(s)},{_t(e)},Glow,,0,0,0,,{{{glead}\\blur{max(4, fs // 9)}}}{gbody}\n"
                )
    return "".join(lines)


def write_styled_ass(
    captions: List[Caption],
    out_path: Path,
    style_key: Optional[str],
    width: int,
    height: int,
    *,
    keywords: Optional[Set[str]] = None,
    layout: Optional[Layout] = None,
    auto_emph: bool = False,
) -> Path:
    out_path.write_text(
        build_ass(captions, style_key, width, height, keywords=keywords, layout=layout, auto_emph=auto_emph),
        encoding="utf-8",
    )
    return out_path


def sample_captions(text: str = "아크로 슬림 실링팬 소음은 단 24dB 입니다") -> List[Caption]:
    """미리보기용 예시 자막 (단어가 차례로 강조되도록 3초짜리)."""
    cap = Caption(start=0.0, end=3.0, text=text)
    cap.words = estimate_words(cap)
    return [cap]
