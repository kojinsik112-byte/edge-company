"""사람이 직접 넣는 것들 — 글자·사진·줌·효과음 (엣지 스튜디오 2.4).

item 한 개 = dict. 시간은 '편집본 초'(서버가 받는 순간 기준), 위치는 모두 화면 비율(%):
  공통   id, kind(text/image/zoom/sfx), at, dur, x(왼쪽→오른쪽 %), y(바닥→위 %), sfx(같이 울릴 효과음), sfx_db
  text   text, preset, font, color, size(%), sx·sy(가로·세로 늘리기 %), rot, fx
  image  path, w(화면 폭 %), h(화면 높이 % · 없으면 사진 비율 유지), full(전체 화면), fx, round, shadow, opacity
  zoom   type(push/pull/punch/surprise/shake/pulse/flash/mono/lines), strength(%), x·y = 다가갈 지점
  sfx    name

화면 상태 계산(zoom_state·image_state)은 편집실 미리보기(studio2/app/src/fx.ts)와 **같은 수식**이다.
한쪽을 고치면 다른 쪽도 고칠 것 — tests/test_fx.py 가 두 구현의 값을 맞대어 본다.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

KINDS = ("text", "image", "zoom", "sfx")
ZOOMS: Dict[str, Tuple[str, str]] = {
    "punch": ("툭 확대", "말에 힘을 줄 때 빠르게 다가가요"),
    "push": ("천천히 다가가기", "집중시킬 때 서서히 다가가요"),
    "pull": ("멀어지기", "가까이서 시작해 전체를 보여줘요"),
    "surprise": ("놀람", "쿵·쿵·쿵 세 번 다가가며 흔들려요"),
    "shake": ("흔들림", "충격·당황한 순간"),
    "pulse": ("두근두근", "박자에 맞춰 커졌다 작아져요"),
    "lines": ("집중선", "만화처럼 가운데로 모이는 선"),
    "flash": ("번쩍", "하얗게 번쩍이며 전환"),
    "mono": ("흑백", "그 순간만 흑백으로"),
}
IMAGE_FX = {"pop": "톡 나타나기", "fade": "부드럽게", "slide": "옆에서 밀려오기", "up": "아래에서 올라오기", "zoom": "천천히 커지기", "none": "바로"}


def _f(d: Dict, k: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(d.get(k, default) if d.get(k) is not None else default)
    except (TypeError, ValueError):
        v = default
    if not math.isfinite(v):
        v = default
    return min(hi, max(lo, v))


def clean_item(d: Any) -> Optional[Dict[str, Any]]:
    """화면에서 온 값을 안전한 범위로. 못 쓰는 항목이면 None."""
    if not isinstance(d, dict) or d.get("kind") not in KINDS:
        return None
    k = d["kind"]
    o: Dict[str, Any] = {
        "id": str(d.get("id") or "")[:40], "kind": k,
        "at": _f(d, "at", 0, 0, 1e6), "dur": _f(d, "dur", 2.0, 0.1, 3600),
        "x": _f(d, "x", 50, 0, 100), "y": _f(d, "y", 50, 0, 100),
        "sfx": str(d.get("sfx") or "")[:120] or None, "sfx_db": _f(d, "sfx_db", 0, -20, 12),
    }
    if k == "text":
        text = str(d.get("text") or "").replace("\r", "").strip()[:300]
        if not text:
            return None
        o.update(text=text, preset=str(d.get("preset") or "impact"), font=str(d.get("font") or ""), color=str(d.get("color") or ""),
                 size=_f(d, "size", 100, 20, 500), sx=_f(d, "sx", 100, 30, 300), sy=_f(d, "sy", 100, 30, 300),
                 rot=_f(d, "rot", 0, -180, 180), fx=str(d.get("fx") or "pop"))
    elif k == "image":
        if not d.get("path"):
            return None
        o.update(path=str(d["path"]), w=_f(d, "w", 50, 3, 200), h=_f(d, "h", 0, 0, 200) or None, full=bool(d.get("full")),
                 fx=d.get("fx") if d.get("fx") in IMAGE_FX else "pop", round=_f(d, "round", 0, 0, 50),
                 shadow=bool(d.get("shadow")), opacity=_f(d, "opacity", 100, 5, 100))
    elif k == "zoom":
        o.update(type=d.get("type") if d.get("type") in ZOOMS else "punch", strength=_f(d, "strength", 130, 100, 300))
    else:
        if not d.get("name"):
            return None
        o.update(name=str(d["name"])[:120])
    return o


def clean_items(items: Any) -> List[Dict[str, Any]]:
    return sorted((c for c in (clean_item(i) for i in (items or [])) if c), key=lambda i: i["at"])


def of_kind(items: Sequence[Dict], kind: str) -> List[Dict]:
    return [i for i in items if i["kind"] == kind]


def scale_items(items: Sequence[Dict], speed: float) -> List[Dict]:
    """속도 조절 — 시각과 길이를 같은 비율로."""
    k = 1.0 / speed
    return [{**i, "at": i["at"] * k, "dur": i["dur"] * k} for i in items]


def shift_items(items: Sequence[Dict], start: float, end: float) -> List[Dict]:
    """[start, end] 구간만 잘라낸 숏츠용 — 걸친 항목은 앞을 잘라 시간을 옮긴다."""
    out = []
    for i in items:
        if i["at"] + i["dur"] <= start or i["at"] >= end:
            continue
        cut = max(0.0, start - i["at"])
        out.append({**i, "at": max(0.0, i["at"] - start), "dur": min(i["at"] + i["dur"], end) - max(i["at"], start),
                    "sfx": None if cut > 0 else i.get("sfx")})
        if i["kind"] == "sfx" and cut > 0:
            out.pop()
    return out


def cues_of(items: Sequence[Dict]) -> List[Tuple[float, str, float]]:
    """(시각, 효과음 이름, dB) — 사람이 놓은 효과음은 밀도 한도와 상관없이 그대로 울린다."""
    out = []
    for i in items:
        name = i.get("name") if i["kind"] == "sfx" else i.get("sfx")
        if name:
            out.append((float(i["at"]), str(name), float(i.get("sfx_db") or 0)))
    return out


# ───────────────────────────── 화면 상태 (fx.ts 와 같은 수식) ─────────────────────────────


def _clip(v: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if v < a else b if v > b else v


def smooth(u: float) -> float:
    u = _clip(u)
    return u * u * (3 - 2 * u)


def out3(u: float) -> float:
    u = _clip(u)
    return 1 - (1 - u) ** 3


def zoom_state(zooms: Sequence[Dict], t: float) -> Optional[Dict[str, float]]:
    """t 시각의 화면 상태 {z, fx, fy, dx, dy, flash, mono, lines}. 아무 효과도 없으면 None.

    z=확대 배율, fx·fy=고정점(0~1, 위→아래), dx·dy=흔들림(화면 폭 비율).
    """
    best = None
    z, fx, fy, dx, dy, flash, mono, lines = 1.0, 0.5, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0
    for it in zooms:
        u, d = t - it["at"], it["dur"]
        if u < 0 or u >= d:
            continue
        best = it
        k = it["strength"] / 100.0 - 1.0
        kind = it["type"]
        zi = 1.0
        if kind == "punch":
            zi = 1 + k * min(out3(u / 0.16), smooth((d - u) / 0.26))
        elif kind == "push":
            tail = min(0.35, d * 0.25)
            zi = 1 + k * min(smooth(u / max(0.1, d - tail)), smooth((d - u) / tail))
        elif kind == "pull":
            zi = 1 + k * (1 - smooth(u / d))
        elif kind == "surprise":
            step = 0.34 * out3(u / 0.09) + 0.33 * out3((u - 0.2) / 0.09) + 0.33 * out3((u - 0.4) / 0.09)
            zi = 1 + k * min(step, smooth((d - u) / 0.2))
            a = 0.012 * max(0.0, 1 - u / 0.9)
            dx += a * math.sin(u * 71.0)
            dy += a * math.cos(u * 59.0)
        elif kind == "shake":
            zi = 1.05
            a = 0.018 * (it["strength"] / 130.0) * (1 - u / d)
            dx += a * math.sin(u * 67.0)
            dy += a * math.cos(u * 53.0)
        elif kind == "pulse":
            p = (u * 2.0) % 1.0
            zi = 1 + k * 0.5 * (1 - out3(p)) * smooth((d - u) / 0.15)
        elif kind == "flash":
            flash = max(flash, (1 - u / d) ** 2)
        elif kind == "mono":
            mono = max(mono, min(smooth(u / 0.12), smooth((d - u) / 0.12)))
        elif kind == "lines":
            zi = 1 + k * 0.5 * min(out3(u / 0.12), smooth((d - u) / 0.15))
            lines = max(lines, min(out3(u / 0.08), smooth((d - u) / 0.12)))
        if zi > z:
            z, fx, fy = zi, it["x"] / 100.0, 1 - it["y"] / 100.0
    if best is None:
        return None
    return {"z": z, "fx": fx, "fy": fy, "dx": dx, "dy": dy, "flash": flash, "mono": mono, "lines": lines}


def zoom_matrix(st: Dict[str, float], w: float, h: float) -> Tuple[float, float, float]:
    """(배율, 가로 이동, 세로 이동) — 고정점 기준 확대 + 흔들림. 화면 밖 빈 곳이 보이지 않게 가둔다."""
    z = max(1.0, st["z"])
    tx = _clip(st["fx"] * w * (1 - z) + st["dx"] * w, w * (1 - z), 0.0)
    ty = _clip(st["fy"] * h * (1 - z) + st["dy"] * w, h * (1 - z), 0.0)
    return z, tx, ty


def image_state(it: Dict, t: float) -> Optional[Dict[str, float]]:
    """t 시각의 사진 상태 {s(배율), a(투명도), ox, oy(화면 비율 이동)}. 안 보이면 None."""
    u, d = t - it["at"], it["dur"]
    if u < 0 or u >= d:
        return None
    s, a, ox, oy = 1.0, 1.0, 0.0, 0.0
    end = smooth((d - u) / min(0.22, d * 0.3))
    fx = it["fx"]
    if fx == "pop":
        p = _clip(u / 0.3)
        c = 1.70158
        s = max(0.0, 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2) if p < 1 else 1.0
        a = min(1.0, u / 0.1) * end
    elif fx == "fade":
        a = min(smooth(u / 0.35), end)
    elif fx == "slide":
        ox = -0.35 * (1 - out3(u / 0.35))
        a = min(smooth(u / 0.2), end)
    elif fx == "up":
        oy = 0.25 * (1 - out3(u / 0.35))
        a = min(smooth(u / 0.2), end)
    elif fx == "zoom":
        s = 1 + 0.1 * (u / d)
        a = min(smooth(u / 0.25), end)
    return {"s": s, "a": _clip(a) * it["opacity"] / 100.0, "ox": ox, "oy": oy}


def auto_zooms(captions, strength: float = 1.10) -> List[Dict]:
    """'강조 순간 확대' — 자막 강조·문장별 줌 지정을 줌 항목으로 (예전 ffmpeg scale 줌은 정수 픽셀이라 떨려서 대체)."""
    from .zoom import zoom_windows

    return [{"id": f"auto{n}", "kind": "zoom", "type": "punch", "at": a, "dur": b - a, "x": 50.0, "y": 58.0,
             "strength": strength * 100, "sfx": None, "sfx_db": 0} for n, (a, b) in enumerate(zoom_windows(captions))]


# ───────────────────────────── 집중선 그림 ─────────────────────────────

LINE_FRAMES = 3
LINE_FPS = 12.0


def lines_png(idx: int, w: int, h: int):
    """집중선 한 장 (BGRA uint8). 미리보기와 완성본이 같은 그림을 쓴다."""
    import cv2
    import numpy as np

    rng = np.random.default_rng(100 + idx)
    ss = 2
    W, H = w * ss, h * ss
    m = np.zeros((H, W), np.uint8)
    cx, cy, R = W / 2, H / 2, math.hypot(W, H) / 2
    n = 96
    for i in range(n):
        ang = (i + float(rng.uniform(-0.35, 0.35))) / n * 2 * math.pi
        r0 = float(rng.uniform(0.62, 0.86))
        # 화면 모양(타원)에 맞춰 안쪽이 비도록
        ix, iy = cx + math.cos(ang) * r0 * W / 2 * 1.12, cy + math.sin(ang) * r0 * H / 2 * 1.12
        hw = float(rng.uniform(0.004, 0.017))
        p1 = (cx + math.cos(ang - hw) * R * 1.1, cy + math.sin(ang - hw) * R * 1.1)
        p2 = (cx + math.cos(ang + hw) * R * 1.1, cy + math.sin(ang + hw) * R * 1.1)
        cv2.fillConvexPoly(m, np.array([(ix, iy), p1, p2], np.int32), 255, cv2.LINE_AA)
    m = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)
    out = np.zeros((h, w, 4), np.uint8)
    out[..., 3] = m
    out[..., :3] = 16
    return out


def import_image(data: bytes, dst_dir: Path, name: str) -> Path:
    """사진을 프로젝트 폴더로 복사 — 휴대폰 회전 정보를 반영하고, 투명 배경은 PNG 로 유지한다."""
    import io
    import re
    import time

    from PIL import Image, ImageOps

    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im)
    alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
    im = im.convert("RGBA" if alpha else "RGB")
    if max(im.size) > 4096:
        im.thumbnail((4096, 4096), Image.LANCZOS)
    dst_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w가-힣-]+", "_", Path(name).stem)[:40] or "사진"
    out = dst_dir / f"{stem}_{int(time.time() * 1000) % 100000000}{'.png' if alpha else '.jpg'}"
    im.save(out, **({} if alpha else {"quality": 96, "subsampling": 0}))
    return out
