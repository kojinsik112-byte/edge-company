"""얼굴 — 검출·추적·표정 (엣지 스튜디오 2.0 · Phase 5).

mediapipe Tasks(FaceDetector · FaceLandmarker 블렌드셰이프)를 쓰고, 모델 파일은 assets/models 에
첫 실행 때 내려받는다. mediapipe 가 없거나 모델을 못 받으면 OpenCV Haar 로 검출만 한다(표정 점수는 0).

  face_samples(video, start, end)  → [(t, FaceSample|None)]  0.25초 간격 얼굴 중심·크기·표정 점수
  anchor(video, t)                 → (fx, fy) 한 프레임의 얼굴 중심 비율 (펀치인 앵커)
  expression_peaks(video, ...)     → 표정이 가장 살아 있는 시각 N개 (썸네일 프레임)
"""

from __future__ import annotations

import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .utils import logger

MODELS_DIR = Path(__file__).resolve().parents[1] / "assets" / "models"
_MODELS = {
    "blaze_face_short_range.tflite":
        "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite",
    "face_landmarker.task":
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task",
}
# 표정 강도에 쓰는 블렌드셰이프 (0~1) — 웃음·입 벌림·눈썹·눈 크게
_EXPR = {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "jawOpen": 0.8, "browInnerUp": 0.6,
         "eyeWideLeft": 0.5, "eyeWideRight": 0.5, "mouthPucker": 0.4, "browDownLeft": 0.3, "browDownRight": 0.3}


@dataclass
class FaceSample:
    cx: float        # 얼굴 중심 x (0~1)
    cy: float        # 얼굴 중심 y (0~1)
    size: float      # 얼굴 높이 / 프레임 높이
    expr: float      # 표정 강도 0~1 (블렌드셰이프 없으면 0)
    score: float     # 검출 신뢰도


def _model(name: str) -> Optional[Path]:
    p = MODELS_DIR / name
    if p.exists() and p.stat().st_size > 1000:
        return p
    try:
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        logger.info("얼굴 모델 내려받기: %s", name)
        urllib.request.urlretrieve(_MODELS[name], p)
        return p if p.exists() else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("얼굴 모델을 못 받았어요(%s) → OpenCV 로 대체: %s", name, exc)
        return None


