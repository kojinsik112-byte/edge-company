"""채널 프리셋 (엣지 스튜디오 2.0 · Phase 5) → 이제 '브랜드 키트'(brands.py)가 실체.

채널을 고르면 자막 스타일·로고·썸네일 브랜드 칩·포인트색·기본 해시태그·명함 문구가 한 번에 맞춰진다.
기본 2개(엣지컴퍼니/아크로)는 그대로, 사용자가 화면에서 고치거나 새 브랜드를 만들 수 있다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from . import brands


@dataclass(frozen=True)
class Channel:
    key: str
    name: str                      # 화면 표시
    chip: str                      # 썸네일 브랜드 칩 글자
    style: str                     # 자막 스타일 키
    accent: str                    # 포인트색 (hex)
    logo: str                      # 로고 파일명 (DATA_DIR/brand 또는 동봉)
    company: str                   # 명함/엔딩 카드 회사명
    tags: List[str] = field(default_factory=list)   # 기본 해시태그 (키워드 앞에 붙음)
    note: str = ""
    phone: str = ""
    site: str = ""
    message: str = ""
    intro: str = ""
    outro: str = ""
    card_theme: str = "blur"
    wm_on: bool = True
    wm_pos: str = "top-right"
    wm_size: float = 11.0
    card_opening: bool = False
    card_ending: bool = False


def get(key: str) -> Channel:
    b = brands.get(key or "edge")
    return Channel(
        key=b["key"], name=b["name"], chip=b["chip"], style=b["style"], accent=b["accent"], logo=b.get("logo", ""),
        company=b.get("company", ""), tags=list(b.get("tags", [])), note=b.get("note", ""),
        phone=b.get("phone", ""), site=b.get("site", ""), message=b.get("message", ""),
        intro=b.get("intro", ""), outro=b.get("outro", ""), card_theme=b.get("card_theme", "blur"),
        wm_on=bool(b.get("wm_on", True)), wm_pos=b.get("wm_pos", "top-right"), wm_size=float(b.get("wm_size", 11)),
        card_opening=bool(b.get("card_opening", False)), card_ending=bool(b.get("card_ending", False)),
    )


def public() -> List[dict]:
    return brands.all_public()


CHANNELS: Dict[str, Channel] = {}  # 호환용 — 실제 목록은 brands.keys()
