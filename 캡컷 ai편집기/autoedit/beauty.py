"""인물 보정 · 조명 · 색감 (엣지 스튜디오 2.4).

원칙: **생김새는 바꾸지 않는다.** 얼굴형·눈 크기를 고치지 않고 피부결·피부톤·빛만 만진다. AI 로 얼굴을 새로 그리지 않는다.

- 얼굴: YuNet 으로 초당 10장 검출 → 같은 사람끼리 잇고 시간축으로 부드럽게(보정이 깜빡이지 않게).
- 피부: 얼굴 타원+목 안에서, 그 사람 피부색에 가까운 곳만 고른 부드러운 마스크. 눈·눈썹·입·머리카락은 빠진다.
- 피부결: 축소판에서 구한 '차이'만 원본 해상도에 더한다 → 모공·속눈썹 같은 가는 결은 원본 그대로 남아 뭉개져 보이지 않는다.
- 조명: 얼굴 둘레로 넓게 퍼지는 빛(링라이트), 배경 은은하게 어둡게.
- 색감: 밝기·대비·따뜻함·채도·선명도. 분위기 프리셋은 이 값들의 묶음이다.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .utils import logger

BEAUTY_KEYS = ("smooth", "white", "tone", "eyes", "sparkle")          # 0~100
LIGHT_KEYS = ("face", "spot")                              # 0~100
GRADE_KEYS = ("bright", "contrast", "warm", "sat", "sharp")  # -100~100 (sharp 0~100)
ALL_KEYS = BEAUTY_KEYS + LIGHT_KEYS + GRADE_KEYS

FACE_LOOKS: Dict[str, Tuple[str, Dict[str, float]]] = {
    "off": ("끄기", {}),
    "natural": ("자연스럽게", {"smooth": 35, "white": 22, "tone": 30, "eyes": 20, "sparkle": 30, "face": 25}),
    "bright": ("화사하게", {"smooth": 50, "white": 42, "tone": 45, "eyes": 35, "sparkle": 50, "face": 45}),
    "studio": ("스튜디오", {"smooth": 45, "white": 30, "tone": 45, "eyes": 40, "sparkle": 60, "face": 60, "spot": 35}),
}
GRADES: Dict[str, Tuple[str, Dict[str, float]]] = {
    "none": ("원본", {}),
    "clear": ("맑게", {"bright": 18, "contrast": 12, "warm": -6, "sat": 10, "sharp": 25}),
    "warm": ("따뜻하게", {"bright": 10, "contrast": 6, "warm": 32, "sat": 8, "sharp": 15}),
    "cool": ("시원하게", {"bright": 12, "contrast": 12, "warm": -32, "sat": 4, "sharp": 20}),
    "film": ("영화처럼", {"bright": -6, "contrast": 28, "warm": 14, "sat": -14, "sharp": 15}),
    "vivid": ("선명하게", {"bright": 6, "contrast": 24, "warm": 0, "sat": 30, "sharp": 40}),
    "mono": ("흑백", {"bright": 4, "contrast": 20, "warm": 0, "sat": -100, "sharp": 20}),
}
SCAN_FPS = 10.0
SCAN_SIDE = 720


def clean_look(d: Any) -> Dict[str, float]:
    out = {k: 0.0 for k in ALL_KEYS}
    for k in ALL_KEYS:
        try:
            v = float((d or {}).get(k) or 0)
        except (TypeError, ValueError, AttributeError):
            v = 0.0
        out[k] = min(100.0, max(-100.0 if k in ("bright", "contrast", "warm", "sat") else 0.0, v if math.isfinite(v) else 0.0))
    return out


def needs_face(look: Dict[str, float]) -> bool:
    return any(look[k] > 0 for k in BEAUTY_KEYS + LIGHT_KEYS)


def is_active(look: Dict[str, float]) -> bool:
    return any(abs(look[k]) > 0 for k in ALL_KEYS)


# ───────────────────────────── 얼굴 찾기 ─────────────────────────────


class Detector:
    """YuNet — (x, y, w, h, 눈·코·입 5점) 0~1 비율 14칸 + 점수."""

    def __init__(self):
        import cv2

        from .privacy import FACE_MODEL

        buf = np.frombuffer(FACE_MODEL.read_bytes(), np.uint8)
        self.det = cv2.FaceDetectorYN.create("onnx", buf, np.empty(0, np.uint8), (320, 320), 0.75, 0.3, 200)

    def __call__(self, bgr) -> List[np.ndarray]:
        h, w = bgr.shape[:2]
        self.det.setInputSize((w, h))
        _, faces = self.det.detect(bgr)
        out = []
        for f in (faces if faces is not None else []):
            if f[3] / h < 0.05 or f[2] < 14:
                continue
            v = np.array(f[:14], np.float32)
            v[0::2] /= w
            v[1::2] /= h
            out.append(v)
        return out


def skin_stat(bgr, v: np.ndarray) -> np.ndarray:
    """볼·코 둘레의 대표 피부색 (Y, Cr, Cb 중앙값)."""
    import cv2

    h, w = bgr.shape[:2]
    x0, x1 = int((v[0] + v[2] * 0.22) * w), int((v[0] + v[2] * 0.78) * w)
    y0, y1 = int((v[1] + v[3] * 0.42) * h), int((v[1] + v[3] * 0.72) * h)
    p = bgr[max(0, y0):max(1, y1), max(0, x0):max(1, x1)]
    if p.size < 30:
        return np.array([140, 152, 110], np.float32)
    return np.median(cv2.cvtColor(p, cv2.COLOR_BGR2YCrCb).reshape(-1, 3), axis=0).astype(np.float32)


class Track:
    def __init__(self):
        self.ts: List[float] = []
        self.vs: List[np.ndarray] = []
        self.skin: List[np.ndarray] = []

    def finish(self) -> "Track":
        """시간축 부드럽게 (가우시안 0.12초) — 상자가 떨려 보정이 일렁이는 것을 막는다."""
        t, v = np.array(self.ts, np.float64), np.array(self.vs, np.float64)
        k = np.exp(-((t[:, None] - t[None, :]) ** 2) / (2 * 0.12 ** 2)) if len(t) <= 4000 else None
        if k is not None:
            self.v = (k @ v) / k.sum(1, keepdims=True)
        else:  # 아주 긴 영상 — 메모리를 아끼려고 이동 평균
            ker = np.array([0.1, 0.24, 0.32, 0.24, 0.1])
            self.v = np.stack([np.convolve(np.pad(c, 2, mode="edge"), ker, "valid") for c in v.T], 1)
        self.t = t
        s = np.array(self.skin, np.float64)
        self.color = np.median(s, axis=0).astype(np.float32)
        return self

    def at(self, t: float) -> Optional[Tuple[np.ndarray, float]]:
        """(얼굴 14칸, 세기 0~1). 나타나고 사라질 때 0.3초에 걸쳐 스며든다."""
        if t < self.t[0] - 0.3 or t > self.t[-1] + 0.3:
            return None
        fade = min(1.0, (t - self.t[0] + 0.3) / 0.3, (self.t[-1] + 0.3 - t) / 0.3)
        i = int(np.searchsorted(self.t, t))
        if i <= 0:
            v = self.v[0]
        elif i >= len(self.t):
            v = self.v[-1]
        else:
            a = (t - self.t[i - 1]) / max(1e-6, self.t[i] - self.t[i - 1])
            v = self.v[i - 1] * (1 - a) + self.v[i] * a
        return v.astype(np.float32), max(0.0, float(fade))


def link(frames: Sequence[Tuple[float, List[np.ndarray], List[np.ndarray]]]) -> List[Track]:
    tracks: List[Track] = []
    live: List[Track] = []
    for t, vs, skins in frames:
        live = [k for k in live if t - k.ts[-1] <= 0.6]
        used = set()
        for v, sk in sorted(zip(vs, skins), key=lambda p: -p[0][2]):
            best, bd = None, 0.75
            for k in live:
                if id(k) in used:
                    continue
                o = k.vs[-1]
                d = math.hypot(v[0] + v[2] / 2 - o[0] - o[2] / 2, v[1] + v[3] / 2 - o[1] - o[3] / 2) / max(v[2], o[2], 1e-4)
                if d < bd:
                    best, bd = k, d
            if best is None:
                best = Track()
                tracks.append(best)
                live.append(best)
            used.add(id(best))
            best.ts.append(t)
            best.vs.append(v)
            best.skin.append(sk)
    return [k.finish() for k in tracks if len(k.ts) >= 4]


def scan(video: Path, store: Optional[Path] = None, *, light: Optional[Path] = None, partial=None) -> List[Track]:
    """영상 전체에서 얼굴을 찾아 잇는다. 같은 영상이면 저장해 둔 결과를 다시 쓴다.

    light = 같은 내용의 가벼운 영상(있으면 그쪽을 읽어 몇 배 빠르다), partial(찾은 데까지의 초, frames) = 편집실이 도중에도 쓰게.
    """
    import cv2  # noqa: F401

    from . import ffmpeg as ff
    from .privacy import _read_exact, _spawn_reader, scan_key

    key = scan_key(video)
    jp = store / "_beauty.json" if store else None
    if jp and jp.exists():
        try:
            d = json.loads(jp.read_text(encoding="utf-8"))
            if d.get("key") == key:
                out = []
                for k in d["tracks"]:
                    tr = Track()
                    tr.ts, tr.vs, tr.skin = k["t"], [np.array(v) for v in k["v"]], [np.array(k["skin"])]
                    out.append(tr.finish())
                return out
        except Exception:  # noqa: BLE001
            pass
    W, H = ff.probe_dimensions(video) or (1920, 1080)
    r = min(1.0, SCAN_SIDE / max(W, H))
    w, h = int(W * r) // 2 * 2, int(H * r) // 2 * 2
    det = Detector()
    proc, pipe = _spawn_reader(ff._with_hw_decode(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(light or video), "-vf", f"fps={SCAN_FPS},scale={w}:{h}:flags=area",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]))
    frames = []
    label = ff.PROGRESS_LABEL
    if not partial:                  # 편집실 배경 작업은 진행 표시(전역)를 건드리지 않는다
        ff.PROGRESS_LABEL = "얼굴 찾기"
    try:
        i = 0
        while True:
            buf = _read_exact(pipe, w * h * 3)
            if len(buf) < w * h * 3:
                break
            f = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            vs = det(f)
            frames.append((i / SCAN_FPS, vs, [skin_stat(f, v) for v in vs]))
            i += 1
            if partial:
                if i % 50 == 0:
                    partial(i / SCAN_FPS, frames)
            elif ff.PROGRESS_HOOK and i % 10 == 0:
                ff.PROGRESS_HOOK(i / SCAN_FPS)
    finally:
        if not partial:
            ff.PROGRESS_LABEL = label
        pipe.close()
        proc.wait()
    tracks = link(frames)
    logger.info("인물 보정: 얼굴 %d명 구간을 찾음", len(tracks))
    if jp:
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps({"key": key, "tracks": [
            {"t": k.ts, "v": [[round(float(x), 5) for x in v] for v in k.vs], "skin": [float(x) for x in k.color]} for k in tracks]}), encoding="utf-8")
    return tracks


def single(bgr) -> List[Track]:
    """사진 한 장(편집실 미리보기)용 트랙."""
    import cv2

    h, w = bgr.shape[:2]
    r = min(1.0, SCAN_SIDE / max(w, h))
    s = cv2.resize(bgr, (int(w * r), int(h * r)), interpolation=cv2.INTER_AREA) if r < 1 else bgr
    out = []
    for v in Detector()(s):
        k = Track()
        k.ts, k.vs, k.skin = [0.0], [v], [skin_stat(s, v)]
        out.append(k.finish())
    return out


# ───────────────────────────── 적용 ─────────────────────────────


STRIP = 96      # 4K 는 화면 전체를 한 번에 계산하면 메모리가 병목 — 띠로 나눠 캐시 안에서 끝낸다


def _strip(m, W: int, H: int, a: int, b: int):
    """작은 지도 m 을 (W, H) 로 키운 그림의 a~b 줄만."""
    import cv2

    kx, ky = m.shape[1] / W, m.shape[0] / H
    M = np.float64([[kx, 0, 0.5 * kx - 0.5], [0, ky, (a + 0.5) * ky - 0.5]])
    return cv2.warpAffine(m, M, (W, b - a), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def _soft_ellipse(xx, yy, cx, cy, rx, ry, edge=0.35):
    """안은 1, 가장자리 edge 폭으로 0 까지 부드럽게."""
    d = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
    u = np.clip((1 + edge / 2 - d) / edge, 0, 1)
    return u * u * (3 - 2 * u)


class Grader:
    """색감 — 채널별 표(LUT) + 채도 행렬 + 선명도."""

    def __init__(self, look: Dict[str, float]):
        b, c, w, s = (look[k] / 100 for k in ("bright", "contrast", "warm", "sat"))
        self.sharp = look["sharp"] / 100
        self.lut = self.mat = None
        if b or c or w:
            x = np.arange(256) / 255.0
            y = x ** (2 ** (-0.75 * b))
            sig = y + 0.55 * c * (y - 0.5) * 4 * y * (1 - y)   # 양 끝(검정·흰색)은 고정한 채 가운데만 세운다
            y = np.clip(sig, 0, 1)
            tab = np.stack([y * (1 - 0.10 * w), y * (1 + 0.01 * w), y * (1 + 0.08 * w)], 1)  # B, G, R
            if w:   # 흰색이 물들지 않게 가장 밝은 쪽은 원래대로
                keep = np.clip((x - 0.85) / 0.15, 0, 1)[:, None] ** 2
                tab = tab * (1 - keep * 0.7) + y[:, None] * keep * 0.7
            self.lut = (np.clip(tab, 0, 1) * 255 + 0.5).astype(np.uint8).reshape(1, 256, 3)
        if s:
            k = 1 + s * (0.6 if s > 0 else 1.0)
            lum = np.array([0.0722, 0.7152, 0.2126])
            self.mat = (np.eye(3) * k + np.outer(np.ones(3), lum) * (1 - k)).astype(np.float32)

    def __call__(self, bgr):
        import cv2

        if self.lut is not None:
            bgr = cv2.LUT(bgr, self.lut)
        if self.mat is not None:
            bgr = cv2.transform(bgr, self.mat)
        if self.sharp:
            sg = max(0.8, min(bgr.shape[:2]) / 1080 * 1.1)
            bl = cv2.GaussianBlur(bgr, (0, 0), sg)
            a = 0.9 * self.sharp
            bgr = cv2.addWeighted(bgr, 1 + a, bl, -a, 0)
        return bgr


class Retoucher:
    """얼굴 보정 + 얼굴 조명. __call__(frame, t) 는 frame(BGR uint8, 쓰기 가능)을 고쳐 돌려준다."""

    def __init__(self, look: Dict[str, float], tracks: Sequence[Track]):
        self.k = {n: look[n] / 100 for n in ALL_KEYS}
        self.tracks = tracks
        x = np.arange(256) / 255.0
        self.lit = (np.clip(1 - (1 - x) ** 1.75, 0, 1) * 255 + 0.5).astype(np.uint8)     # 빛을 비춘 상태
        self.dim = (np.clip(x ** 1.25 * 0.42, 0, 1) * 255 + 0.5).astype(np.uint8)        # 배경을 낮춘 상태

    def __call__(self, frame, t: float):
        live = []
        for tr in self.tracks:
            r = tr.at(t)
            if r and r[1] > 0.01:
                live.append((r[0], r[1], tr.color))
        if not live and not self.k["spot"]:
            return frame
        if any(self.k[n] for n in ("smooth", "white", "tone", "eyes")):
            for v, a, color in live:
                self._skin(frame, v, a, color)
        if self.k["face"] or self.k["spot"]:
            frame = self._light(frame, live)
        if self.k["sparkle"]:
            for v, a, _ in live:
                self._sparkle(frame, v, a)
        return frame

    def _sparkle(self, frame, v, a: float) -> None:
        """눈빛 — 눈동자에 원래 비친 빛을 살리고, 조명을 켠 것처럼 작은 빛점을 얹는다. 눈 크기·모양은 그대로.

        눈동자(어두운 곳)가 보일 때만 켜지므로 눈을 감으면 자연스럽게 사라진다.
        """
        import cv2

        H, W = frame.shape[:2]
        fw = v[2] * W
        if fw < 60:
            return
        k = self.k["sparkle"] * a
        rx, ry = fw * 0.12, fw * 0.085
        for ex, ey in ((v[4] * W, v[5] * H), (v[6] * W, v[7] * H)):
            x0, x1, y0, y1 = int(max(0, ex - rx)), int(min(W, ex + rx + 1)), int(max(0, ey - ry)), int(min(H, ey + ry + 1))
            if x1 - x0 < 8 or y1 - y0 < 6:
                continue
            roi = frame[y0:y1, x0:x1]
            s = roi.astype(np.float32)
            y = cv2.GaussianBlur(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), max(0.6, fw * 0.006))
            yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
            lo, hi = np.percentile(y, 4), np.percentile(y, 80)
            open_ = float(np.clip((hi - lo - 38) / 40, 0, 1))      # 눈을 감으면 어두운 눈동자가 없어 대비가 작다
            if open_ <= 0:
                continue
            near = np.exp(-(((xx - ex) / (rx * 0.62)) ** 2 + ((yy - ey) / (ry * 0.62)) ** 2))
            dark = np.clip((lo + (hi - lo) * 0.42 - y) / ((hi - lo) * 0.42), 0, 1) * near
            m = float(dark.sum())
            if m < 4:
                continue
            cx, cy = float((dark * xx).sum() / m), float((dark * yy).sum() / m)
            r = fw * 0.036                                         # 눈동자 반지름 (사람마다 거의 일정한 비율)
            iris = _soft_ellipse(xx, yy, cx, cy, r, r, 0.5) * np.clip(dark * 1.6, 0, 1)
            # 1) 눈동자 아래쪽이 은은하게 밝아지는 빛  2) 원래 비친 빛 증폭  3) 작은 빛점 두 개
            glow = iris * np.clip((yy - cy) / r * 0.7 + 0.45, 0, 1)
            fine = cv2.GaussianBlur(s, (0, 0), max(0.8, r * 0.45))
            high = np.clip(s - fine, 0, 60) * _soft_ellipse(xx, yy, cx, cy, r * 1.15, r * 1.15, 0.5)[..., None]
            d1 = np.exp(-(((xx - (cx - r * 0.34)) ** 2 + (yy - (cy - r * 0.38)) ** 2) / (2 * (r * 0.19) ** 2)))
            d2 = np.exp(-(((xx - (cx + r * 0.36)) ** 2 + (yy - (cy + r * 0.34)) ** 2) / (2 * (r * 0.11) ** 2))) * 0.45
            add = s * (glow * 0.55)[..., None] + high * 0.9
            out = s + add * k * open_
            w = (np.clip(d1 + d2, 0, 1) * min(1.0, 0.9 * k) * open_)[..., None]
            roi[:] = np.clip(out + (245 - out) * w + 0.5, 0, 255).astype(np.uint8)

    def _light(self, frame, live):
        import cv2

        H, W = frame.shape[:2]
        gh, gw = max(8, H // 24), max(8, W // 24)
        yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        yy, xx = (yy + 0.5) / gh * H, (xx + 0.5) / gw * W
        near = np.zeros((gh, gw), np.float32)
        wide = np.zeros((gh, gw), np.float32)
        amax = 0.0
        for v, a, _ in live:
            cx, cy, fw = (v[0] + v[2] / 2) * W, (v[1] + v[3] * 0.48) * H, max(v[2] * W, v[3] * H * 0.75)
            d2 = ((xx - cx) ** 2 + ((yy - cy) * 0.85) ** 2)
            near = np.maximum(near, a * np.exp(-d2 / (2 * (fw * 1.0) ** 2)))
            w2 = (xx - cx) ** 2 + ((yy - cy - v[3] * H * 0.35) * 0.8) ** 2          # 얼굴과 어깨까지만 밝게 남긴다
            wide = np.maximum(wide, a * np.exp(-w2 / (2 * (fw * 1.35) ** 2)))
            amax = max(amax, a)
        spot = None
        if self.k["spot"]:            # 얼굴이 없는 장면은 화면 가운데를 남기고 가장자리를 어둡게
            c2 = ((xx / W - 0.5) / 0.36) ** 2 + ((yy / H - 0.5) / 0.40) ** 2
            spot = np.clip((amax - wide + (1 - amax) * (1 - np.exp(-c2 / 2))) * self.k["spot"], 0, 1).astype(np.float32)
        lit = np.clip(near * self.k["face"] * 0.55, 0, 1).astype(np.float32) if self.k["face"] else None
        for a in range(0, H, STRIP):
            b = min(H, a + STRIP)
            part = frame[a:b]
            for m, lut in ((spot, self.dim), (lit, self.lit)):
                if m is None:
                    continue
                u = _strip(m, W, H, a, b)
                if u.max() > 0.002:
                    u = np.clip(u, 0, 1, out=u)
                    part[:] = cv2.blendLinear(cv2.LUT(part, lut), part, u, 1 - u)
        return frame

    def _skin(self, frame, v, a: float, color) -> None:
        import cv2

        H, W = frame.shape[:2]
        fx, fy, fw, fh = v[0] * W, v[1] * H, v[2] * W, v[3] * H
        x0, x1 = int(max(0, fx - fw * 0.45)), int(min(W, fx + fw * 1.45))
        y0, y1 = int(max(0, fy - fh * 0.35)), int(min(H, fy + fh * 1.75))
        if x1 - x0 < 24 or y1 - y0 < 24:
            return
        roi = frame[y0:y1, x0:x1]
        r = min(1.0, 300.0 / fw)      # 얼굴 폭 300px 기준 축소판에서 계산
        sw, sh = max(8, int((x1 - x0) * r)), max(8, int((y1 - y0) * r))
        s8 = cv2.resize(roi, (sw, sh), interpolation=cv2.INTER_AREA)
        px = lambda X: (X - x0) * r  # noqa: E731
        py = lambda Y: (Y - y0) * r  # noqa: E731
        f, g = fw * r, fh * r
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)

        # ── 피부 마스크: 자리(얼굴 타원 ∪ 목) × 색(그 사람 피부색) − 눈·눈썹·입
        cx, cy = px(fx + fw / 2), py(fy + fh * 0.47)
        geo = _soft_ellipse(xx, yy, cx, cy, f * 0.62, g * 0.66, 0.35)
        neck = _soft_ellipse(xx, yy, cx, cy + g * 0.72, f * 0.62, g * 0.58, 0.6)
        geo = np.maximum(geo, neck * 0.9)
        ycc = cv2.cvtColor(s8, cv2.COLOR_BGR2YCrCb).astype(np.float32)
        sm = cv2.GaussianBlur(ycc, (0, 0), 1.6)
        dc = (sm[..., 1] - color[1]) ** 2 + (sm[..., 2] - color[2]) ** 2
        col = np.exp(-dc / (2 * 11.0 ** 2))
        lum = np.clip((sm[..., 0] - color[0] * 0.38) / (color[0] * 0.22 + 1), 0, 1)    # 머리카락·눈썹(어두운 곳) 제외
        eyes = [(px(v[4] * W), py(v[5] * H)), (px(v[6] * W), py(v[7] * H))]
        mouth = ((px(v[10] * W) + px(v[12] * W)) / 2, (py(v[11] * H) + py(v[13] * H)) / 2)
        hole = np.zeros_like(geo)
        for ex, ey in eyes:
            hole = np.maximum(hole, _soft_ellipse(xx, yy, ex, ey, f * 0.145, g * 0.07, 0.6))
        hole = np.maximum(hole, _soft_ellipse(xx, yy, mouth[0], mouth[1], f * 0.23, g * 0.09, 0.6))
        mask = cv2.GaussianBlur(geo * col * lum * (1 - hole), (0, 0), max(1.0, f * 0.012))

        s = s8.astype(np.float32)
        out = s.copy()
        k = self.k
        if k["smooth"]:
            q = s8
            for _ in range(2):
                q = cv2.bilateralFilter(q, 0, 14 + 22 * k["smooth"], f * 0.016 + 1.2)
            out += (q.astype(np.float32) - s) * min(1.0, 0.35 + 0.65 * k["smooth"])
        if k["tone"]:                 # 붉은기·얼룩: 색만 그 사람 대표 피부색 쪽으로, 밝기 얼룩은 넓은 평균 쪽으로
            y3 = cv2.cvtColor(np.clip(out, 0, 255) / 255.0, cv2.COLOR_BGR2YCrCb)
            for c in (1, 2):
                y3[..., c] += (color[c] / 255.0 - y3[..., c]) * 0.5 * k["tone"]
            wide = cv2.GaussianBlur(y3[..., 0], (0, 0), f * 0.05)
            fine = cv2.GaussianBlur(y3[..., 0], (0, 0), f * 0.018)
            y3[..., 0] += np.clip(wide - fine, -0.06, 0.06) * 0.7 * k["tone"]
            out = cv2.cvtColor(y3, cv2.COLOR_YCrCb2BGR) * 255.0
        if k["white"]:                # 미백: 중간 밝기를 올리고 노란기·붉은기를 살짝 뺀다. 이미 밝은 곳은 덜 올려 하얗게 날아가지 않게
            n = np.clip(out / 255.0, 0, 1)
            n = n + 0.42 * k["white"] * n * (1 - n) * (1.25 - 0.5 * n)
            gray = (n @ np.array([0.0722, 0.7152, 0.2126], np.float32))[..., None]
            out = (gray + (n - gray) * (1 - 0.20 * k["white"])) * 255.0
        delta = (out - s) * (mask * a)[..., None]
        if k["eyes"]:                 # 눈: 크기는 그대로, 또렷함과 맑기만. 눈 밑 그늘은 살짝 밝게
            em = np.zeros_like(geo)
            ub = np.zeros_like(geo)
            for ex, ey in eyes:
                em = np.maximum(em, _soft_ellipse(xx, yy, ex, ey, f * 0.13, g * 0.055, 0.7))
                ub = np.maximum(ub, _soft_ellipse(xx, yy, ex, ey + g * 0.10, f * 0.15, g * 0.055, 0.9))
            bl = cv2.GaussianBlur(s, (0, 0), f * 0.02 + 0.8)
            crisp = (s - bl) * 0.55 + 255 * 0.10 * (s / 255) * (1 - s / 255) * 4 * 0.6
            delta += crisp * (em * a * k["eyes"])[..., None]
            delta += (255 * 0.16 * (s / 255) * (1 - s / 255)) * (ub * mask * a * k["eyes"])[..., None]
        w, h = x1 - x0, y1 - y0
        for p in range(0, h, STRIP):
            q = min(h, p + STRIP)
            roi[p:q] = cv2.add(roi[p:q], _strip(delta, w, h, p, q) if r < 1 else delta[p:q], dtype=cv2.CV_8U)