class _Engine:
    """mediapipe 검출기·랜드마커를 한 번만 만들어 재사용."""

    _inst: Optional["_Engine"] = None

    def __init__(self):
        self.mp = None
        self.detector = None
        self.landmarker = None
        self.haar = None
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision

            # 경로가 아니라 바이트로 넘긴다 — C 라이브러리가 한글 경로를 못 연다
            det = _model("blaze_face_short_range.tflite")
            if det:
                self.detector = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
                    base_options=BaseOptions(model_asset_buffer=det.read_bytes()), min_detection_confidence=0.6))
            lm = _model("face_landmarker.task")
            if lm:
                self.landmarker = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
                    base_options=BaseOptions(model_asset_buffer=lm.read_bytes()), output_face_blendshapes=True, num_faces=1))
            self.mp = mp
        except Exception as exc:  # noqa: BLE001
            logger.warning("mediapipe 사용 불가 → OpenCV 얼굴 검출: %r", exc)
        if self.detector is None:
            try:
                import cv2

                base = Path(cv2.data.haarcascades)
                front = cv2.CascadeClassifier(str(base / "haarcascade_frontalface_default.xml"))
                prof = cv2.CascadeClassifier(str(base / "haarcascade_profileface.xml"))
                if front.empty():  # OpenCV 5 휠에는 cascade 파일이 빠져 있을 수 있다
                    raise RuntimeError("haarcascade 파일 없음")
                self.haar = (cv2, front, prof)
            except Exception as exc:  # noqa: BLE001
                logger.info("OpenCV 도 없음 → 얼굴 기능 끔: %s", exc)

    @classmethod
    def get(cls) -> "_Engine":
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    @property
    def available(self) -> bool:
        return self.detector is not None or self.haar is not None

    def analyze(self, rgb, *, want_expr: bool = True) -> Optional[FaceSample]:
        """RGB(H,W,3) 프레임 → 가장 큰 얼굴."""
        h, w = rgb.shape[:2]
        if self.detector is not None:
            img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
            res = self.detector.detect(img)
            if not res.detections:
                return None
            d = max(res.detections, key=lambda d: d.bounding_box.width * d.bounding_box.height)
            bb = d.bounding_box
            s = FaceSample((bb.origin_x + bb.width / 2) / w, (bb.origin_y + bb.height / 2) / h, bb.height / h, 0.0,
                           float(d.categories[0].score) if d.categories else 1.0)
            if self.landmarker is not None:
                # 랜드마커가 얼굴을 못 잡으면 오검출(PC 팬·동그란 물체)로 보고 버린다
                lr = self.landmarker.detect(img)
                if not lr.face_landmarks:
                    return None
                if want_expr and lr.face_blendshapes:
                    bs = {c.category_name: c.score for c in lr.face_blendshapes[0]}
                    s.expr = min(1.0, sum(bs.get(k, 0.0) * wgt for k, wgt in _EXPR.items()) / 2.2)
            return s
        if self.haar is not None:
            cv2, front, prof = self.haar
            gray = cv2.equalizeHist(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
            ms = (int(h * 0.12),) * 2
            faces = list(front.detectMultiScale(gray, 1.15, 5, minSize=ms)) or list(prof.detectMultiScale(gray, 1.15, 5, minSize=ms))
            if not faces:
                return None
            x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
            return FaceSample((x + fw / 2) / w, (y + fh / 2) / h, fh / h, 0.0, 1.0)
        return None


def _frames(video: Path, start: float, end: float, step: float, width: int = 480):
    """작게 줄인 RGB 프레임을 step 초마다 한 번에 뽑는다 (ffmpeg rawvideo)."""
    import numpy as np

    from .ffmpeg import ensure_ffmpeg, probe_dimensions

    ensure_ffmpeg()
    dims = probe_dimensions(video)
    if not dims:
        return 0, 0, []
    W = width
    H = int(round(W * dims[1] / dims[0] / 2)) * 2
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", f"{max(0.0, end - start):.3f}",
         "-i", str(video), "-vf", f"fps={1 / step:.4f},scale={W}:{H},format=rgb24", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    buf = proc.stdout
    n = len(buf) // (W * H * 3)
    frames = [np.frombuffer(buf, np.uint8, W * H * 3, k * W * H * 3).reshape(H, W, 3).copy() for k in range(n)]
    return W, H, frames


def face_samples(video: Path, start: float, end: float, step: float = 0.25, *, want_expr: bool = False) -> List[Tuple[float, Optional[FaceSample]]]:
    """[(구간 기준 시각, 얼굴)] — 얼굴이 없으면 None."""
    eng = _Engine.get()
    if not eng.available:
        return []
    _, _, frames = _frames(video, start, end, step)
    return [(k * step, eng.analyze(f, want_expr=want_expr)) for k, f in enumerate(frames)]


def anchor(video: Path, t: float) -> Optional[Tuple[float, float]]:
    """한 프레임의 얼굴 중심 비율 (펀치인·줌 앵커). 없으면 None."""
    s = face_samples(video, max(0.0, t), max(0.0, t) + 0.3, step=0.3)
    f = s[0][1] if s else None
    return (f.cx, f.cy) if f else None


def expression_peaks(video: Path, *, count: int = 3, step: float = 0.5, min_gap: float = 3.0,
                     windows: Optional[Sequence[Tuple[float, float]]] = None, duration: Optional[float] = None) -> List[Tuple[float, float]]:
    """표정이 살아 있는 시각 N개 [(t, 점수)]. 얼굴 크기·검출 신뢰도·표정 강도를 합쳐 고르고, 서로 min_gap 이상 떨어지게."""
    from .ffmpeg import probe_duration

    dur = duration or probe_duration(video)
    wins = list(windows) if windows else [(0.0, dur)]
    cands: List[Tuple[float, float]] = []
    for a, b in wins:
        for t, f in face_samples(video, a, b, step, want_expr=True):
            if f is None:
                continue
            score = 0.45 * min(1.0, f.size / 0.35) + 0.15 * f.score + 0.4 * f.expr
            # 화면 가장자리에 걸친 얼굴은 감점
            if f.cx < 0.15 or f.cx > 0.85 or f.cy < 0.1 or f.cy > 0.9:
                score *= 0.6
            cands.append((a + t, score))
    out: List[Tuple[float, float]] = []
    for t, s in sorted(cands, key=lambda c: -c[1]):
        if all(abs(t - o) >= min_gap for o, _ in out):
            out.append((t, s))
        if len(out) >= count:
            break
    return sorted(out)


def sharpness_peaks(video: Path, *, count: int = 3, step: float = 0.5, min_gap: float = 3.0,
                    prefer: Optional[Sequence[float]] = None, duration: Optional[float] = None) -> List[Tuple[float, float]]:
    """얼굴이 없을 때: 선명하고(흔들림 적고) 밝기 분포가 좋은 프레임 N개. prefer 시각 근처(±2초)면 가산."""
    import numpy as np

    from .ffmpeg import probe_duration

    dur = duration or probe_duration(video)
    _, _, frames = _frames(video, 0.0, dur, step, width=320)
    cands: List[Tuple[float, float]] = []
    for k, f in enumerate(frames):
        g = f.astype(np.float32).mean(axis=2)
        lap = np.abs(g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]).var()
        sharp = min(1.0, lap / 500.0)                      # 라플라시안 분산 — 흔들린 프레임은 수십, 또렷하면 수백
        mean = g.mean() / 255.0
        expo = 1.0 - min(1.0, abs(mean - 0.5) / 0.4)      # 너무 어둡거나 하얗게 날아간 프레임 감점
        contrast = min(1.0, g.std() / 60.0)
        score = 0.6 * sharp + 0.2 * expo + 0.2 * contrast
        t = k * step
        if prefer and any(abs(t - pt) <= 2.0 for pt in prefer):
            score += 0.08
        cands.append((t, score))
    # 상위 후보만 카메라 움직임(0.1초 간격 프레임 차)을 재서 패닝 중인 흔들린 프레임을 감점
    top = sorted(cands, key=lambda c: -c[1])[: max(count * 4, 8)]
    rescored: List[Tuple[float, float]] = []
    for t, sc in top:
        _, _, pair = _frames(video, t, t + 0.25, 0.1, width=320)
        if len(pair) >= 2:
            motion = float(np.abs(pair[1].astype(np.float32) - pair[0].astype(np.float32)).mean() / 255.0)
            sc = sc * (1.0 - 0.6 * min(1.0, motion / 0.12))
        rescored.append((t, sc))
    out: List[Tuple[float, float]] = []
    for t, sc in sorted(rescored, key=lambda c: -c[1]):
        if all(abs(t - o) >= min_gap for o, _ in out):
            out.append((t, sc))
        if len(out) >= count:
            break
    return sorted(out)
