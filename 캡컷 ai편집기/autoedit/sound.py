"""사운드 엔진 (엣지 스튜디오 2.0 · Phase 4).

1) 효과음 트리거 — 규칙(+AI 연출 결과)으로 '어디에 어떤 소리'를 정한다.
   숫자/가격 → 딩 · 반전/놀람 → 두둥 · 리스트 전환 → 뽁 · 장면 전환/줌인 → 휙 · 결론/강조 → 반짝
   문장당 최대 1개, 10초당 최대 2개, 0.8초 이내 중복 금지. (과하면 예능 싸구려 느낌 = 반려)
2) 실음원 믹스 — assets/sfx 의 로열티프리 음원을 쓴다(없으면 엔진 합성음).
   효과음 피크 -14dBFS 기준, 음성 피크보다 6dB 이상 아래로 자동 조정.
3) BGM 더킹 — 말할 때 -18dB, 침묵·전환부 -8dB, 인트로/아웃트로 -5dB, 300ms 페이드.
   게인 곡선을 WAV 로 만들어 amultiply 로 곱한다 (사이드체인 컴프레서보다 정확·재현 가능).
4) 마감 — 통합 라우드니스 -16 LUFS / 트루피크 -1.5dBTP (유튜브 기준), 측정값을 리포트로 남긴다.
"""

from __future__ import annotations

import json
import re
import subprocess
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .config import OutputConfig
from .ffmpeg import ensure_ffmpeg, has_audio, probe_duration, run
from .transcribe import Caption
from .utils import logger

SR = 48000
DEFAULT_ASSETS = Path(__file__).resolve().parents[1] / "assets"

# ── 효과음 밀도 한도 (MASTER_PROMPT 3-4) ──
SFX_PER_SENTENCE = 1
SFX_PER_10S = 2
SFX_MIN_GAP = 0.8

# ── 레벨 (dB) ──
SFX_REF_DB = -14.0          # 효과음 피크 기준 (dBFS)
SFX_BELOW_VOICE_DB = 6.0    # 음성 트루피크보다 최소 이만큼 아래
DUCK_SPEECH_DB = -18.0      # 말할 때
DUCK_GAP_DB = -8.0          # 침묵·전환부
DUCK_EDGE_DB = -5.0         # 인트로/아웃트로 (올라옴)
DUCK_FADE = 0.3             # 300ms
DUCK_MERGE_GAP = 0.7        # 이보다 짧은 숨은 '말하는 중'으로 본다 (펌핑 방지)
BGM_FADE_IN, BGM_FADE_OUT = 1.0, 2.0
MASTER_LUFS, MASTER_TP = -16.0, -1.5

# 효과음 이름 → 실음원 파일(assets/sfx/<이름>.mp3). 없으면 sfx._synth 로 합성.
REAL_SAMPLES: Dict[str, str] = {
    "ding": "ping_gentle",      # 나머지 벨 소리는 합성음 — 예전엔 4가지가 모두 같은 음원이라 똑같이 들렸다
    "boom": "boom_deep",
    "pop": "pop_cute",
    "whoosh": "whoosh_soft",
    "sparkle": "sparkle_short",
    "shutter": "shutter_phone",
}

# 트리거 규칙: (효과음, 우선순위(낮을수록 먼저), 설명, 정규식)
_TRIGGERS: List[Tuple[str, int, str, "re.Pattern[str]"]] = [
    ("boom", 1, "반전·놀람", re.compile(
        r"(놀랍|반전|충격|헐\b|대박|세상에|말도 안|믿기|알고 보니|사실은|심지어|무려|깜짝|어머|우와|진짜요|웬일|\?!|!\?)")),
    ("ding", 2, "숫자·가격", re.compile(
        r"(\d|만원|천원|퍼센트|할인|무료|특가|가격|원짜리|정가|할부)")),
    ("sparkle", 3, "결론·강조", re.compile(
        r"(결론|정리하면|핵심|포인트|중요한|제일|가장|꼭\b|반드시|추천|완성|드디어|짜잔|결과|성공|해결|비결|비밀|감사합니다|구독|좋아요)")),
    ("pop", 4, "항목 전환", re.compile(
        r"^\s*(첫째|둘째|셋째|넷째|첫\s?번째|두\s?번째|세\s?번째|네\s?번째|다음은|다음으로|그리고|또\s?하나|마지막으로|하나는|또는|두\s?번째로|세\s?번째로)")),
]
_WHOOSH_GAP = 0.9  # 앞 자막과 이만큼 떨어져 있으면 '장면 전환'
_WHOOSH_SPACING = 15.0  # '휙'은 15초에 한 번까지 — 컷마다 넣으면 예능 싸구려 느낌

