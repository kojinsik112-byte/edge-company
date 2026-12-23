"""브랜드 키트 — 로고·포인트색·자막 스타일·명함(회사·전화·사이트)·오프닝/엔딩·기본 해시태그를 한 번 등록하면 모든 영상에 적용.

- 기본 2개(엣지컴퍼니 edge / 아크로 acro)는 코드에 있고, 사용자가 고치거나 새 브랜드를 만들면 DATA_DIR/brands.json 에 저장.
- 로고·인트로·아웃트로 파일은 DATA_DIR/brand/ 에 복사해 둔다 (원본을 옮겨도 깨지지 않게).
- 문구 기본값은 사실만 쓴다 (과장 표현 없음).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

FIELDS = ("name", "chip", "accent", "style", "logo", "company", "phone", "site", "message", "tags",
          "intro", "outro", "card_theme", "wm_on", "wm_pos", "wm_size", "card_opening", "card_ending")

DEFAULTS: Dict[str, Dict[str, Any]] = {
    "edge": {
        "name": "엣지컴퍼니", "chip": "엣지컴퍼니", "accent": "#F28C28", "style": "edge",
        "logo": "edge_logo_gold.png", "company": "엣지컴퍼니", "phone": "", "site": "", "message": "박람회에서 뵙겠습니다",
        "tags": ["엣지컴퍼니", "조명", "커튼", "입주"], "intro": "", "outro": "", "card_theme": "blur",
        "wm_on": True, "wm_pos": "top-right", "wm_size": 11, "card_opening": False, "card_ending": False,
        "note": "회사 채널 · 조명·커튼·입주 브이로그",
    },
    "acro": {
        "name": "아크로 ARCO", "chip": "ARCO", "accent": "#2F80ED", "style": "clean",
        "logo": "edge_logo_gold.png", "company": "아크로 (ARCO) · 엣지컴퍼니", "phone": "", "site": "", "message": "",
        "tags": ["아크로", "ARCO", "실링팬", "조명", "스위치"], "intro": "", "outro": "", "card_theme": "white",
        "wm_on": True, "wm_pos": "top-right", "wm_size": 11, "card_opening": False, "card_ending": False,
        "note": "제품 채널 · 실링팬·조명·스위치 (제품 영상은 실제 촬영본만)",
    },
}

_STORE: Optional[Path] = None
_ASSETS: Optional[Path] = None


def set_store(store: Path, assets_dir: Path) -> None:
    global _STORE, _ASSETS
    _STORE, _ASSETS = store, assets_dir


def _load() -> Dict[str, Any]:
    if _STORE and _STORE.exists():
        try:
            return json.loads(_STORE.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            pass
    return {"brands": {}, "order": []}


def _save(d: Dict[str, Any]) -> None:
    if _STORE:
        _STORE.parent.mkdir(parents=True, exist_ok=True)
        _STORE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _slug(name: str, taken: set) -> str:
    import re

    base = re.sub(r"[^a-z0-9]+", "", name.lower().encode("ascii", "ignore").decode()) or "brand"
    k, n = (base if base != "brand" else "brand1"), 2
    while k in taken or k in DEFAULTS:
        k, n = f"{base}{n}", n + 1
    return k


def keys() -> List[str]:
    """기본 브랜드 먼저, 그 뒤 사용자가 만든 순서대로."""
    d = _load()
    user = [k for k in d.get("order", []) if k in d.get("brands", {}) and k not in DEFAULTS]
    for k in d.get("brands", {}):
        if k not in DEFAULTS and k not in user:
            user.append(k)
    return list(DEFAULTS) + user


def get(key: str) -> Dict[str, Any]:
    """기본값 + 사용자 수정 합친 브랜드 한 벌 (없는 키는 edge)."""
    d = _load()
    user = d.get("brands", {}).get(key)
    if key in DEFAULTS:
        b = {**DEFAULTS[key], **(user or {})}
    elif user:
        b = {**DEFAULTS["edge"], "note": "", **user}
    else:
        b = dict(DEFAULTS["edge"])
        key = "edge"
    b["key"] = key
    b["builtin"] = key in DEFAULTS
    b["modified"] = bool(user)
    return b


def all_public() -> List[Dict[str, Any]]:
    return [get(k) for k in keys()]


def save(key: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    d = _load()
    cur = d.setdefault("brands", {}).setdefault(key, {})
    for f in FIELDS:
        if f in patch:
            v = patch[f]
            if f == "tags":
                v = [str(t).strip().lstrip("#") for t in (v if isinstance(v, list) else str(v).replace(",", " ").split()) if str(t).strip()]
            elif f in ("wm_on", "card_opening", "card_ending"):
                v = bool(v)
            elif f == "wm_size":
                v = float(v)
            else:
                v = str(v).strip()
            cur[f] = v
    _save(d)
    return get(key)


def create(name: str) -> Dict[str, Any]:
    d = _load()
    k = _slug(name, set(d.get("brands", {})))
    d.setdefault("brands", {})[k] = {"name": name.strip() or "새 브랜드", "chip": (name.strip() or "브랜드")[:12], "tags": [],
                                     "company": name.strip(), "message": "", "logo": "", "style": "clean", "accent": "#F28C28"}
    d.setdefault("order", []).append(k)
    _save(d)
    return get(k)


def delete(key: str) -> None:
    """사용자 브랜드는 지우고, 기본 브랜드는 기본값으로 되돌린다."""
    d = _load()
    d.get("brands", {}).pop(key, None)
    if key not in DEFAULTS and key in d.get("order", []):
        d["order"].remove(key)
    _save(d)


def asset_path(name: str, bundled: Path) -> Optional[Path]:
    """로고·인트로 파일 이름 → 실제 경로 (사용자 폴더 → 동봉 폴더 순)."""
    if not name:
        return None
    p = Path(name)
    if p.is_absolute() and p.exists():
        return p
    for base in (_ASSETS, bundled):
        if base and (base / p.name).exists():
            return base / p.name
    return None


def put_logo(key: str, src_bytes: bytes, ext: str) -> Dict[str, Any]:
    """로고 저장 + 어두운 배경용 흰색 버전 자동 생성 (<이름>_white.png)."""
    assert _ASSETS is not None
    _ASSETS.mkdir(parents=True, exist_ok=True)
    name = f"{key}_logo.png"
    dst = _ASSETS / name
    try:
        import io

        from PIL import Image

        im = Image.open(io.BytesIO(src_bytes)).convert("RGBA")
        im.save(dst)
        # 흰색 버전: 알파는 그대로, 색만 흰색 — 투명 PNG 로고일 때 깔끔. (불투명 사진형 로고면 밝기 기준으로 알파를 만든다)
        a = im.getchannel("A")
        if a.getextrema() == (255, 255):
            lum = im.convert("L")
            a = lum.point(lambda v: 255 - v)  # 어두운 획 = 불투명
        white = Image.new("RGBA", im.size, (255, 255, 255, 0))
        white.putalpha(a)
        white.save(_ASSETS / f"{key}_logo_white.png")
    except Exception:  # noqa: BLE001
        dst.write_bytes(src_bytes)
    return save(key, {"logo": name})


def put_clip(key: str, kind: str, src: Path) -> Dict[str, Any]:
    """인트로/아웃트로 영상 복사해 두고 등록."""
    assert _ASSETS is not None and kind in ("intro", "outro")
    _ASSETS.mkdir(parents=True, exist_ok=True)
    dst = _ASSETS / f"{key}_{kind}{src.suffix.lower()}"
    shutil.copy2(src, dst)
    return save(key, {kind: dst.name})
