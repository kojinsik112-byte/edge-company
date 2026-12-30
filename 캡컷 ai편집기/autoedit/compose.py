"""화면 합성 — 인물 보정 · 조명 · 색감 → 화면 크기 → 줌 → 사진 (엣지 스튜디오 2.4).

프레임을 한 번만 풀고 한 번만 다시 묶는다. 자막·글자는 이 다음에 최종 크기 화면 위에 굽기 때문에 항상 또렷하다.
"""

from __future__ import annotations

import os
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from . import beauty, fx
from . import ffmpeg as ff
from .ffmpeg import encode_args, probe_dimensions
from .utils import logger

RATIOS = {"src": None, "9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "4:5": 4 / 5, "3:4": 3 / 4}
MAX_SIDE = 4096     # H.264 하드웨어 인코더 한계


def clean_canvas(d: Any) -> Dict[str, Any]:
    d = d if isinstance(d, dict) else {}
    ratio = d.get("ratio") if d.get("ratio") in (*RATIOS, "custom") else "src"
    num = lambda k, v, lo, hi: fx._f(d, k, v, lo, hi)  # noqa: E731
    return {"ratio": ratio, "w": int(num("w", 1080, 240, MAX_SIDE)), "h": int(num("h", 1920, 240, MAX_SIDE)),
            "res": int(d["res"]) if str(d.get("res")) in ("720", "1080", "1440", "2160") else 0,
            "fit": d.get("fit") if d.get("fit") in ("cover", "blur", "white", "black") else "cover",
            "cx": num("cx", 50, 0, 100), "cy": num("cy", 50, 0, 100), "zoom": num("zoom", 100, 100, 300),
            "speed": num("speed", 1, 0.5, 2), "quality": d.get("quality") if d.get("quality") in ("high", "ultra") else "high"}


def canvas_size(cv: Dict[str, Any], W: int, H: int) -> Tuple[int, int]:
    """출력 크기. res = 짧은 변(1080=FHD, 1440=QHD, 2160=4K), 0 = 원본 해상도 유지."""
    if cv["ratio"] == "custom":
        w, h = cv["w"], cv["h"]
    else:
        r = RATIOS[cv["ratio"]] or W / H
        short = cv["res"] or min(W, H)
        w, h = (short * r, short) if r >= 1 else (short, short / r)
        k = min(1.0, MAX_SIDE / max(w, h))
        w, h = w * k, h * k
    return max(2, int(w / 2 + 0.5) * 2), max(2, int(h / 2 + 0.5) * 2)


def base_rect(cv: Dict[str, Any], sw: int, sh: int, w: int, h: int) -> Tuple[float, float, float]:
    """원본을 화면에 놓는 (배율, 왼쪽, 위). 화면(Preview)도 같은 식을 쓴다."""
    k = (max if cv["fit"] == "cover" else min)(w / sw, h / sh) * cv["zoom"] / 100
    return k, (w - sw * k) * cv["cx"] / 100, (h - sh * k) * cv["cy"] / 100


class Sprite:
    def __init__(self, it: Dict, w: int, h: int):
        import cv2
        from PIL import Image, ImageDraw, ImageFilter

        self.it = it
        im = Image.open(it["path"]).convert("RGBA")
        if it["full"]:
            k = max(w / im.width, h / im.height)
            tw, th = w, h
            im = im.resize((max(tw, round(im.width * k)), max(th, round(im.height * k))), Image.LANCZOS)
            im = im.crop(((im.width - tw) // 2, (im.height - th) // 2, (im.width - tw) // 2 + tw, (im.height - th) // 2 + th))
            self.cx, self.cy = w / 2, h / 2
        else:
            tw = max(2, round(w * it["w"] / 100))
            th = max(2, round(h * it["h"] / 100)) if it["h"] else max(2, round(tw * im.height / im.width))
            im = im.resize((tw, th), Image.LANCZOS)
            self.cx, self.cy = w * it["x"] / 100, h * (1 - it["y"] / 100)
            if it["round"]:
                m = Image.new("L", (tw * 2, th * 2), 0)
                ImageDraw.Draw(m).rounded_rectangle((0, 0, tw * 2 - 1, th * 2 - 1), radius=min(tw, th) * 2 * it["round"] / 100, fill=255)
                a = np.asarray(im.getchannel("A"), np.float32) * np.asarray(m.resize((tw, th), Image.LANCZOS), np.float32) / 255
                im.putalpha(Image.fromarray(a.astype(np.uint8)))
        a = np.asarray(im, np.float32)
        pre = np.dstack([a[..., 2::-1] * (a[..., 3:] / 255), a[..., 3]])     # BGR 프리멀티플라이 + 알파
        pad = 2
        if it["shadow"] and not it["full"]:
            r = max(2.0, w * 0.012)
            pad = int(r * 4)
            sh = Image.new("L", (tw + pad * 2, th + pad * 2), 0)
            sh.paste(im.getchannel("A"), (pad, pad + int(r * 0.6)))
            s = np.asarray(sh.filter(ImageFilter.GaussianBlur(r)), np.float32) * 0.38
            full = np.dstack([np.zeros((*s.shape, 3), np.float32), s])
            box = full[pad:pad + th, pad:pad + tw]
            box *= 1 - pre[..., 3:] / 255
            box += pre
            pre = full
        else:
            pre = cv2.copyMakeBorder(pre, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
        self.px = pre

    def draw(self, frame, t: float) -> None:
        import cv2

        st = fx.image_state(self.it, t)
        if not st or st["a"] <= 0.002 or st["s"] <= 0.01:
            return
        H, W = frame.shape[:2]
        ph, pw = self.px.shape[:2]
        s, cx, cy = st["s"], self.cx + st["ox"] * W, self.cy + st["oy"] * H
        if s == 1 and st["ox"] == 0 and st["oy"] == 0:
            left, top = round(cx - pw / 2), round(cy - ph / 2)
            x0, y0, x1, y1 = max(0, left), max(0, top), min(W, left + pw), min(H, top + ph)
            if x1 <= x0 or y1 <= y0:
                return
            sp = self.px[y0 - top:y1 - top, x0 - left:x1 - left]
        else:
            x0, y0 = max(0, int(cx - pw * s / 2) - 1), max(0, int(cy - ph * s / 2) - 1)
            x1, y1 = min(W, int(cx + pw * s / 2) + 2), min(H, int(cy + ph * s / 2) + 2)
            if x1 <= x0 or y1 <= y0:
                return
            M = np.float32([[s, 0, cx - pw * s / 2 - x0], [0, s, cy - ph * s / 2 - y0]])
            sp = cv2.warpAffine(self.px, M, (x1 - x0, y1 - y0), flags=cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR)
        roi = frame[y0:y1, x0:x1]
        a = st["a"]
        roi[:] = np.clip(roi * (1 - sp[..., 3:] * (a / 255)) + sp[..., :3] * a + 0.5, 0, 255).astype(np.uint8)


class Composer:
    """(원본 프레임, 시각) → 완성 프레임."""

    def __init__(self, sw: int, sh: int, *, look: Optional[Dict] = None, tracks: Sequence = (), items: Sequence[Dict] = (),
                 canvas: Optional[Dict] = None):
        self.sw, self.sh = sw, sh
        self.cv = canvas or clean_canvas(None)
        self.w, self.h = canvas_size(self.cv, sw, sh) if canvas else (sw, sh)
        self.same = (self.w, self.h) == (sw, sh) and self.cv["zoom"] == 100
        look = look or beauty.clean_look(None)
        self.retouch = beauty.Retoucher(look, tracks) if beauty.needs_face(look) and (tracks or look["spot"]) else None
        self.grade = beauty.Grader(look) if any(look[k] for k in beauty.GRADE_KEYS) else None
        self.zooms = fx.of_kind(items, "zoom")
        self.sprites = [Sprite(i, self.w, self.h) for i in fx.of_kind(items, "image") if Path(i["path"]).exists()]
        self.lines = [fx.lines_png(i, self.w, self.h) for i in range(fx.LINE_FRAMES)] if any(z["type"] == "lines" for z in self.zooms) else []

    def __call__(self, buf, t: float):
        import cv2

        f = np.frombuffer(buf, np.uint8).reshape(self.sh, self.sw, 3)
        own = False
        if self.retouch:
            f = self.retouch(f.copy(), t)
            own = True
        if self.grade:
            f = self.grade(f)
            own = True
        st = fx.zoom_state(self.zooms, t) if self.zooms else None
        w, h = self.w, self.h
        moved = bool(st) and (st["z"] > 1.0001 or st["dx"] or st["dy"])
        if not self.same or moved:
            # 화면 맞춤 + 줌을 한 번의 변환으로 — 두 번 늘리면 흐려진다
            k, x, y = (1.0, 0.0, 0.0) if self.same else base_rect(self.cv, self.sw, self.sh, w, h)
            z, tx, ty = fx.zoom_matrix(st, w, h) if moved else (1.0, 0.0, 0.0)
            K, X, Y = k * z, x * z + tx, y * z + ty
            covers = X <= 0.01 and Y <= 0.01 and X + self.sw * K >= w - 0.01 and Y + self.sh * K >= h - 0.01
            f = self._place(cv2, f, K, X, Y, covers, z, tx, ty)
            own = True
        if not own:
            f = f.copy() if (self.sprites or st) else f
        if st:
            if st["mono"] > 0:
                g = cv2.cvtColor(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
                f = cv2.addWeighted(g, st["mono"], f, 1 - st["mono"], 0)
            if st["lines"] > 0 and self.lines:
                ln = self.lines[int(t * fx.LINE_FPS) % fx.LINE_FRAMES]
                a = ln[..., 3].astype(np.float32) * (st["lines"] * 0.86 / 255)
                f = cv2.blendLinear(ln[..., :3].copy(), f, a, 1 - a)
        for s in self.sprites:
            s.draw(f, t)
        if st and st["flash"] > 0:
            f = cv2.addWeighted(f, 1 - st["flash"], np.full_like(f, 255), st["flash"], 0)
        return f

    def _place(self, cv2, f, K, X, Y, covers, z, tx, ty):
        w, h = self.w, self.h
        # 줄일 때는 먼저 INTER_AREA 로 줄여 계단·반짝임을 막고, 늘릴 때는 LANCZOS 로 또렷하게
        pre = f
        kk = K
        if K < 0.85:
            nw, nh = max(1, round(self.sw * K)), max(1, round(self.sh * K))
            pre = cv2.resize(f, (nw, nh), interpolation=cv2.INTER_AREA)
            kk = K * self.sw / nw
        M = np.float64([[kk, 0, X + (kk - 1) / 2], [0, kk, Y + (kk - 1) / 2]])
        flag = cv2.INTER_LANCZOS4 if kk > 1.001 else cv2.INTER_LINEAR if kk != 1 else cv2.INTER_NEAREST if X == int(X) and Y == int(Y) else cv2.INTER_LINEAR
        out = cv2.warpAffine(pre, M, (w, h), flags=flag, borderMode=cv2.BORDER_REPLICATE if covers else cv2.BORDER_CONSTANT)
        if covers:
            return out
        fit = self.cv["fit"]
        if fit == "black":
            return out
        if fit == "blur":
            r = max(w / self.sw, h / self.sh)
            bw, bh = max(8, w // 16), max(8, h // 16)
            sw, sh = w / r, h / r
            x0, y0 = int((self.sw - sw) / 2), int((self.sh - sh) / 2)
            bg = cv2.resize(f[y0:y0 + int(sh), x0:x0 + int(sw)], (bw, bh), interpolation=cv2.INTER_AREA)
            bg = cv2.resize(cv2.GaussianBlur(bg, (0, 0), 2.2), (w, h), interpolation=cv2.INTER_CUBIC)
            bg = cv2.convertScaleAbs(bg, alpha=0.82)
        else:
            bg = np.full((h, w, 3), 255, np.uint8)
        x0, y0 = max(0, int(round(X))), max(0, int(round(Y)))
        x1, y1 = min(w, int(round(X + self.sw * K))), min(h, int(round(Y + self.sh * K)))
        bg[y0:y1, x0:x1] = out[y0:y1, x0:x1]
        return bg


def color_matrix(video: Path) -> str:
    """원본 색 규격. 표시가 없으면 HD 이상은 bt709 로 본다 (재생기와 같은 판단)."""
    import subprocess

    ff.ensure_ffmpeg()
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    line = next((x for x in p.stderr.decode("utf-8", "ignore").splitlines() if "Video:" in x), "")
    return "bt601" if ("smpte170m" in line or "bt470bg" in line) and "bt709" not in line else "bt709"


def reader_cmd(video: Path, fps: float, pre: str = "") -> List[str]:
    m = color_matrix(video)
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
            "-vf", f"fps={fps:g},{pre}scale=in_color_matrix={m}:flags=accurate_rnd+full_chroma_int+bicubic,format=bgr24",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]


def writer_cmd(w: int, h: int, fps: float, audio: Path, enc: List[str], out: Path) -> List[str]:
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-",
            "-i", str(audio), "-map", "0:v", "-map", "1:a?", "-c:a", "copy",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int+bicubic,format=yuv420p",
            *enc, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-movflags", "+faststart", str(out)]


def needed(look: Optional[Dict], items: Sequence[Dict], canvas: Optional[Dict], W: int, H: int) -> bool:
    if look and beauty.is_active(look):
        return True
    if any(i["kind"] in ("image", "zoom") for i in items):
        return True
    return bool(canvas) and (canvas_size(canvas, W, H) != (W, H) or canvas["zoom"] != 100)


def apply(video: Path, out: Path, out_cfg, *, look: Optional[Dict] = None, items: Sequence[Dict] = (), canvas: Optional[Dict] = None,
          store: Optional[Path] = None, label: str = "화면 꾸미기", side: int = 0, crf: Optional[int] = None,
          stop: Optional[Callable[[], bool]] = None) -> Path:
    """영상 전체에 적용. 할 일이 없으면 원본 경로를 그대로 돌려준다. side>0 이면 짧은 변을 그 크기로 줄여 미리보기용으로 만든다."""
    from .privacy import _fps, _read_exact, _spawn_reader, _spawn_writer

    look, canvas = beauty.clean_look(look or {}), clean_canvas(canvas or {})
    ff.ensure_ffmpeg()
    W, H = probe_dimensions(video) or (1920, 1080)
    if not needed(look, items, canvas, W, H):
        return video
    pre = ""
    if side and min(W, H) > side:
        k = side / min(W, H)
        W, H = int(W * k) // 2 * 2, int(H * k) // 2 * 2
        pre = f"scale={W}:{H}:flags=area,"
    elif canvas_size(canvas, W, H) != (W, H):
        # 결과가 원본보다 작으면(4K → FHD) 필요한 크기까지만 읽어 계산한다 — 화질은 같고 몇 배 빠르다
        cw, ch = canvas_size(canvas, W, H)
        canvas = {**canvas, "ratio": "custom", "w": cw, "h": ch}
        k = base_rect(canvas, W, H, cw, ch)[0] * max([1.05] + [z["strength"] / 100 for z in fx.of_kind(items, "zoom")])
        if k < 0.8:
            W, H = int(W * k / 2 + 0.5) * 2, int(H * k / 2 + 0.5) * 2
            pre = f"scale={W}:{H}:flags=area,"
    tracks = beauty.scan(video, store) if look and beauty.needs_face(look) else []
    if look and beauty.needs_face(look) and not tracks:
        logger.info("인물 보정: 얼굴을 찾지 못해 얼굴 보정은 건너뜀")
    comp = Composer(W, H, look=look, tracks=tracks, items=items, canvas=canvas)
    fps = _fps(video)
    logger.info("%s 적용: %dx%d → %dx%d", label, W, H, comp.w, comp.h)
    dec, rp = _spawn_reader(ff._with_hw_decode(reader_cmd(video, fps, pre)))
    enc, wp = _spawn_writer(writer_cmd(comp.w, comp.h, fps, video, encode_args(out_cfg, crf if crf is not None else out_cfg.inter_crf, out_cfg.inter_preset), out))
    nb = W * H * 3
    hook, old = ff.PROGRESS_HOOK, ff.PROGRESS_LABEL
    ff.PROGRESS_LABEL = label
    workers = max(2, min(8, (os.cpu_count() or 4) - 2))
    q: deque = deque()
    i = 0
    stopped = False
    try:
        with ThreadPoolExecutor(workers) as ex:
            while True:
                buf = _read_exact(rp, nb) if not stopped else b""
                if len(buf) == nb:
                    q.append(ex.submit(comp, buf, i / fps))
                    i += 1
                    if hook and i % 15 == 0:
                        hook(i / fps)
                    if stop and i % 15 == 0 and stop():
                        stopped = True
                elif not q:
                    break
                while q and (len(q) >= workers + 2 or len(buf) < nb):
                    wp.write(memoryview(np.ascontiguousarray(q.popleft().result())).cast("B"))
    finally:
        ff.PROGRESS_LABEL = old
        rp.close()
        dec.wait()
        try:
            wp.close()
        except Exception:  # noqa: BLE001
            pass
        err = enc.stderr.read().decode("utf-8", "replace") if enc.stderr else ""
        code = enc.wait()
    if stopped:
        raise InterruptedError("취소됨")
    if code != 0 or not out.exists() or i == 0:
        raise ff.FFmpegError(f"{label} 인코딩 실패:\n" + err[-800:])
    return out


def grab(video: Path, t: float):
    """정지화면 한 장 (BGR) — 완성본과 같은 색 규격으로 푼다."""
    import subprocess

    ff.ensure_ffmpeg()
    W, H = probe_dimensions(video) or (1920, 1080)
    m = color_matrix(video)
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale=in_color_matrix={m}:flags=accurate_rnd+full_chroma_int+bicubic,format=bgr24", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if len(p.stdout) < W * H * 3:
        return None
    return np.frombuffer(p.stdout[:W * H * 3], np.uint8).reshape(H, W, 3)


def look_frame(bgr, look: Dict, side: int = 1080):
    """편집실 정지화면 미리보기 — 완성본과 같은 Retoucher·Grader."""
    import cv2

    h, w = bgr.shape[:2]
    k = min(1.0, side / min(w, h))
    if k < 1:
        bgr = cv2.resize(bgr, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    f = np.array(bgr, copy=True)
    tracks = beauty.single(f) if beauty.needs_face(look) else []
    if tracks or look["spot"]:
        f = beauty.Retoucher(look, tracks)(f, 0.0)
    return beauty.Grader(look)(f), len(tracks)