LABELS = {"ding": "딩", "boom": "두둥", "pop": "뽁", "whoosh": "휙", "sparkle": "반짝", "shutter": "찰칵"}


@dataclass
class Cue:
    at: float          # 편집본 시각(초)
    name: str          # 효과음 이름 (sfx.SFX_LIST 키)
    why: str = ""      # 왜 넣었나 (화면 표시)
    prio: int = 9      # 0=사람이 고름, 1~ 규칙
    source: str = "auto"  # manual / auto / overlay / item(사람이 직접 놓음)
    db: float = 0.0       # 이 소리만 크게·작게

    def public(self) -> Dict:
        d = asdict(self)
        d["at"] = round(self.at, 3)
        from .sfx import SFX_LIST

        d["label"] = LABELS.get(self.name) or SFX_LIST.get(self.name, (self.name,))[0]
        return d


# ───────────────────────────── 1) 트리거 ─────────────────────────────


def _word_time(cap: Caption, pat: "re.Pattern[str]") -> float:
    """정규식에 걸린 첫 단어의 시작 시각. 단어 시간이 없으면 자막 시작."""
    from .styles import words_for

    words = words_for(cap)
    for w in words:
        if pat.search(w.text):
            return w.start
    return cap.start


def _emph_time(cap: Caption) -> Optional[float]:
    """강조 단어가 있으면 그 중 첫 단어 시각 (사람이 고른 효과음은 여기 맞춘다)."""
    from .sfx import _cue_time

    if cap.emph:
        return _cue_time(cap)
    return None


def plan_sfx(
    captions: Sequence[Caption], *, auto: bool = True, extra: Optional[Sequence[Tuple[float, str]]] = None,
    per_10s: int = SFX_PER_10S, min_gap: float = SFX_MIN_GAP,
) -> List[Cue]:
    """효과음 배치 계획. 사람이 고른 것(cap.sfx) 우선, auto 면 규칙으로 보충. 밀도 한도를 지킨다."""
    from .sfx import SFX_LIST

    cands: List[Cue] = []
    prev_end: Optional[float] = None
    for i, cap in enumerate(captions):
        text = (cap.text or "").strip()
        if cap.sfx and cap.sfx in SFX_LIST:
            t = _emph_time(cap)
            cands.append(Cue(t if t is not None else cap.start, cap.sfx, "직접 고름", 0, "manual"))
        elif auto and text:
            hit: Optional[Cue] = None
            for name, prio, why, pat in _TRIGGERS:
                if pat.search(text):
                    hit = Cue(_word_time(cap, pat), name, why, prio)
                    break
            if hit is None:
                if cap.zoom is True:
                    hit = Cue(max(0.0, cap.start - 0.05), "whoosh", "줌인", 5)
                elif i > 0 and prev_end is not None and cap.start - prev_end >= _WHOOSH_GAP:
                    hit = Cue(max(0.0, cap.start - 0.05), "whoosh", "장면 전환", 6)
            if hit:
                cands.append(hit)
        prev_end = cap.end
    for t, n in (extra or []):
        if n in SFX_LIST:
            cands.append(Cue(float(t), n, "로고·스티커", 0, "overlay"))
    out = thin_by_priority(cands, per_10s=per_10s, min_gap=min_gap)
    # 전환음(휙)은 띄어서: 앞 '휙'과 15초 안이면 뺀다
    kept: List[Cue] = []
    last_whoosh = -1e9
    for c in out:
        if c.source == "auto" and c.name == "whoosh":
            if c.at - last_whoosh < _WHOOSH_SPACING:
                continue
            last_whoosh = c.at
        kept.append(c)
    return kept


