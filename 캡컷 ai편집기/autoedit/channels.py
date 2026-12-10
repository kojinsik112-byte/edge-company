"""채널 프리셋 (엣지 스튜디오 2.0 · Phase 5).

채널을 고르면 자막 스타일·로고·썸네일 브랜드 칩·포인트색·기본 해시태그·명함 문구가 한 번에 맞춰진다.
둘 다 '엣지컴퍼니' 회사의 채널이며, 문구는 과장 표현 없이 사실만 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class Channel:
    key: str
    name: str                      # 화면 표시
    chip: str                      # 썸네일 브랜드 칩 글자
    style: str                     # 자막 스타일 키
    accent: str                    # 포인트색 (hex)
    logo: str                      # assets/brand 안 로고 파일명
    company: str                   # 명함/엔딩 카드 회사명
    tags: List[str] = field(default_factory=list)   # 기본 해시태그 (키워드 앞에 붙음)
    note: str = ""


CHANNELS: Dict[str, Channel] = {
    "edge": Channel(
        key="edge", name="엣지컴퍼니", chip="엣지컴퍼니", style="edge", accent="#F28C28",
        logo="edge_logo_gold.png", company="엣지컴퍼니",
        tags=["엣지컴퍼니", "조명", "커튼", "입주"],
        note="회사 채널 · 조명·커튼·입주 브이로그",
    ),
    "acro": Channel(
        key="acro", name="아크로 ARCO", chip="ARCO", style="edge", accent="#2F80ED",
        logo="edge_logo_gold.png", company="아크로 (ARCO) · 엣지컴퍼니",
        tags=["아크로", "ARCO", "실링팬", "조명", "스위치"],
        note="제품 채널 · 실링팬·조명·스위치 (제품 영상은 실제 촬영본만)",
    ),
}


def get(key: str) -> Channel:
    return CHANNELS.get(key or "edge", CHANNELS["edge"])


def public() -> List[dict]:
    return [{"key": c.key, "name": c.name, "chip": c.chip, "accent": c.accent, "tags": c.tags, "note": c.note}
            for c in CHANNELS.values()]
