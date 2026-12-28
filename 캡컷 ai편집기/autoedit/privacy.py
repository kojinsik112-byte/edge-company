"""얼굴·번호판 자동 가리기 (엣지 스튜디오 2.2 · 판매 기능 2단계).

  scan(video, store, faces=, plates=)      검출 + 추적 → 트랙(사람/차량 한 개체) 목록. store/_privacy.json + 썸네일 저장
  load_scan(video, store)                  같은 영상(이름·크기·수정시각)에 대한 지난 스캔이 있으면 재사용
  apply(video, scan, out_path, out_cfg, …) 트랙 상자를 흐리게 처리한 새 영상 (소리 그대로, 중간 파일 화질)

- 얼굴: OpenCV YuNet (assets/models/face_detection_yunet_2023mar.onnx · Apache-2.0)
- 번호판: YOLOv9-t 번호판 모델 (assets/models/yolo-v9-t-384-license-plates-end2end.onnx · MIT) — onnxruntime 필요.
  onnxruntime 이 없으면 번호판은 건너뛰고 결과에 그 사실을 남긴다.
- 추적: IoU/중심거리 매칭 + 짧은 끊김 메우기 → 같은 사람이면 하나의 id. 편집실에서 '이 사람은 안 가림' 선택 가능.
- 촬영자(가장 크고 오래 나오는 얼굴)는 main=True 로 표시 → keep_main 이면 가리지 않는다.
- AI 로 얼굴을 바꾸거나 만들지 않는다. 흐림(blur)/모자이크(pixel) 만.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from . import ffmpeg as ff
from .ffmpeg import _header, encode_args, probe_dimensions, probe_duration
from .utils import logger

MODELS_DIR = Path(__file__).resolve().parents[1] / "assets" / "models"
FACE_MODEL = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
PLATE_MODEL = MODELS_DIR / "yolo-v9-t-384-license-plates-end2end.onnx"

SCAN_FPS = 10.0      # 초당 10장 검출 (사이는 보간)
DET_W = 960          # 검출용 가로 해상도
HOLD = 0.7           # 검출이 이만큼 끊겨도 같은 트랙
MIN_SAMPLES = 4      # 이보다 적게 잡힌 트랙(0.4초 미만)은 오검출로 버림

Box = Tuple[float, float, float, float]  # x, y, w, h (0~1 비율)
PIPE_BYTES = 64 << 20  # 윈도우 기본 파이프(4KB)로는 원본 프레임 전송이 16배 느리다 → 큰 파이프


def _big_pipe() -> Tuple[int, int]:
    """(읽기 fd, 쓰기 fd). 윈도우에선 버퍼 64MB 파이프, 그 외엔 os.pipe."""
    if os.name == "nt":
        import _winapi
        import msvcrt

        rh, wh = _winapi.CreatePipe(None, PIPE_BYTES)
        return msvcrt.open_osfhandle(rh, os.O_RDONLY | os.O_BINARY), msvcrt.open_osfhandle(wh, os.O_WRONLY | os.O_BINARY)
    return os.pipe()


def _read_exact(f, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        c = f.read(n - len(buf))
        if not c:
            break
        buf += c
    return bytes(buf)


def _spawn_reader(cmd: List[str]) -> Tuple[subprocess.Popen, object]:
    """ffmpeg 의 stdout(rawvideo)을 큰 파이프로 받는다. (프로세스, 읽기 파일)"""
    rfd, wfd = _big_pipe()
    try:
        proc = subprocess.Popen(cmd, stdout=wfd, stderr=subprocess.DEVNULL)
    finally:
        os.close(wfd)
    return proc, os.fdopen(rfd, "rb", buffering=0)


def _spawn_writer(cmd: List[str]) -> Tuple[subprocess.Popen, object]:
    """ffmpeg 의 stdin(rawvideo)으로 큰 파이프를 통해 보낸다. (프로세스, 쓰기 파일)"""
    rfd, wfd = _big_pipe()
    try:
        proc = subprocess.Popen(cmd, stdin=rfd, stderr=subprocess.PIPE)
    finally:
        os.close(rfd)
    return proc, os.fdopen(wfd, "wb", buffering=0)


# ───────────────────────────── 검출기 ─────────────────────────────


class _Faces:
    def __init__(self):
        import cv2

        self.cv2 = cv2
        # 한글 경로에서는 OpenCV 가 파일을 못 열므로 바이트로 넘긴다
        buf = np.frombuffer(FACE_MODEL.read_bytes(), np.uint8)
        self.det = cv2.FaceDetectorYN.create("onnx", buf, np.empty(0, np.uint8), (320, 320), 0.74, 0.3, 500)
        self.size: Optional[Tuple[int, int]] = None

    def __call__(self, bgr) -> List[Tuple[Box, float]]:
        h, w = bgr.shape[:2]
        if self.size != (w, h):
            self.det.setInputSize((w, h))
            self.size = (w, h)
        _, faces = self.det.detect(bgr)
        out: List[Tuple[Box, float]] = []
        if faces is None:
            return out
        for f in faces:
            x, y, bw, bh = float(f[0]), float(f[1]), float(f[2]), float(f[3])
            if bw < 10 or bh < 10 or bh / h < 0.025:
                continue
            out.append(((x / w, y / h, bw / w, bh / h), float(f[14])))
        return out


class _Plates:
    def __init__(self):
        import cv2
        import onnxruntime as ort

        self.cv2 = cv2
        self.sess = ort.InferenceSession(PLATE_MODEL.read_bytes(), providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.out = self.sess.get_outputs()[0].name
        self.size = 384

    def __call__(self, bgr) -> List[Tuple[Box, float]]:
        cv2 = self.cv2
        h, w = bgr.shape[:2]
        r = min(self.size / h, self.size / w)
        nw, nh = int(round(w * r)), int(round(h * r))
        dw, dh = (self.size - nw) / 2, (self.size - nh) / 2
        im = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
        top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
        left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
        im = cv2.copyMakeBorder(im, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))
        x = np.ascontiguousarray(im.transpose(2, 0, 1)[::-1][None].astype(np.float32) / 255.0)
        pred = self.sess.run([self.out], {self.inp: x})[0]
        if pred.ndim == 3:
            pred = pred[0]
        out: List[Tuple[Box, float]] = []
        for row in pred:
            score = float(row[6])
            if score < 0.6:
                continue
            x1, y1, x2, y2 = (float(row[1]) - left) / r, (float(row[2]) - top) / r, (float(row[3]) - left) / r, (float(row[4]) - top) / r
            x1, y1 = max(0.0, x1), max(0.0, y1)
            x2, y2 = min(float(w), x2), min(float(h), y2)
            bw, bh = x2 - x1, y2 - y1
            if bw < 8 or bh < 4:
                continue
            # 번호판은 작고 납작하다: 높이 ≤ 화면의 9%, 가로세로비 1.7~6.5 (구형 2줄 번호판 ~2.2, 신형 ~4.7)
            if bh / h > 0.09 or not (1.7 <= bw / bh <= 6.5):
                continue
            out.append(((x1 / w, y1 / h, bw / w, bh / h), score))
        return out


# ───────────────────────────── 트랙 ─────────────────────────────


@dataclass
class Track:
    id: str
    kind: str                       # face / plate
    ts: List[float] = field(default_factory=list)
    boxes: List[Box] = field(default_factory=list)
    main: bool = False              # 촬영자(가장 크고 오래 나오는 얼굴)
    thumb: str = ""                 # 대표 썸네일 파일

    @property
    def start(self) -> float:
        return self.ts[0] if self.ts else 0.0

    @property
    def end(self) -> float:
        return self.ts[-1] if self.ts else 0.0

    @property
    def size(self) -> float:
        return float(np.mean([b[3] for b in self.boxes])) if self.boxes else 0.0

    def public(self) -> Dict:
        return {"id": self.id, "kind": self.kind, "start": round(self.start, 2), "end": round(self.end, 2),
                "n": len(self.ts), "size": round(self.size, 3), "main": self.main, "thumb": self.thumb}


@dataclass
class Scan:
    key: str
    video: str
    duration: float
    tracks: List[Track] = field(default_factory=list)
    faces: bool = True
    plates: bool = True
    note: str = ""                  # 번호판 모델 못 씀 등 알림

    def public(self) -> Dict:
        return {"key": self.key, "duration": self.duration, "faces": self.faces, "plates": self.plates, "note": self.note,
                "tracks": [t.public() for t in self.tracks],
                "n_faces": sum(1 for t in self.tracks if t.kind == "face"),
                "n_plates": sum(1 for t in self.tracks if t.kind == "plate")}


def _iou(a: Box, b: Box) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw, ih = max(0.0, min(ax2, bx2) - max(a[0], b[0])), max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-9)


def _close(a: Box, b: Box) -> bool:
    """IoU 가 낮아도 중심이 크기 대비 가까우면 같은 개체 (빠르게 움직이는 얼굴)."""
    ca, cb = (a[0] + a[2] / 2, a[1] + a[3] / 2), (b[0] + b[2] / 2, b[1] + b[3] / 2)
    s = max(a[2], a[3], b[2], b[3])
    return abs(ca[0] - cb[0]) < 0.7 * s and abs(ca[1] - cb[1]) < 0.7 * s


def scan_key(video: Path) -> str:
    st = video.stat()
    return f"{video.name}|{st.st_size}|{int(st.st_mtime)}"


def _store_paths(store: Path) -> Tuple[Path, Path]:
    return store / "_privacy.json", store / "_privacy"


def load_scan(video: Path, store: Path) -> Optional[Scan]:
    jp, _ = _store_paths(store)
    if not jp.exists():
        return None
    try:
        d = json.loads(jp.read_text(encoding="utf-8"))
        if d.get("key") != scan_key(video):
            return None
        tracks = [Track(id=t["id"], kind=t["kind"], ts=list(t["ts"]), boxes=[tuple(b) for b in t["boxes"]],
                        main=bool(t.get("main")), thumb=t.get("thumb", "")) for t in d.get("tracks", [])]
        return Scan(key=d["key"], video=d.get("video", str(video)), duration=float(d.get("duration", 0)), tracks=tracks,
                    faces=bool(d.get("faces", True)), plates=bool(d.get("plates", True)), note=d.get("note", ""))
    except Exception as exc:  # noqa: BLE001
        logger.warning("가리기 스캔 파일을 못 읽어 다시 스캔합니다: %s", exc)
        return None


def _save_scan(scan: Scan, store: Path) -> None:
    jp, _ = _store_paths(store)
    jp.parent.mkdir(parents=True, exist_ok=True)
    d = {"key": scan.key, "video": scan.video, "duration": scan.duration, "faces": scan.faces, "plates": scan.plates,
         "note": scan.note, "tracks": [asdict(t) for t in scan.tracks]}
    jp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def scan(video: Path, store: Path, *, faces: bool = True, plates: bool = True, progress=None) -> Scan:
    """영상 전체를 초당 SCAN_FPS 장씩 보며 얼굴·번호판을 찾고 트랙으로 묶는다. progress(0~1) 콜백."""
    import cv2

    ff.ensure_ffmpeg()
    video = Path(video)
    W, H = probe_dimensions(video) or (1920, 1080)
    dur = probe_duration(video)
    dw = min(DET_W, W)
    dh = int(round(H * dw / W / 2)) * 2
    key = scan_key(video)
    note = ""
    fdet = _Faces() if faces else None
    pdet = None
    if plates:
        try:
            pdet = _Plates()
        except Exception as exc:  # noqa: BLE001
            note = "번호판 검출 모델을 못 열어 번호판은 건너뜀 (onnxruntime 필요)"
            logger.warning("%s: %s", note, exc)
    logger.info("가리기 스캔: %s · %dx%d → %dx%d · 초당 %.0f장 (얼굴 %s · 번호판 %s)",
                video.name, W, H, dw, dh, SCAN_FPS, "O" if fdet else "X", "O" if pdet else "X")

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
           "-vf", f"fps={SCAN_FPS},scale={dw}:{dh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    proc, pipe = _spawn_reader(ff._with_hw_decode(cmd))
    nbytes = dw * dh * 3
    tracks: List[Track] = []
    active: List[Track] = []
    crops: Dict[str, Tuple[float, np.ndarray]] = {}   # id → (면적, 썸네일)
    counter = {"face": 0, "plate": 0}
    i = 0
    t0 = time.time()
    try:
        while True:
            buf = _read_exact(pipe, nbytes)
            if len(buf) < nbytes:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(dh, dw, 3)
            t = i / SCAN_FPS
            dets: List[Tuple[str, Box, float]] = []
            if fdet:
                dets += [("face", b, s) for b, s in fdet(frame)]
            if pdet:
                dets += [("plate", b, s) for b, s in pdet(frame)]
            # 오래 안 보인 트랙은 닫는다
            active = [tr for tr in active if t - tr.ts[-1] <= HOLD]
            used: Set[int] = set()
            for kind, box, _score in dets:
                best, best_v = None, 0.0
                for k, tr in enumerate(active):
                    if k in used or tr.kind != kind:
                        continue
                    v = _iou(tr.boxes[-1], box)
                    if v < 0.2 and _close(tr.boxes[-1], box):
                        v = 0.2
                    if v > best_v:
                        best, best_v = k, v
                if best is not None and best_v >= 0.2:
                    tr = active[best]
                    used.add(best)
                else:
                    counter[kind] += 1
                    tr = Track(id=f"{'f' if kind == 'face' else 'p'}{counter[kind]:02d}", kind=kind)
                    tracks.append(tr)
                    active.append(tr)
                    used.add(len(active) - 1)
                tr.ts.append(round(t, 2))
                tr.boxes.append(tuple(round(v, 4) for v in box))  # type: ignore[arg-type]
                area = box[2] * box[3]
                if tr.id not in crops or area > crops[tr.id][0] * 1.15:
                    pad = 0.45 if kind == "face" else 0.25
                    x0 = max(0, int((box[0] - box[2] * pad) * dw)); y0 = max(0, int((box[1] - box[3] * pad) * dh))
                    x1 = min(dw, int((box[0] + box[2] * (1 + pad)) * dw)); y1 = min(dh, int((box[1] + box[3] * (1 + pad)) * dh))
                    if x1 - x0 > 4 and y1 - y0 > 4:
                        crops[tr.id] = (area, frame[y0:y1, x0:x1].copy())
            i += 1
            if progress and i % 10 == 0 and dur:
                progress(min(0.99, t / dur))
    finally:
        pipe.close()
        proc.wait()

    tracks = [tr for tr in tracks if len(tr.ts) >= MIN_SAMPLES]
    # 촬영자 판정: 얼굴 트랙 중 (등장 시간 × 평균 크기) 최대 — 영상의 25% 이상 나오거나 화면의 18% 이상 크기일 때만.
    # 말하는 사람은 B롤·컷 뒤에 새 트랙으로 다시 잡히므로, 그만큼 큰(≥ 가장 큰 얼굴의 60%, 화면 15% 이상) 얼굴도 같은 '촬영자'로 본다.
    faces_tr = [tr for tr in tracks if tr.kind == "face"]
    best_tr, best_v = None, 0.0
    for tr in faces_tr:
        v = (len(tr.ts) / SCAN_FPS) * tr.size
        if v > best_v:
            best_tr, best_v = tr, v
    if best_tr is not None and (len(best_tr.ts) / SCAN_FPS >= 0.25 * max(dur, 1) or best_tr.size >= 0.18):
        ref = max(t.size for t in faces_tr)
        for tr in faces_tr:
            if tr is best_tr or (tr.size >= 0.15 and tr.size >= 0.6 * ref and len(tr.ts) / SCAN_FPS >= 1.0):
                tr.main = True
    # 썸네일 저장 (한글 경로 → imencode)
    _, tdir = _store_paths(store)
    tdir.mkdir(parents=True, exist_ok=True)
    for old in tdir.glob("*.jpg"):
        old.unlink(missing_ok=True)
    for tr in tracks:
        if tr.id in crops:
            ok, enc = cv2.imencode(".jpg", crops[tr.id][1], [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if ok:
                p = tdir / f"{tr.id}.jpg"
                p.write_bytes(enc.tobytes())
                tr.thumb = str(p)
    sc = Scan(key=key, video=str(video), duration=dur, tracks=tracks, faces=bool(fdet), plates=bool(pdet), note=note)
    _save_scan(sc, store)
    logger.info("가리기 스캔 끝: 얼굴 %d명 · 번호판 %d개 · %.0f초 (%.1fs 걸림)%s",
                sum(1 for t in tracks if t.kind == "face"), sum(1 for t in tracks if t.kind == "plate"), dur, time.time() - t0,
                f" · 촬영자(큰 얼굴) {sum(1 for t in tracks if t.main)}트랙은 제외 표시" if best_tr is not None and best_tr.main else "")
    if progress:
        progress(1.0)
    return sc


def ensure_scan(video: Path, store: Path, *, faces: bool, plates: bool, progress=None) -> Scan:
    sc = load_scan(video, store)
    if sc and (sc.faces or not faces) and (sc.plates or not plates):
        return sc
    return scan(video, store, faces=faces, plates=plates, progress=progress)


# ───────────────────────────── 적용 ─────────────────────────────


def _fps(video: Path) -> float:
    m = re.search(r"(\d+(?:\.\d+)?) fps", _header(video))
    return float(m.group(1)) if m else 30.0


def _box_at(ts: np.ndarray, bx: np.ndarray, t: float) -> Optional[Tuple[float, float, float, float]]:
    """t 시각의 상자 — 앞뒤 0.15초 안의 검출을 합집합으로(흔들림 방지), 없으면 이웃 사이 보간."""
    if t < ts[0] - 0.25 or t > ts[-1] + 0.25:
        return None
    lo, hi = np.searchsorted(ts, t - 0.15), np.searchsorted(ts, t + 0.15, side="right")
    if hi > lo:
        b = bx[lo:hi]
        x0, y0 = float(b[:, 0].min()), float(b[:, 1].min())
        x1, y1 = float((b[:, 0] + b[:, 2]).max()), float((b[:, 1] + b[:, 3]).max())
        return x0, y0, x1 - x0, y1 - y0
    k = int(np.searchsorted(ts, t))
    if k <= 0:
        return tuple(bx[0])  # type: ignore[return-value]
    if k >= len(ts):
        return tuple(bx[-1])  # type: ignore[return-value]
    if ts[k] - ts[k - 1] > HOLD + 0.3:
        return None
    a = (t - ts[k - 1]) / max(1e-6, ts[k] - ts[k - 1])
    return tuple(bx[k - 1] * (1 - a) + bx[k] * a)  # type: ignore[return-value]


def _blur_roi(cv2, frame: np.ndarray, x0: int, y0: int, x1: int, y1: int, kind: str, mode: str) -> None:
    roi = frame[y0:y1, x0:x1]
    h, w = roi.shape[:2]
    if h < 4 or w < 4:
        return
    if mode == "pixel":
        small = cv2.resize(roi, (max(2, w // 14), max(2, h // 14)), interpolation=cv2.INTER_LINEAR)
        blurred = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
    else:
        small = cv2.resize(roi, (max(2, w // 8), max(2, h // 8)), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (9, 9), 0)
        blurred = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if kind == "face":
        mw, mh = max(8, w // 8), max(8, h // 8)
        mask = np.zeros((mh, mw), np.uint8)
        cv2.ellipse(mask, (mw // 2, mh // 2), (max(1, mw // 2 - 1), max(1, mh // 2 - 1)), 0, 0, 360, 255, -1)
        mask = cv2.GaussianBlur(mask, (7, 7), 0)
        mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_LINEAR)
        a = mask[:, :, None].astype(np.float32) / 255.0
        roi[:] = (blurred.astype(np.float32) * a + roi.astype(np.float32) * (1 - a)).astype(np.uint8)
    else:
        roi[:] = blurred


def select_tracks(scan: Scan, *, skip: Sequence[str] = (), keep_main: bool = True, faces: bool = True, plates: bool = True) -> List[Track]:
    sk = set(skip)
    out = []
    for t in scan.tracks:
        if t.id in sk or (keep_main and t.main):
            continue
        if (t.kind == "face" and not faces) or (t.kind == "plate" and not plates):
            continue
        out.append(t)
    return out


def apply(video: Path, scan: Scan, out_path: Path, out_cfg, *, skip: Sequence[str] = (), keep_main: bool = True,
          faces: bool = True, plates: bool = True, mode: str = "blur") -> Optional[Path]:
    """선택된 트랙을 흐리게 처리한 영상을 만든다. 가릴 것이 없으면 None (원본 그대로 쓰면 된다)."""
    import cv2

    tracks = select_tracks(scan, skip=skip, keep_main=keep_main, faces=faces, plates=plates)
    if not tracks:
        logger.info("가리기: 가릴 대상 없음")
        return None
    ff.ensure_ffmpeg()
    W, H = probe_dimensions(video) or (1920, 1080)
    fps = _fps(video)
    dur = probe_duration(video)
    arr = [(t, np.array(t.ts, dtype=np.float64), np.array(t.boxes, dtype=np.float64)) for t in tracks]
    logger.info("가리기 적용: 얼굴 %d명 · 번호판 %d개 · %s · %dx%d",
                sum(1 for t in tracks if t.kind == "face"), sum(1 for t in tracks if t.kind == "plate"),
                "모자이크" if mode == "pixel" else "흐림", W, H)
    dec_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf", f"fps={fps:g}",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    enc_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "-",
               "-i", str(video), "-map", "0:v", "-map", "1:a?", "-c:a", "copy",
               *encode_args(out_cfg, out_cfg.inter_crf, out_cfg.inter_preset),
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)]
    dec, rpipe = _spawn_reader(ff._with_hw_decode(dec_cmd))
    enc, wpipe = _spawn_writer(enc_cmd)
    nbytes = W * H * 3
    i = 0
    hook, label = ff.PROGRESS_HOOK, ff.PROGRESS_LABEL
    ff.PROGRESS_LABEL = "가리기"
    try:
        while True:
            buf = _read_exact(rpipe, nbytes)
            if len(buf) < nbytes:
                break
            t = i / fps
            frame = None
            for tr, ts, bx in arr:
                b = _box_at(ts, bx, t)
                if b is None:
                    continue
                if frame is None:
                    frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
                px, py = (0.32, 0.38) if tr.kind == "face" else (0.18, 0.28)
                x0 = int((b[0] - b[2] * px) * W); x1 = int((b[0] + b[2] * (1 + px)) * W)
                y0 = int((b[1] - b[3] * (py + 0.12)) * H); y1 = int((b[1] + b[3] * (1 + py)) * H)
                _blur_roi(cv2, frame, max(0, x0), max(0, y0), min(W, x1), min(H, y1), tr.kind, mode)
            wpipe.write(memoryview(frame) if frame is not None else buf)
            i += 1
            if hook and i % 15 == 0:
                try:
                    hook(t)
                except Exception:  # noqa: BLE001
                    pass
    finally:
        ff.PROGRESS_LABEL = label
        rpipe.close()
        dec.wait()
        try:
            wpipe.close()
        except Exception:  # noqa: BLE001
            pass
        err = enc.stderr.read().decode("utf-8", "replace") if enc.stderr else ""
        code = enc.wait()
    if code != 0 or not out_path.exists():
        raise ff.FFmpegError("가리기 인코딩 실패:\n" + err[-800:])
    logger.info("가리기 끝: %d프레임 (%.0f초)", i, dur)
    return out_path


def summary(scan: Scan, *, skip: Sequence[str] = (), keep_main: bool = True, faces: bool = True, plates: bool = True) -> Dict:
    sel = select_tracks(scan, skip=skip, keep_main=keep_main, faces=faces, plates=plates)
    return {"faces": sum(1 for t in sel if t.kind == "face"), "plates": sum(1 for t in sel if t.kind == "plate"),
            "found_faces": sum(1 for t in scan.tracks if t.kind == "face"),
            "found_plates": sum(1 for t in scan.tracks if t.kind == "plate"),
            "main_kept": bool(keep_main and any(t.main for t in scan.tracks)), "note": scan.note}