def add_items(cues: Sequence[Cue], placed: Sequence[Tuple[float, str, float]]) -> List[Cue]:
    """사람이 직접 놓은 효과음(fx.cues_of)을 더한다. 밀도 한도는 적용하지 않고, 0.4초 안에 겹친 자동 효과음은 양보한다."""
    from .sfx import SFX_LIST

    mine = [Cue(t, n, "직접 놓음", 0, "item", db) for t, n, db in placed if n in SFX_LIST]
    rest = [c for c in cues if c.source != "auto" or all(abs(c.at - m.at) > 0.4 for m in mine)]
    return sorted(rest + mine, key=lambda c: c.at)


def thin_by_priority(cands: List[Cue], *, per_10s: int = SFX_PER_10S, min_gap: float = SFX_MIN_GAP) -> List[Cue]:
    """우선순위가 높은 것부터 받아들이되, 0.8초 안 중복·10초 창 per_10s 초과는 뺀다."""
    out: List[Cue] = []
    for c in sorted(cands, key=lambda c: (c.prio, c.at)):
        if any(abs(c.at - o.at) < min_gap for o in out):
            continue
        window = [o for o in out if abs(o.at - c.at) < 10.0]
        # c 를 넣었을 때 어떤 10초 창에서든 per_10s 를 넘기면 안 된다
        if any(sum(1 for o in out + [c] if s <= o.at < s + 10.0) > per_10s
               for s in [o.at for o in window + [c]] + [o.at - 10.0 + 1e-6 for o in window + [c]]):
            continue
        out.append(c)
    return sorted(out, key=lambda c: c.at)


def density_report(cues: Sequence[Cue]) -> Dict:
    """검수용: 10초 창 최대 개수·최소 간격."""
    ts = sorted(c.at for c in cues)
    worst = 0
    for t in ts:
        worst = max(worst, sum(1 for u in ts if t <= u < t + 10.0))
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    return {"count": len(ts), "max_per_10s": worst, "min_gap": round(min(gaps), 2) if gaps else None}


# ───────────────────────────── 2) 실음원 믹스 ─────────────────────────────


def _peak_db(path: Path) -> float:
    """파일 최대 피크(dBFS). volumedetect."""
    ensure_ffmpeg()
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    err = proc.stderr.decode("utf-8", "ignore")
    m = re.search(r"max_volume:\s*(-?[\d.]+) dB", err)
    return float(m.group(1)) if m else 0.0


def sample_file(name: str, assets_dir: Optional[Path] = None) -> Tuple[Path, bool]:
    """효과음 이름 → (파일, 실음원인가). 실음원이 없으면 합성 WAV."""
    from .procut import sfx_library
    from .sfx import sample_path

    lib = sfx_library(assets_dir or DEFAULT_ASSETS)
    for key in (REAL_SAMPLES.get(name, ""), name):
        if key and key in lib:
            return lib[key], True
    return sample_path(name), False


def mix_sfx(
    video: Path, cues: Sequence[Cue], out_path: Path, out_cfg: OutputConfig,
    assets_dir: Optional[Path] = None, *, level_db: float = 0.0,
) -> Tuple[Path, Dict]:
    """효과음을 영상 소리에 섞는다. 효과음 피크 = min(-14dBFS, 음성피크-6dB) + level_db."""
    from .procut import SfxCue, measure_loudness, mix_sfx_files

    if not cues:
        return video, {"count": 0}
    voice = measure_loudness(video) if has_audio(video) else {}
    voice_tp = voice.get("tp", -1.0)
    target = min(SFX_REF_DB, voice_tp - SFX_BELOW_VOICE_DB) + level_db
    peaks: Dict[Path, float] = {}
    sc: List[SfxCue] = []
    real = 0
    for c in cues:
        f, is_real = sample_file(c.name, assets_dir)
        real += int(is_real)
        if f not in peaks:
            peaks[f] = _peak_db(f)
        sc.append(SfxCue(at=c.at, path=f, gain_db=target - peaks[f] + c.db, name=c.name))
    out = mix_sfx_files(video, sc, out_path, out_cfg)
    info = {
        "count": len(cues), "real": real, "voice_tp": round(voice_tp, 1), "target_peak_db": round(target, 1),
        "cues": [c.public() for c in cues], **density_report(cues),
    }
    return out, info


