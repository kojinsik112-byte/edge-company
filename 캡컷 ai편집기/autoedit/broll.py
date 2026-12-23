"""B롤 자동 삽입 (엣지 스튜디오 2.0 · 판매 기능 1단계).

말하는 내용에 제품·주제 이름이 나오면, 그 순간 회장(사용자)의 **실제** 사진·영상을 컷어웨이로 깐다.
- 라이브러리 = 폴더 하나. 하위 폴더 이름이 키워드(`실링팬/`, `전동커튼,커튼/` 처럼 쉼표로 여러 이름 가능),
  그 안의 jpg·png·mp4·mov 가 그 키워드의 B롤. 루트에 바로 둔 `실링팬_1.jpg` 도 파일명 앞부분이 키워드.
- AI 로 제품 이미지를 만들지 않는다(회사 절대 규칙). 폴더에 넣은 파일만 쓴다.
- 편집자 규칙: 첫 2초(훅)와 마지막 1.5초는 비움, 한 문장에 1개, 간격 유지, 같은 키워드는 파일을 돌아가며 사용,
  사진은 3초 동안 천천히 줌인(켄번즈), 영상은 소리 없이 최대 4초.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .config import BrollConfig, OutputConfig
from .ffmpeg import encode_args, probe_dimensions, probe_duration, run
from .transcribe import Caption
from .utils import logger

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".m4v", ".webm")


@dataclass
class BrollAsset:
    keyword: str
    path: Path
    is_video: bool
    length: float = 0.0  # 영상 길이(초)


@dataclass
class BrollCue:
    start: float
    dur: float
    keyword: str
    asset: Path
    is_video: bool
    text: str = ""       # 트리거가 된 자막 문장(화면 표시용)
    id: str = ""

    @property
    def end(self) -> float:
        return self.start + self.dur

    def public(self) -> dict:
        return {"id": self.id, "start": round(self.start, 2), "dur": round(self.dur, 2), "keyword": self.keyword,
                "asset": str(self.asset), "is_video": self.is_video, "text": self.text}


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_·.,]+", "", s).lower()


def scan_library(root: Path) -> Dict[str, List[BrollAsset]]:
    """폴더 → {키워드: [자산...]}. 키워드는 정규화(공백 제거·소문자)해서 쓴다."""
    lib: Dict[str, List[BrollAsset]] = {}
    root = Path(root)
    if not root.exists() or not root.is_dir():
        return lib

    def add(keyword: str, p: Path) -> None:
        k = _norm(keyword)
        if len(k) < 2:
            return
        ext = p.suffix.lower()
        if ext in IMAGE_EXT:
            lib.setdefault(k, []).append(BrollAsset(k, p, False))
        elif ext in VIDEO_EXT:
            try:
                length = probe_duration(p)
            except Exception:  # noqa: BLE001
                length = 0.0
            lib.setdefault(k, []).append(BrollAsset(k, p, True, length))

    for entry in sorted(root.iterdir()):
        if entry.name.startswith((".", "_")):
            continue
        if entry.is_dir():
            names = [n for n in re.split(r"[,，/|]+", entry.name) if n.strip()]
            files = sorted(p for p in entry.rglob("*") if p.is_file())
            for n in names:
                for f in files:
                    add(n, f)
        elif entry.is_file():
            # 루트 파일: '실링팬_1.jpg' / '전동커튼 (2).png' → 앞부분이 키워드
            stem = re.split(r"[\s_\-(（\d]", entry.stem, maxsplit=1)[0]
            add(stem, entry)
    return lib


def _mention_time(cap: Caption, key: str) -> Optional[float]:
    """자막 안에서 키워드가 시작되는 시각. 단어 타이밍이 있으면 그 단어, 없으면 문장 시작."""
    if _norm(cap.text).find(key) < 0:
        return None
    if cap.words:
        acc = ""
        for w in cap.words:
            acc += _norm(w.text)
            if key in acc:
                return float(w.start)
    return float(cap.start)


def plan_broll(captions: Sequence[Caption], cfg: BrollConfig, duration: float) -> List[BrollCue]:
    """자막을 훑어 B롤을 깔 자리를 정한다. 사람이 끈 cue(id) 는 cfg.skip 으로 제외."""
    if not cfg.enabled or not cfg.dir:
        return []
    lib = scan_library(Path(cfg.dir))
    if not lib:
        logger.info("B롤: 라이브러리가 비어 있음 (%s)", cfg.dir)
        return []
    # 긴 키워드 먼저 (전동커튼 > 커튼)
    keys = sorted(lib.keys(), key=len, reverse=True)
    rr: Dict[str, int] = {k: 0 for k in keys}
    cues: List[BrollCue] = []
    last_end = 2.0  # 첫 2초(훅)는 얼굴
    skip = set(cfg.skip or [])
    for cap in sorted(captions, key=lambda c: c.start):
        if cap.end <= last_end:
            continue
        hit = None
        for k in keys:
            t = _mention_time(cap, k)
            if t is not None:
                hit = (k, t)
                break
        if not hit:
            continue
        k, t = hit
        start = max(t + 0.15, last_end + cfg.min_gap if cues else 2.0)
        if start < cap.start:
            start = cap.start
        if cues and start - cues[-1].end < cfg.min_gap:
            continue
        asset = lib[k][rr[k] % len(lib[k])]
        dur = min(asset.length, cfg.video_dur) if asset.is_video and asset.length > 0.5 else cfg.image_dur
        # 문장 끝 + 1초까지만, 영상 끝 1.5초 전까지만
        # 문장 끝 + 1.5초까지(최소 2초는 보여준다), 영상 끝 1.5초 전까지만
        dur = min(dur, max(2.0, cap.end + 1.5 - start), max(0.0, duration - 1.5 - start))
        if dur < 1.5:
            continue
        cue = BrollCue(start, dur, k, asset.path, asset.is_video, text=cap.text,
                       id=f"{k}@{start:.1f}")
        rr[k] += 1
        if cue.id in skip:
            last_end = cue.end  # 껐어도 자리는 지킨다 (다음 cue 가 당겨져서 몰리지 않게)
            continue
        cues.append(cue)
        last_end = cue.end
    if cfg.max_per_min > 0 and duration > 0:
        cap_n = max(1, int(duration / 60.0 * cfg.max_per_min + 0.999))
        if len(cues) > cap_n:
            # 고르게 솎아내기 — 간격이 가장 좁은 것부터 뺀다
            while len(cues) > cap_n:
                gaps = [(cues[i].start - cues[i - 1].end, i) for i in range(1, len(cues))]
                _, i = min(gaps)
                cues.pop(i)
    logger.info("B롤 %d개 배치 (%s)", len(cues),
                ", ".join(f"{c.start:.1f}s {c.keyword}" for c in cues[:8]) + (" …" if len(cues) > 8 else ""))
    return cues


def _num(x: float) -> str:
    return f"{x:.3f}"


def apply_broll(video: Path, cues: List[BrollCue], out_path: Path, out_cfg: OutputConfig) -> Path:
    """cue 자리마다 사진(켄번즈)·영상(무음) 을 화면 가득 컷어웨이로 얹는다. 말소리는 그대로."""
    if not cues:
        return video
    W, H = probe_dimensions(video) or (out_cfg.width, out_cfg.height)
    fps = out_cfg.fps or 30
    inputs: List[str] = ["-i", str(video)]
    chains: List[str] = []
    last = "0:v"
    for i, c in enumerate(cues, start=1):
        fade = 0.25
        if c.is_video:
            inputs += ["-t", _num(c.dur), "-i", str(c.asset)]
            f = (f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={fps}")
        else:
            n = max(2, int(round(c.dur * fps)))
            inputs += ["-loop", "1", "-framerate", str(fps), "-t", _num(c.dur), "-i", str(c.asset)]
            # 켄번즈: 3초 동안 6% 천천히 줌인. 먼저 화면보다 조금 크게 맞춘 뒤 zoompan 으로 잘라낸다.
            f = (f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
                 f"zoompan=z='1+0.06*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={fps}")
        f += (f",format=rgba,fade=in:st=0:d={fade}:alpha=1,fade=out:st={_num(max(0.0, c.dur - fade))}:d={fade}:alpha=1,"
              f"setpts=PTS-STARTPTS+{_num(c.start)}/TB[b{i}]")
        chains.append(f)
        nxt = f"v{i}"
        chains.append(f"[{last}][b{i}]overlay=0:0:eof_action=pass:enable='between(t,{_num(c.start)},{_num(c.end)})'[{nxt}]")
        last = nxt
    logger.info("B롤 %d개 합성", len(cues))
    run([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(chains),
        "-map", f"[{last}]", "-map", "0:a?",
        *encode_args(out_cfg, out_cfg.inter_crf, out_cfg.inter_preset),
        "-pix_fmt", "yuv420p", "-c:a", "copy", str(out_path),
    ], show_progress=True)
    return out_path