# ───────────────────────────── 3) BGM 더킹 ─────────────────────────────


def speech_segments(captions: Sequence[Caption], merge_gap: float = DUCK_MERGE_GAP) -> List[Tuple[float, float]]:
    """자막 시간 → 말하는 구간(짧은 숨은 합침)."""
    segs: List[Tuple[float, float]] = []
    for c in sorted(captions, key=lambda c: c.start):
        a, b = float(c.start), float(c.end)
        if segs and a - segs[-1][1] < merge_gap:
            segs[-1] = (segs[-1][0], max(segs[-1][1], b))
        else:
            segs.append((a, b))
    return segs


def duck_curve_db(speech: Sequence[Tuple[float, float]], total: float, step: float = 0.1) -> List[Tuple[float, float]]:
    """화면 표시용 저해상 곡선 [(t, dB)] — 페이드 전 목표값."""
    pts: List[Tuple[float, float]] = []
    n = int(total / step) + 1
    first = speech[0][0] if speech else total
    last = speech[-1][1] if speech else 0.0
    for i in range(n):
        t = i * step
        if t < first - 0.3 or t > last + 0.3:
            db = DUCK_EDGE_DB
        elif any(a - 0.15 <= t <= b + 0.15 for a, b in speech):
            db = DUCK_SPEECH_DB
        else:
            db = DUCK_GAP_DB
        pts.append((round(t, 2), db))
    return pts


def duck_envelope(speech: Sequence[Tuple[float, float]], total: float, *, level_db: float = 0.0):
    """샘플 단위 게인(선형). 목표 dB 곡선 → 300ms 박스 필터(=선형 램프) → 페이드 인/아웃."""
    import numpy as np

    n = int(total * SR) + 1
    db = np.full(n, DUCK_EDGE_DB, dtype=np.float32)
    if speech:
        first, last = speech[0][0], speech[-1][1]
        a0, b0 = max(0, int((first - 0.3) * SR)), min(n, int((last + 0.3) * SR))
        db[a0:b0] = DUCK_GAP_DB
        for a, b in speech:
            i, j = max(0, int((a - 0.15) * SR)), min(n, int((b + 0.15) * SR))
            db[i:j] = DUCK_SPEECH_DB
    win = max(1, int(DUCK_FADE * SR))
    pad = np.concatenate([np.full(win // 2, db[0]), db, np.full(win - win // 2, db[-1])])
    cs = np.cumsum(np.concatenate([[0.0], pad.astype(np.float64)]))
    sm = ((cs[win:] - cs[:-win]) / win)[:n]
    gain = np.power(10.0, (sm + level_db) / 20.0).astype(np.float32)
    fi, fo = min(n, int(BGM_FADE_IN * SR)), min(n, int(BGM_FADE_OUT * SR))
    if fi:
        gain[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo:
        gain[n - fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return gain


def _write_stereo_wav(path: Path, mono) -> Path:
    import numpy as np

    data = (np.clip(mono, 0.0, 1.0) * 32767).astype("<i2")
    st = np.repeat(data[:, None], 2, axis=1).reshape(-1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(st.tobytes())
    return path


def _is_mono(video: Path) -> bool:
    from .ffmpeg import _header

    return any("Audio:" in ln and " mono" in ln for ln in _header(video).splitlines())


def mix_bgm(
    video: Path, captions: Sequence[Caption], bgm: Path, out_path: Path, work_dir: Path, out_cfg: OutputConfig,
    *, level_db: float = 0.0,
) -> Tuple[Path, Dict]:
    """BGM 을 -16 LUFS 로 맞춰 반복시킨 뒤, 말하는 구간에 맞춘 게인 곡선을 곱해 음성과 섞는다."""
    dur = probe_duration(video)
    speech = speech_segments(captions)
    # (1) BGM 준비: 영상 길이만큼 반복, 라우드니스 통일, 48k 스테레오 WAV
    bed = work_dir / "bgm_bed.wav"
    run([
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(bgm), "-t", f"{dur:.3f}",
        "-af", f"loudnorm=I={MASTER_LUFS}:TP=-2:LRA=9,aformat=sample_rates={SR}:channel_layouts=stereo",
        "-c:a", "pcm_s16le", str(bed),
    ])
    # (2) 게인 곡선
    env = _write_stereo_wav(work_dir / "bgm_duck.wav", duck_envelope(speech, dur, level_db=level_db))
    voice_src = "pan=stereo|c0=c0|c1=c0" if _is_mono(video) else f"aformat=sample_rates={SR}:channel_layouts=stereo"
    if has_audio(video):
        filt = (
            f"[1:a][2:a]amultiply[bg];[0:a]{voice_src}[v];"
            "[v][bg]amix=inputs=2:duration=first:normalize=0:dropout_transition=0[a]"
        )
    else:
        filt = "[1:a][2:a]amultiply[a]"
    run([
        "ffmpeg", "-y", "-i", str(video), "-i", str(bed), "-i", str(env), "-filter_complex", filt,
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", out_cfg.audio_bitrate,
        "-shortest", str(out_path),
    ])
    talk = sum(b - a for a, b in speech)
    info = {
        "track": bgm.name, "speech_sec": round(talk, 1), "speech_ratio": round(talk / dur, 2) if dur else 0,
        "segments": len(speech), "speech_db": DUCK_SPEECH_DB + level_db, "gap_db": DUCK_GAP_DB + level_db,
        "edge_db": DUCK_EDGE_DB + level_db, "fade_ms": int(DUCK_FADE * 1000),
    }
    logger.info("배경음악 더킹: %s · 말하는 구간 %d개(%.0f%%) · 말할 때 %ddB / 쉴 때 %ddB",
                bgm.name, len(speech), info["speech_ratio"] * 100, DUCK_SPEECH_DB, DUCK_GAP_DB)
    return out_path, info


# ───────────────────────────── 4) 마감·검수 ─────────────────────────────


def master(video: Path, out_path: Path, out_cfg: OutputConfig, *, lufs: float = MASTER_LUFS, tp: float = MASTER_TP) -> Dict:
    """최종 음량 정규화 (영상 복사). 결과 측정값을 돌려준다."""
    from .procut import normalize_loudness

    logger.info("음량 마감: 통합 %.0f LUFS · 트루피크 %.1f dBTP", lufs, tp)
    res = normalize_loudness(video, out_path, lufs=lufs, tp=tp, audio_bitrate=out_cfg.audio_bitrate)
    return {"lufs": round(res.get("lufs", 0), 1), "tp": round(res.get("tp", 0), 1), "lra": round(res.get("lra", 0), 1),
            "target": lufs}


def level_jumps(video: Path, *, max_jump_db: float = 8.0) -> Dict:
    """볼륨 튐 검사: ebur128 단기(3초) 라우드니스가 1초 사이에 max_jump_db 넘게 변한 횟수."""
    ensure_ffmpeg()
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-af", "ebur128=peak=true", "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    err = proc.stderr.decode("utf-8", "ignore")
    pts = [(float(a), float(b)) for a, b in re.findall(r"t:\s*([\d.]+)\s+.*?S:\s*(-?[\d.]+)", err)]
    by_sec: Dict[int, float] = {}
    for t, s in pts:
        if s > -70:  # 무음 구간은 제외
            by_sec[int(t)] = s
    secs = sorted(by_sec)
    jumps = [(s, round(by_sec[s + 1] - by_sec[s], 1)) for s in secs if s + 1 in by_sec and abs(by_sec[s + 1] - by_sec[s]) > max_jump_db]
    return {"jumps": len(jumps), "where": jumps[:10], "threshold_db": max_jump_db}


def sound_plan_public(captions: Sequence[Caption], total: float, *, auto: bool = True,
                      placed: Sequence[Tuple[float, str, float]] = ()) -> Dict:
    """편집실 표시용: 효과음 큐 + 더킹 곡선 + 말하는 구간."""
    cues = add_items(plan_sfx(captions, auto=auto), placed)
    speech = speech_segments(captions)
    return {
        "cues": [c.public() for c in cues],
        "speech": [[round(a, 2), round(b, 2)] for a, b in speech],
        "duck": duck_curve_db(speech, total),
        "levels": {"speech": DUCK_SPEECH_DB, "gap": DUCK_GAP_DB, "edge": DUCK_EDGE_DB, "fade_ms": int(DUCK_FADE * 1000)},
        **density_report(cues),
    }
